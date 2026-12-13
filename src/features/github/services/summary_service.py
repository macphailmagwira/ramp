"""Generate structured PR summaries in small, focused Kilo calls.

The AI returns flat maps; the layer tree is built deterministically from the
changed file paths so the LLM can never invent structure.

Batching keeps each agent call small: one call for the PR/commits/layers, then
one call per batch of files. This avoids the long single-call timeouts.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from src.common.kilo_client import ask_repo
from src.config.logging_config import payload_bytes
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
FILE_BATCH_SIZE = 10

SYSTEM_PROMPT = """You are a senior software engineer summarizing a GitHub pull request.
The repository is checked out in your working directory: use it as the source of truth
for the default-branch state. The PR head commit is available in git history; use
`git show <sha>:<path>` to read the changed version of a file.
Inspect the requested files and the code around them (imports, callers, tests, config).
Never invent files or commits.
Return ONLY valid JSON with the exact keys requested, no markdown and no commentary."""

_OVERVIEW_SHAPE = (
    '{"pr": "string", "commits": [{"sha": "string", "title": "string", '
    '"summary": "string"}], "layer_summaries": {"<layer id>": "string"}}'
)
_FILES_SHAPE = (
    '{"file_summaries": {"<file path>": {"overview": "string", '
    '"changes": ["string"], "why": "string", "impact": "string", "checks": []}}}'
)


class SummaryError(Exception):
    """Base error for the summary pipeline."""


class SummaryTimeout(SummaryError):
    """The agent call exceeded the timeout; retrying the same call will not help."""

    error_type = "summary_timeout"


class SummaryGenerationError(SummaryError):
    """The agent could not produce a valid summary."""

    def __init__(
        self,
        message: str,
        *,
        error_type: str = "summary_generation_failed",
        missing_layers: list[str] | None = None,
    ):
        super().__init__(message)
        self.error_type = error_type
        self.missing_layers = missing_layers or []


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


class OverviewReplySchema(BaseModel):
    pr: str = Field(min_length=1)
    commits: list[CommitSummarySchema] = Field(default_factory=list)
    layer_summaries: dict[str, str] = Field(default_factory=dict)


class FileBatchReplySchema(BaseModel):
    file_summaries: dict[str, FileSummarySchema] = Field(default_factory=dict)


class SummaryReplySchema(OverviewReplySchema):
    file_summaries: dict[str, FileSummarySchema] = Field(default_factory=dict)


def _commit_context(snapshot: dict) -> tuple[str, str]:
    commits = snapshot.get("commits") or []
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
        commit_files[sha] = [
            p.get("path") for p in (diff.get("patches") or []) if p.get("path")
        ]
    commit_lines = "\n".join(
        f"- {c.get('sha')}: {titles.get(c.get('sha'), '')}"
        f" | files: {', '.join(commit_files.get(c.get('sha'), [])) or '(none)'}"
        for c in commits
    )
    shas = "\n".join(f"- {c.get('sha')}" for c in commits if c.get("sha"))
    return commit_lines or "(none)", shas or "(none)"


def _build_overview_prompt(
    snapshot: dict,
    layers: dict[str, list[str]],
    head_sha: str,
    correction: str = "",
) -> str:
    files = snapshot.get("files") or []
    file_lines = "\n".join(
        f"- {f.get('path')} (+{f.get('additions', 0)}/-{f.get('deletions', 0)})"
        for f in files
    )
    commit_lines, shas = _commit_context(snapshot)
    required_layers = ordered_layer_ids(set(layers))
    layer_lines = "\n".join(
        f"- {lid} ({layer_label(lid)}): {len(layers[lid])} file(s) - {', '.join(layers[lid])}"
        for lid in required_layers
    )
    return f"""{SYSTEM_PROMPT}

Summarize this pull request at the PR, commit and layer level.

PR head SHA: {head_sha}

The working tree is the default branch (the BEFORE state). The PR head commit
is fetched into git; read the changed version of any file with:
  git show {head_sha}:<path>
Read both versions before writing. Do not guess.

Changed files (paths and stats):
{file_lines or '(none)'}

Commits (sha, title and files changed in that commit):
{commit_lines}

Layers touched (use these exact ids):
{layer_lines or '(none)'}

Return ONLY this JSON shape:
{{
  "pr": "one detailed paragraph summarizing the whole PR",
  "commits": [
    {{"sha": "<exact sha from the list>", "title": "<exact first line of that commit message>",
      "summary": "detailed summary of the code changes in this commit's files, based on the repo"}}
  ],
  "layer_summaries": {{"<layer id from Layers touched>": "what changed in this layer and why"}}
}}

Rules:
- Use ONLY these commit shas:
{shas}
- Return exactly one commit summary per sha, each sha used once.
- Each commit summary MUST describe the code changes in that commit's files, never just rephrase the title.
- Cover EVERY layer id listed under "Layers touched" with a non-empty summary.
- Use ONLY these layer ids: {required_layers}
- Output valid JSON only. Start with "{{" and end with "}}". No markdown, no headings, no prose.
{correction}"""


def _build_file_prompt(
    snapshot: dict,
    batch_paths: Sequence[str],
    head_sha: str,
    part: int,
    total: int,
    correction: str = "",
) -> str:
    by_path = {f.get("path"): f for f in (snapshot.get("files") or [])}
    file_lines = "\n".join(
        f"- {path} (+{by_path.get(path, {}).get('additions', 0)}"
        f"/-{by_path.get(path, {}).get('deletions', 0)})"
        for path in batch_paths
    )
    return f"""{SYSTEM_PROMPT}

Summarize this batch of changed files (batch {part} of {total}).

PR head SHA: {head_sha}

The working tree is the default branch (the BEFORE state). Read the changed
version of each file with git show {head_sha}:<path>. Compare it with the
working tree before writing. Do not guess.

Batch files:
{file_lines}

Return ONLY this JSON shape:
{{
  "file_summaries": {{
    "<exact file path from the batch>": {{
      "overview": "detailed summary of this file's change",
      "changes": ["specific change", ...],
      "why": "why the change was made",
      "impact": "what it affects",
      "checks": []
    }}
  }}
}}

Rules:
- Use ONLY these file paths: {list(batch_paths)}
- Cover EVERY file path in the batch exactly once.
- Keep "checks" as an empty list.
- Output valid JSON only. Start with "{{" and end with "}}". No markdown, no headings, no prose.
{correction}"""


def _repair_prompt(raw: str, shape: str) -> str:
    return f"""{SYSTEM_PROMPT}

Convert the response below into valid JSON matching exactly this shape:
{shape}

Return JSON only. Start with "{{" and end with "}}". No markdown, no headings, no explanation.

Previous response:
{raw}"""


def _validate_overview(
    data: Any,
    known_shas: set[str],
    required_layers: set[str],
) -> OverviewReplySchema:
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    reply = OverviewReplySchema.model_validate(data)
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


def _validate_file_batch(
    data: Any,
    expected_paths: Sequence[str],
) -> dict[str, FileSummarySchema]:
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    reply = FileBatchReplySchema.model_validate(data)
    expected = set(expected_paths)
    missing = expected - set(reply.file_summaries)
    if missing:
        raise ValueError(f"missing file summaries for: {sorted(missing)}")
    extra = set(reply.file_summaries) - expected
    if extra:
        raise ValueError(f"unknown file paths: {sorted(extra)}")
    return reply.file_summaries


async def _run_agent(
    repo_id: str,
    *,
    head_sha: str,
    clone_url: str | None,
    pr_number: int | None,
    label: str,
    build_prompt: Callable[[str], str],
    validate: Callable[[Any], Any],
    repair_shape: str,
) -> Any:
    """Run one agent group with JSON repair and validation retries."""
    prompt = build_prompt("")
    last_error = "unknown error"
    last_error_type = "summary_generation_failed"
    missing_layers: list[str] = []
    for attempt in range(MAX_RETRIES):
        logger.debug(
            "%s call starting | repo=%s head_sha=%s attempt=%d prompt_chars=%d prompt_bytes=%d",
            label,
            repo_id,
            head_sha,
            attempt + 1,
            len(prompt),
            payload_bytes(prompt),
        )
        call_started = time.monotonic()
        try:
            raw = await ask_repo(
                repo_id,
                prompt,
                clone_url=clone_url,
                pr_number=pr_number,
                keep_repo=True,
            )
            logger.debug(
                "%s call succeeded | repo=%s head_sha=%s attempt=%d response_chars=%d response_bytes=%d elapsed_ms=%.1f",
                label,
                repo_id,
                head_sha,
                attempt + 1,
                len(raw or ""),
                payload_bytes(raw or ""),
                (time.monotonic() - call_started) * 1000,
            )
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc!r}"
            last_error = f"Kilo call failed: {detail}"
            logger.warning(
                "%s call failed | repo=%s head_sha=%s attempt=%d elapsed_ms=%.1f error=%s",
                label,
                repo_id,
                head_sha,
                attempt + 1,
                (time.monotonic() - call_started) * 1000,
                detail,
            )
            if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
                logger.error(
                    "%s call timed out | repo=%s head_sha=%s", label, repo_id, head_sha
                )
                raise SummaryTimeout(last_error) from exc
            prompt = build_prompt(
                f"Your previous call failed: {detail}. Return ONLY valid JSON."
            )
            continue

        logger.info(
            "%s response received | repo=%s head_sha=%s attempt=%d response_chars=%d",
            label,
            repo_id,
            head_sha,
            attempt + 1,
            len(raw or ""),
        )
        try:
            parsed = parse_json(raw)
        except ValueError as exc:
            logger.warning(
                "%s JSON invalid, repairing | repo=%s head_sha=%s attempt=%d error=%s",
                label,
                repo_id,
                head_sha,
                attempt + 1,
                exc,
            )
            try:
                repair_started = time.monotonic()
                repaired = await ask_repo(
                    repo_id,
                    _repair_prompt(raw or "", repair_shape),
                    clone_url=None,
                    pr_number=pr_number,
                    keep_repo=True,
                )
                logger.debug(
                    "%s repair succeeded | repo=%s head_sha=%s attempt=%d response_chars=%d elapsed_ms=%.1f",
                    label,
                    repo_id,
                    head_sha,
                    attempt + 1,
                    len(repaired or ""),
                    (time.monotonic() - repair_started) * 1000,
                )
                parsed = parse_json(repaired)
            except Exception as repair_exc:
                detail = f"{type(repair_exc).__name__}: {repair_exc!r}"
                last_error = f"{exc}; JSON repair failed: {detail}"
                logger.warning(
                    "%s JSON repair failed | repo=%s head_sha=%s attempt=%d elapsed_ms=%.1f error=%s",
                    label,
                    repo_id,
                    head_sha,
                    attempt + 1,
                    (time.monotonic() - repair_started) * 1000,
                    detail,
                )
                if isinstance(repair_exc, (TimeoutError, httpx.TimeoutException)):
                    raise SummaryTimeout(last_error) from repair_exc
                prompt = build_prompt(
                    f"Return ONLY valid JSON, no markdown or prose. Previous error: {last_error}"
                )
                continue

        try:
            return validate(parsed)
        except MissingLayerSummaryError as exc:
            last_error = str(exc)
            last_error_type = exc.error_type
            missing_layers = exc.missing
            logger.warning(
                "%s validation failed | repo=%s head_sha=%s attempt=%d error=%s",
                label,
                repo_id,
                head_sha,
                attempt + 1,
                exc,
            )
            prompt = build_prompt(
                f"Your previous response was invalid: {last_error}\n"
                "Fix it and return ONLY corrected, complete, valid JSON."
            )
            continue
        except (ValueError, TypeError, ValidationError) as exc:
            last_error = str(exc)
            last_error_type = "summary_generation_failed"
            logger.warning(
                "%s validation failed | repo=%s head_sha=%s attempt=%d error=%s",
                label,
                repo_id,
                head_sha,
                attempt + 1,
                exc,
            )
            prompt = build_prompt(
                f"Your previous response was invalid: {last_error}\n"
                "Fix it and return ONLY corrected, complete, valid JSON."
            )
            continue

    raise SummaryGenerationError(
        last_error,
        error_type=last_error_type,
        missing_layers=missing_layers,
    )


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


def _batches(paths: list[str], size: int) -> list[list[str]]:
    return [paths[i : i + size] for i in range(0, len(paths), size)]


async def generate_summaries(
    snapshot: dict,
    *,
    repo_id: str,
    clone_url: str | None,
    head_sha: str,
    framework: str | None,
    pr_number: int | None = None,
) -> dict:
    """Produce a validated, high-level summaries dict.

    Mapping is deterministic and has no fallback: an unsupported framework or
    an unmapped file returns a loud, typed failure for the caller to persist.
    """
    files = snapshot.get("files") or []
    known_paths = {f.get("path") for f in files if f.get("path")}
    known_shas = {c.get("sha") for c in (snapshot.get("commits") or []) if c.get("sha")}
    logger.debug(
        "PR summary input | repo=%s head_sha=%s files=%d commits=%d patches=%d bytes=%d",
        repo_id,
        head_sha,
        len(files),
        len(known_shas),
        sum(len(d.get("patches") or []) for d in snapshot.get("commit_diffs") or []),
        payload_bytes(snapshot),
    )
    if not known_paths:
        logger.error(
            "PR summary skipped | repo=%s head_sha=%s reason=no-files", repo_id, head_sha
        )
        return {
            "status": "failed",
            "error": "no changed files to summarize",
            "error_type": "no_files",
        }

    try:
        mapping_started = time.monotonic()
        profile = resolve(framework)
        layer_of = map_files_to_layers(profile, sorted(known_paths))
        logger.debug(
            "PR summary mapped | repo=%s head_sha=%s framework=%s files=%d layers=%d elapsed_ms=%.1f",
            repo_id,
            head_sha,
            profile.id,
            len(known_paths),
            len(layer_of),
            (time.monotonic() - mapping_started) * 1000,
        )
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
    all_paths = sorted(known_paths)
    batches = _batches(all_paths, FILE_BATCH_SIZE)
    started = time.monotonic()
    logger.info(
        "PR summary starting | repo=%s head_sha=%s framework=%s files=%d batches=%d "
        "layers=%s commits=%d",
        repo_id,
        head_sha,
        profile.id,
        len(all_paths),
        len(batches),
        ordered_layer_ids(required_layers),
        len(known_shas),
    )

    try:
        overview_started = time.monotonic()
        overview = await _run_agent(
            repo_id,
            head_sha=head_sha,
            clone_url=clone_url,
            pr_number=pr_number,
            label="PR overview",
            build_prompt=lambda correction: _build_overview_prompt(
                snapshot, layer_of, head_sha, correction
            ),
            validate=lambda data: _validate_overview(data, known_shas, required_layers),
            repair_shape=_OVERVIEW_SHAPE,
        )
        logger.debug(
            "PR overview stage done | repo=%s head_sha=%s commits=%d layers=%d bytes=%d elapsed_ms=%.1f",
            repo_id,
            head_sha,
            len(overview.commits),
            len(overview.layer_summaries),
            payload_bytes(overview.model_dump()),
            (time.monotonic() - overview_started) * 1000,
        )

        file_summaries: dict[str, FileSummarySchema] = {}
        for index, batch in enumerate(batches):
            batch_started = time.monotonic()
            batch_summaries = await _run_agent(
                repo_id,
                head_sha=head_sha,
                clone_url=None,
                pr_number=pr_number,
                label=f"file batch {index + 1}/{len(batches)}",
                build_prompt=lambda correction, batch=batch, index=index: _build_file_prompt(
                    snapshot, batch, head_sha, index + 1, len(batches), correction
                ),
                validate=lambda data, batch=batch: _validate_file_batch(data, batch),
                repair_shape=_FILES_SHAPE,
            )
            file_summaries.update(batch_summaries)
            logger.debug(
                "PR file batch done | repo=%s head_sha=%s batch=%d/%d files=%d summaries=%d bytes=%d elapsed_ms=%.1f",
                repo_id,
                head_sha,
                index + 1,
                len(batches),
                len(batch),
                len(batch_summaries),
                payload_bytes({k: v.model_dump() for k, v in batch_summaries.items()}),
                (time.monotonic() - batch_started) * 1000,
            )
    except SummaryTimeout as exc:
        logger.error(
            "PR summary timed out | repo=%s head_sha=%s elapsed_ms=%.1f error=%s",
            repo_id,
            head_sha,
            (time.monotonic() - started) * 1000,
            exc,
        )
        return {
            "status": "failed",
            "error": str(exc),
            "error_type": exc.error_type,
            "framework": profile.id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
    except SummaryGenerationError as exc:
        logger.error(
            "PR summary failed | repo=%s head_sha=%s elapsed_ms=%.1f error=%s",
            repo_id,
            head_sha,
            (time.monotonic() - started) * 1000,
            exc,
        )
        result: dict[str, object] = {
            "status": "failed",
            "error": str(exc),
            "error_type": exc.error_type,
            "framework": profile.id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        if exc.missing_layers:
            result["missing_layers"] = exc.missing_layers
        return result

    reply = SummaryReplySchema(
        pr=overview.pr,
        commits=overview.commits,
        layer_summaries=overview.layer_summaries,
        file_summaries=file_summaries,
    )
    layers = _build_layers(reply, layer_of)
    result = {
        "status": "ready",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "framework": profile.id,
        "pr": reply.pr,
        "commits": [item.model_dump() for item in reply.commits],
        "layers": layers,
    }
    logger.info(
        "PR summary validated | repo=%s head_sha=%s batches=%d layers=%d commits=%d bytes=%d elapsed_ms=%.1f",
        repo_id,
        head_sha,
        len(batches),
        len(layers),
        len(reply.commits),
        payload_bytes(result),
        (time.monotonic() - started) * 1000,
    )
    return result
