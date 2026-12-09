"""Generate structured PR summaries with a single Kilo call.

The AI returns flat maps; the layer tree is built deterministically from the
changed file paths so the LLM can never invent structure.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from src.common.kilo_client import ask_repo
from src.features.ai.bedrock import parse_json
from src.features.architecture.service import LAYERS, _classify_files

logger = logging.getLogger("api-main.github.summaries")

MAX_PATCH_LINES = 60
MAX_RETRIES = 3

SYSTEM_PROMPT = """You are a senior software engineer summarizing a GitHub pull request.
Use only the patches, file paths and commit messages supplied. Never invent files or commits.
Return ONLY valid JSON with the exact keys requested, no markdown and no commentary."""


class FileSummarySchema(BaseModel):
    overview: str = Field(min_length=1)
    changes: list[str] = Field(default_factory=list)
    why: str = ""
    impact: str = ""
    checks: list[Any] = Field(default_factory=list)


class CommitSummarySchema(BaseModel):
    sha: str
    summary: str = Field(min_length=1)
    files: list[str] = Field(default_factory=list)


class SummaryReplySchema(BaseModel):
    pr: str = Field(min_length=1)
    commits: list[CommitSummarySchema] = Field(default_factory=list)
    layer_summaries: dict[str, str] = Field(default_factory=dict)
    file_summaries: dict[str, FileSummarySchema] = Field(default_factory=dict)


def _patch_excerpt(patch: str | None) -> str:
    if not patch:
        return "(no patch available)"
    lines = patch.split("\n")
    if len(lines) > MAX_PATCH_LINES:
        return "\n".join(lines[:MAX_PATCH_LINES]) + f"\n... ({len(lines) - MAX_PATCH_LINES} more lines)"
    return patch


def _build_prompt(snapshot: dict, correction: str = "") -> str:
    files = snapshot.get("files") or []
    commits = snapshot.get("commits") or []
    file_lines = "\n".join(
        f"- {f.get('path')} (+{f.get('additions', 0)}/-{f.get('deletions', 0)})\n"
        f"{_patch_excerpt(f.get('patch'))}"
        for f in files
    )
    commit_lines = "\n".join(
        f"- {c.get('sha')}: {(c.get('message') or '').splitlines()[0] if c.get('message') else ''}"
        for c in commits
    )
    paths = [f.get("path") for f in files]
    shas = [c.get("sha") for c in commits]
    layer_ids = ", ".join(lid for lid, _, _ in LAYERS)
    return f"""Summarize this pull request.

PR description: {(snapshot.get('pr_meta') or {}).get('body') or '(none)'}

Changed files and patches:
{file_lines or '(none)'}

Commits:
{commit_lines or '(none)'}

Return ONLY this JSON shape:
{{
  "pr": "one detailed paragraph summarizing the whole PR",
  "commits": [
    {{"sha": "<exact sha from the list>", "summary": "what this commit did and why",
      "files": ["<exact changed file path>", ...]}}
  ],
  "layer_summaries": {{"<layer id>": "what changed in this layer and why"}},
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
- Use ONLY these layer ids: {layer_ids}
- Keep "checks" as an empty list.
{correction}"""


def _validate_reply(data: Any, known_paths: set[str], known_shas: set[str]) -> SummaryReplySchema:
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    reply = SummaryReplySchema.model_validate(data)
    missing_paths = known_paths - set(reply.file_summaries)
    if missing_paths:
        raise ValueError(f"missing file summaries for: {sorted(missing_paths)}")
    extra_paths = set(reply.file_summaries) - known_paths
    if extra_paths:
        raise ValueError(f"unknown file paths: {sorted(extra_paths)}")
    commit_shas = {c.sha for c in reply.commits}
    if commit_shas != known_shas:
        raise ValueError(
            f"commit shas must match exactly; missing={sorted(known_shas - commit_shas)} "
            f"unknown={sorted(commit_shas - known_shas)}"
        )
    for commit in reply.commits:
        extra = set(commit.files) - known_paths
        if extra:
            raise ValueError(f"commit {commit.sha} lists unknown files: {sorted(extra)}")
    layer_ids = {lid for lid, _, _ in LAYERS}
    unknown_layers = set(reply.layer_summaries) - layer_ids
    if unknown_layers:
        raise ValueError(f"unknown layer ids: {sorted(unknown_layers)}")
    return reply


def _folder_children(paths: list[str], file_summaries: dict[str, dict]) -> list[dict]:
    root: dict[str, Any] = {}
    for path in paths:
        parts = path.split("/")
        node = root
        for part in parts[:-1]:
            node = node.setdefault(part, {"_children": {}})["_children"]
        node[parts[-1]] = {"path": path, "summary": file_summaries[path]}

    def emit(children: dict[str, Any]) -> list[dict]:
        result = []
        for label, child in sorted(children.items()):
            if "_children" in child:
                result.append(
                    {"id": label, "label": label, "summary": "", "children": emit(child["_children"])}
                )
            else:
                result.append(child)
        return result

    return emit(root)


def _build_layers(reply: SummaryReplySchema, layer_of: dict[str, str]) -> list[dict]:
    paths = list(reply.file_summaries)
    file_summaries = {path: item.model_dump() for path, item in reply.file_summaries.items()}
    layers = []
    for lid, label, _ in LAYERS:
        layer_files = [p for p in paths if layer_of.get(p) == lid]
        if not layer_files:
            continue
        layers.append(
            {
                "id": lid,
                "label": label,
                "summary": reply.layer_summaries.get(lid, ""),
                "children": _folder_children(layer_files, file_summaries),
            }
        )
    return layers


async def generate_summaries(
    snapshot: dict,
    *,
    repo_id: str,
    clone_url: str | None,
    head_sha: str,
) -> dict:
    """Produce a validated summaries dict; never raises for bad model output."""
    files = snapshot.get("files") or []
    known_paths = {f.get("path") for f in files if f.get("path")}
    known_shas = {c.get("sha") for c in (snapshot.get("commits") or []) if c.get("sha")}
    if not known_paths:
        return {"status": "failed", "error": "no changed files to summarize"}

    prompt = _build_prompt(snapshot)
    last_error = "unknown error"
    for attempt in range(MAX_RETRIES):
        try:
            raw = await ask_repo(
                repo_id,
                prompt,
                clone_url=clone_url,
                ref=head_sha,
                keep_repo=True,
            )
        except Exception as exc:
            last_error = f"Kilo call failed: {exc}"
            logger.warning("PR summary call failed | attempt=%d error=%s", attempt + 1, exc)
            continue
        try:
            reply = _validate_reply(parse_json(raw), known_paths, known_shas)
        except (ValueError, TypeError, ValidationError) as exc:
            last_error = str(exc)
            logger.warning("Invalid PR summary JSON | attempt=%d error=%s", attempt + 1, exc)
            prompt = _build_prompt(
                snapshot,
                correction=(
                    f"Your previous response was invalid: {last_error}\n"
                    "Return ONLY corrected, complete, valid JSON."
                ),
            )
            continue

        layer_of, _ = _classify_files(sorted(known_paths), [])
        return {
            "status": "ready",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "pr": reply.pr,
            "commits": [item.model_dump() for item in reply.commits],
            "layers": _build_layers(reply, layer_of),
        }

    return {
        "status": "failed",
        "error": last_error,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
