"""Generate structured PR summaries with a single Kilo call.

The AI returns flat maps; the layer tree is built deterministically from the
changed file paths so the LLM can never invent structure.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from src.common.kilo_client import ask_repo
from src.features.ai.bedrock import parse_json
from src.features.framework import (
    LAYER_IDS,
    MissingLayerSummaryError,
    UnmappedPathError,
    UnsupportedFrameworkError,
    layer_label,
    map_files_to_layers,
    ordered_layer_ids,
    resolve,
)

logger = logging.getLogger("api-main.github.summaries")

MAX_RETRIES = 3

SYSTEM_PROMPT = """You are a senior software engineer summarizing a GitHub pull request.
The repository is checked out in your working directory: use it as the source of truth.
Inspect the changed files and the code around them (imports, callers, tests, config) before summarizing.
Use the supplied diffs only as a guide; read the actual repository files for context.
Never invent files or commits.
Return ONLY valid JSON with the exact keys requested, no markdown and no commentary."""


class FileSummarySchema(BaseModel):
    overview: str = Field(min_length=1)
    changes: list[str] = Field(default_factory=list)
    why: str = ""
    impact: str = ""
    checks: list[Any] = Field(default_factory=list)


class CommitSummarySchema(BaseModel):
    sha: str
    title: str = ""
    summary: str = Field(min_length=1)


class SummaryReplySchema(BaseModel):
    pr: str = Field(min_length=1)
    commits: list[CommitSummarySchema] = Field(default_factory=list)
    layer_summaries: dict[str, str] = Field(default_factory=dict)
    file_summaries: dict[str, FileSummarySchema] = Field(default_factory=dict)


def _build_prompt(
    snapshot: dict,
    layers: dict[str, list[str]],
    head_sha: str,
    correction: str = "",
) -> str:
    files = snapshot.get("files") or []
    commits = snapshot.get("commits") or []
    file_lines = "\n".join(
        f"- {f.get('path')} (+{f.get('additions', 0)}/-{f.get('deletions', 0)})"
        for f in files
    )
    titles = {
        c.get("sha"): (c.get("message") or "").splitlines()[0]
        for c in commits
        if c.get("sha")
    }
    commit_files: dict[str, list[str]] = {}
    for diff in snapshot.get("commit_diffs") or []:
        sha = diff.get("sha")
        if not sha:
            continue
        commit_files[sha] = [p.get("path") for p in (diff.get("patches") or []) if p.get("path")]
    commit_lines = "\n".join(
        f"- {c.get('sha')}: {titles.get(c.get('sha'), '')}"
        f" | files: {', '.join(commit_files.get(c.get('sha'), [])) or '(none)'}"
        for c in commits
    )
    paths = [f.get("path") for f in files]
    shas = [c.get("sha") for c in commits]
    required_layers = ordered_layer_ids(set(layers))
    layer_lines = "\n".join(
        f"- {lid} ({layer_label(lid)}): {len(layers[lid])} file(s) - {', '.join(layers[lid])}"
        for lid in required_layers
    )
    return f"""{SYSTEM_PROMPT}

Summarize this pull request.

PR head SHA: {head_sha}

The repository is checked out in your working directory. Use it as the source of truth.
Before writing each summary, open the changed file and the code around it (imports,
callers, tests, config). Read the actual repository files; do not guess.

Changed files (paths and stats):
{file_lines or '(none)'}

Commits (sha, title and files changed in that commit):
{commit_lines or '(none)'}

Layers touched (use these exact ids):
{layer_lines or '(none)'}

Return ONLY this JSON shape:
{{
  "pr": "one detailed paragraph summarizing the whole PR",
  "commits": [
    {{"sha": "<exact sha from the list>", "title": "<exact first line of that commit message>",
      "summary": "detailed summary of the code changes in this commit's files, based on the repo"}}
  ],
  "layer_summaries": {{"<layer id from Layers touched>": "what changed in this layer and why"}},
  "file_summaries": {{
    "<exact changed file path>": {{
      "overview": "detailed summary of this file's change",
      "changes": ["specific change", ...],
      "why": "why the change was made",
      "impact": "what it affects",
      "checks": []
    }}
  }}
}}

Rules:
- Use ONLY these file paths: {paths}
- Use ONLY these commit shas: {shas}
- Cover EVERY file path and EVERY commit sha listed above.
- Each commit summary MUST describe the code changes in that commit's files, never just rephrase the commit title.
- Cover EVERY layer id listed under "Layers touched" with a non-empty summary.
- Use ONLY these layer ids: {required_layers}
- Keep "checks" as an empty list.
- Output valid JSON only. Start with "{{" and end with "}}". No markdown, no headings, no prose.
{correction}"""


def _repair_prompt(
    raw: str,
    paths: list[str],
    shas: list[str],
    required_layers: list[str],
) -> str:
    return f"""{SYSTEM_PROMPT}

Convert the response below into valid JSON matching this exact shape.

{{
  "pr": "string",
  "commits": [{{"sha": "string", "title": "string", "summary": "string"}}],
  "layer_summaries": {{"<layer id>": "string"}},
  "file_summaries": {{"<file path>": {{"overview": "string", "changes": ["string"], "why": "string", "impact": "string", "checks": []}}}}
}}

Rules:
- Use ONLY these file paths: {paths}
- Use ONLY these commit shas: {shas}
- Use ONLY these layer ids: {required_layers}
- Cover every file, commit and layer.
- Return JSON only. Start with "{{" and end with "}}". No markdown, no headings, no explanation.

Previous response:
{raw}"""


def _validate_reply(
    data: Any,
    known_paths: set[str],
    known_shas: set[str],
    required_layers: set[str],
) -> SummaryReplySchema:
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    reply = SummaryReplySchema.model_validate(data)
    missing_paths = known_paths - set(reply.file_summaries)
    if missing_paths:
        raise ValueError(f"missing file summaries for: {sorted(missing_paths)}")
    extra_paths = set(reply.file_summaries) - known_paths
    if extra_paths:
        raise ValueError(f"unknown file paths: {sorted(extra_paths)}")
    shas = [c.sha for c in reply.commits]
    if len(reply.commits) != len(known_shas):
        raise ValueError(
            f"expected {len(known_shas)} commit summaries, got {len(reply.commits)}"
        )
    if len(set(shas)) != len(shas):
        duplicates = sorted({sha for sha in shas if shas.count(sha) > 1})
        raise ValueError(f"duplicate commit shas: {duplicates}")
    commit_shas = set(shas)
    if commit_shas != known_shas:
        raise ValueError(
            f"commit shas must match exactly; missing={sorted(known_shas - commit_shas)} "
            f"unknown={sorted(commit_shas - known_shas)}"
        )
    unknown_layers = set(reply.layer_summaries) - LAYER_IDS
    if unknown_layers:
        raise ValueError(f"unknown layer ids: {sorted(unknown_layers)}")
    missing_layers = required_layers - set(reply.layer_summaries)
    if missing_layers:
        raise MissingLayerSummaryError(missing_layers)
    empty_layers = sorted(
        lid for lid in required_layers if not reply.layer_summaries[lid].strip()
    )
    if empty_layers:
        raise MissingLayerSummaryError(empty_layers)
    return reply


def _build_layers(
    reply: SummaryReplySchema,
    layer_of: dict[str, list[str]],
) -> list[dict]:
    """High-level layers only: id, label, summary and the changed files."""
    layers = []
    for lid in ordered_layer_ids(set(layer_of)):
        files = [
            {"path": path, "summary": reply.file_summaries[path].model_dump()}
            for path in layer_of[lid]
        ]
        layers.append(
            {
                "id": lid,
                "label": layer_label(lid),
                "summary": reply.layer_summaries[lid].strip(),
                "files": files,
            }
        )
    return layers


async def generate_summaries(
    snapshot: dict,
    *,
    repo_id: str,
    clone_url: str | None,
    head_sha: str,
    framework: str | None,
) -> dict:
    """Produce a validated, high-level summaries dict.

    Mapping is deterministic and has no fallback: an unsupported framework or
    an unmapped file returns a loud, typed failure for the caller to persist.
    """
    files = snapshot.get("files") or []
    known_paths = {f.get("path") for f in files if f.get("path")}
    known_shas = {c.get("sha") for c in (snapshot.get("commits") or []) if c.get("sha")}
    if not known_paths:
        logger.error("PR summary skipped | repo=%s head_sha=%s reason=no-files", repo_id, head_sha)
        return {"status": "failed", "error": "no changed files to summarize", "error_type": "no_files"}

    try:
        profile = resolve(framework)
        layer_of = map_files_to_layers(profile, sorted(known_paths))
    except UnsupportedFrameworkError as exc:
        logger.error(
            "PR summary mapping failed | repo=%s head_sha=%s framework=%s error=%s",
            repo_id,
            head_sha,
            exc.framework,
            exc,
        )
        return {
            "status": "failed",
            "error": str(exc),
            "error_type": exc.error_type,
            "framework": exc.framework,
        }
    except UnmappedPathError as exc:
        logger.error(
            "PR summary mapping failed | repo=%s head_sha=%s framework=%s paths=%s error=%s",
            repo_id,
            head_sha,
            exc.framework,
            exc.paths,
            exc,
        )
        return {
            "status": "failed",
            "error": str(exc),
            "error_type": exc.error_type,
            "framework": exc.framework,
            "paths": exc.paths,
        }

    required_layers = set(layer_of)
    started = time.monotonic()
    prompt = _build_prompt(snapshot, layer_of, head_sha)
    logger.info(
        "PR summary starting | repo=%s head_sha=%s framework=%s files=%d layers=%s commits=%d prompt_chars=%d max_attempts=%d",
        repo_id,
        head_sha,
        profile.id,
        len(known_paths),
        ordered_layer_ids(required_layers),
        len(known_shas),
        len(prompt),
        MAX_RETRIES,
    )
    last_error = "unknown error"
    last_error_type = "summary_generation_failed"
    missing_layers: list[str] = []
    for attempt in range(MAX_RETRIES):
        try:
            raw = await ask_repo(
                repo_id,
                prompt,
                clone_url=clone_url,
                keep_repo=True,
            )
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc!r}"
            last_error = f"Kilo call failed: {detail}"
            logger.warning(
                "PR summary call failed | repo=%s head_sha=%s attempt=%d error=%s",
                repo_id,
                head_sha,
                attempt + 1,
                detail,
            )
            if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
                last_error_type = "summary_timeout"
                logger.error(
                    "PR summary call timed out; not retrying | repo=%s head_sha=%s",
                    repo_id,
                    head_sha,
                )
                break
            continue
        logger.info(
            "PR summary response received | repo=%s head_sha=%s attempt=%d response_chars=%d",
            repo_id,
            head_sha,
            attempt + 1,
            len(raw or ""),
        )

        try:
            parsed = parse_json(raw)
        except ValueError as exc:
            last_error = str(exc)
            last_error_type = "summary_generation_failed"
            logger.warning(
                "PR summary JSON invalid, repairing | repo=%s head_sha=%s attempt=%d error=%s response_preview=%r",
                repo_id,
                head_sha,
                attempt + 1,
                exc,
                (raw or "")[:200],
            )
            repair_prompt = _repair_prompt(
                raw or "",
                sorted(known_paths),
                sorted(known_shas),
                ordered_layer_ids(required_layers),
            )
            try:
                repaired = await ask_repo(
                    repo_id,
                    repair_prompt,
                    clone_url=None,
                    keep_repo=True,
                )
                parsed = parse_json(repaired)
                logger.info(
                    "PR summary JSON repaired | repo=%s head_sha=%s attempt=%d response_chars=%d",
                    repo_id,
                    head_sha,
                    attempt + 1,
                    len(repaired or ""),
                )
            except Exception as repair_exc:
                detail = f"{type(repair_exc).__name__}: {repair_exc!r}"
                last_error = f"{exc}; JSON repair failed: {detail}"
                logger.warning(
                    "PR summary JSON repair failed | repo=%s head_sha=%s attempt=%d error=%s",
                    repo_id,
                    head_sha,
                    attempt + 1,
                    detail,
                )
                prompt = _build_prompt(
                    snapshot,
                    layer_of,
                    head_sha,
                    correction=(
                        f"Return ONLY valid JSON, no markdown or prose. Previous error: {last_error}"
                    ),
                )
                continue

        try:
            reply = _validate_reply(parsed, known_paths, known_shas, required_layers)
        except MissingLayerSummaryError as exc:
            last_error = str(exc)
            last_error_type = exc.error_type
            missing_layers = exc.missing
            logger.warning(
                "PR summary missing layers | repo=%s head_sha=%s attempt=%d layers=%s",
                repo_id,
                head_sha,
                attempt + 1,
                exc.missing,
            )
            prompt = _build_prompt(
                snapshot,
                layer_of,
                head_sha,
                correction=(
                    f"Your previous response was invalid: {last_error}\n"
                    "Return ONLY corrected, complete, valid JSON."
                ),
            )
            continue
        except (ValueError, TypeError, ValidationError) as exc:
            last_error = str(exc)
            last_error_type = "summary_generation_failed"
            logger.warning(
                "PR summary JSON invalid | repo=%s head_sha=%s attempt=%d error=%s",
                repo_id,
                head_sha,
                attempt + 1,
                exc,
            )
            prompt = _build_prompt(
                snapshot,
                layer_of,
                head_sha,
                correction=(
                    f"Your previous response was invalid: {last_error}\n"
                    f"Return exactly {len(known_shas)} commits, each with a unique sha "
                    f"from this list: {sorted(known_shas)}.\n"
                    "Return ONLY corrected, complete, valid JSON."
                ),
            )
            continue

        layers = _build_layers(reply, layer_of)
        logger.info(
            "PR summary validated | repo=%s head_sha=%s attempt=%d layers=%d commits=%d elapsed_ms=%.1f",
            repo_id,
            head_sha,
            attempt + 1,
            len(layers),
            len(reply.commits),
            (time.monotonic() - started) * 1000,
        )
        return {
            "status": "ready",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "framework": profile.id,
            "pr": reply.pr,
            "commits": [item.model_dump() for item in reply.commits],
            "layers": layers,
        }

    logger.error(
        "PR summary failed | repo=%s head_sha=%s attempts=%d elapsed_ms=%.1f error=%s",
        repo_id,
        head_sha,
        MAX_RETRIES,
        (time.monotonic() - started) * 1000,
        last_error,
    )
    result: dict[str, object] = {
        "status": "failed",
        "error": last_error,
        "error_type": last_error_type,
        "framework": profile.id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    if missing_layers:
        result["missing_layers"] = missing_layers
    return result
