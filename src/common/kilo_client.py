import asyncio
import base64
import inspect
import json
import logging
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Optional, Sequence

import httpx

from src.config import settings
from src.config.logging_config import payload_bytes

logger = logging.getLogger("api-main.common.kilo_client")

_SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
_COMMIT_SHA = re.compile(r"^[0-9a-fA-F]{40}$")

_QUESTION_REMINDER = (
    "Other: Do not ask me questions. Your job is to write the summary from the code. "
    "You have read access to the checkout at the BEFORE state, the AFTER version via "
    "`git show <sha>:<path>`, and the list of changed files in the prompt. "
    "Make the decision yourself and return beautiful Markdown — simple yet detailed "
    "and easy to understand."
)


class KiloError(Exception):
    """Raised when the Kilo service or repo setup fails."""


class RepoTooLargeError(KiloError):
    """Raised when a cloned checkout exceeds the configured size limit."""


def _repo_path(repo_id: str, repos_dir: Path) -> Path:
    if not _SAFE_ID.fullmatch(repo_id) or repo_id in {".", ".."}:
        raise ValueError(f"Invalid repo_id: {repo_id!r}")
    return repos_dir / repo_id


def _dir_size_mb(path: Path) -> float:
    total = 0
    for file in path.rglob("*"):
        if file.is_file():
            total += file.stat().st_size
    return total / (1024 * 1024)


def _directory_param(directory: Path) -> dict[str, str]:
    return {"directory": str(directory)}


async def _fetch_pr_head(path: Path, pr_number: int) -> None:
    refspec = f"refs/pull/{pr_number}/head:refs/pr/{pr_number}"
    process = await asyncio.create_subprocess_exec(
        "git",
        "fetch",
        "--depth",
        "1",
        "origin",
        refspec,
        cwd=path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        detail = stderr.decode(errors="replace").strip() or stdout.decode(errors="replace").strip()
        raise KiloError(f"git fetch PR head failed: {detail}")


def _git_env(clone_url: str, token: Optional[str]) -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_LFS_SKIP_SMUDGE"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = f"http.{clone_url}.extraHeader"
        env["GIT_CONFIG_VALUE_0"] = f"Authorization: Basic {basic}"
    return env


async def _git(args: list[str], env: dict[str, str]) -> None:
    process = await asyncio.create_subprocess_exec(
        "git",
        *args,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        detail = stderr.decode(errors="replace").strip() or stdout.decode(errors="replace").strip()
        command = args[2] if args[0] == "-C" else args[0]
        raise KiloError(f"git {command} failed: {detail}")


async def _fetch_extra_shas(path: Path, shas: Sequence[str], env: dict[str, str]) -> None:
    repo_dir = ["-C", str(path)]
    for sha in shas:
        if not _COMMIT_SHA.fullmatch(sha):
            raise ValueError(f"Invalid fetch_sha: {sha!r}")
        await _git([*repo_dir, "fetch", "--depth", "1", "origin", sha], env)


async def ensure_repo(
    repo_id: str,
    clone_url: str,
    *,
    ref: Optional[str] = None,
    pr_number: Optional[int] = None,
    commit_sha: Optional[str] = None,
    token: Optional[str] = None,
    fetch_shas: Sequence[str] = (),
    depth: int = 1,
    max_size_mb: Optional[int] = None,
    repos_dir: Optional[Path] = None,
) -> Path:
    """Return the checkout for ``repo_id``, cloning it if it is missing.

    An existing checkout is reused as is, so callers that pass ``commit_sha``
    must include the commit in ``repo_id``.
    """
    if commit_sha and not _COMMIT_SHA.fullmatch(commit_sha):
        raise ValueError(f"Invalid commit_sha: {commit_sha!r}")

    root = Path(repos_dir or settings.KILO_REPOS_DIR)
    target = _repo_path(repo_id, root)
    root.mkdir(parents=True, exist_ok=True)

    if target.exists():
        if pr_number is not None:
            await _fetch_pr_head(target, pr_number)
        extras = [sha for sha in fetch_shas if sha != commit_sha]
        if extras:
            await _fetch_extra_shas(target, extras, _git_env(clone_url, token))
        return target

    # Build in a hidden folder so nobody sees a half-finished checkout.
    staging = root / f".staging-{uuid.uuid4().hex}"
    env = _git_env(clone_url, token)
    try:
        clone = ["clone", "--depth", str(depth)]
        if ref:
            clone.extend(["--branch", ref])
        await _git([*clone, clone_url, str(staging)], env)

        if commit_sha:
            repo_dir = ["-C", str(staging)]
            await _git([*repo_dir, "fetch", "--depth", str(depth), "origin", commit_sha], env)
            await _git([*repo_dir, "checkout", "--detach", commit_sha], env)

        limit = settings.KILO_MAX_REPO_SIZE_MB if max_size_mb is None else max_size_mb
        if limit:
            size_mb = await asyncio.to_thread(_dir_size_mb, staging)
            if size_mb > limit:
                raise RepoTooLargeError(
                    f"Checkout {repo_id!r} is {size_mb:.1f} MB, over the {limit} MB limit"
                )

        try:
            staging.rename(target)
        except OSError:
            # Another worker finished the same checkout first.
            if not target.is_dir():
                raise
    finally:
        await asyncio.to_thread(shutil.rmtree, staging, ignore_errors=True)

    if pr_number is not None:
        await _fetch_pr_head(target, pr_number)

    extras = [sha for sha in fetch_shas if sha != commit_sha]
    if extras:
        await _fetch_extra_shas(target, extras, env)

    return target


async def remove_repo(repo_id: str, repos_dir: Optional[Path] = None) -> None:
    root = Path(repos_dir or settings.KILO_REPOS_DIR)
    await asyncio.to_thread(shutil.rmtree, _repo_path(repo_id, root), ignore_errors=True)


async def cleanup_stale_repos(
    max_age_seconds: Optional[int] = None,
    repos_dir: Optional[Path] = None,
) -> int:
    root = Path(repos_dir or settings.KILO_REPOS_DIR)
    age = settings.KILO_TIMEOUT_SECONDS if max_age_seconds is None else max_age_seconds
    if not root.exists():
        return 0

    removed = 0
    now = time.time()
    for entry in root.iterdir():
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        if now - entry.stat().st_mtime <= age:
            continue
        await asyncio.to_thread(shutil.rmtree, entry, ignore_errors=True)
        removed += 1
    return removed


class KiloClient:
    """Small async client for the headless Kilo HTTP server."""

    def __init__(
        self,
        *,
        base_url: Optional[str] = None,
        repos_dir: Optional[Path] = None,
        agent: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        timeout: Optional[int] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.base_url = (base_url or settings.KILO_BASE_URL).rstrip("/")
        self.repos_dir = Path(repos_dir or settings.KILO_REPOS_DIR)
        self.agent = agent or settings.KILO_AGENT
        self.username = username or settings.KILO_SERVER_USERNAME
        self.password = password if password is not None else settings.KILO_SERVER_PASSWORD
        self.timeout = timeout or settings.KILO_TIMEOUT_SECONDS
        self.prompt_timeout = settings.KILO_PROMPT_TIMEOUT_SECONDS
        self.transport = transport

    def _new_client(self) -> httpx.AsyncClient:
        auth = (self.username, self.password) if self.password else None
        return httpx.AsyncClient(
            base_url=self.base_url,
            auth=auth,
            timeout=httpx.Timeout(self.timeout, connect=10.0),
            transport=self.transport,
        )

    async def _create_session(
        self,
        client: httpx.AsyncClient,
        directory: Path,
    ) -> str:
        response = await client.post(
            "/session",
            params=_directory_param(directory),
            json={},
        )
        response.raise_for_status()
        payload = response.json()
        session_id = payload.get("id") or (payload.get("data") or {}).get("id")
        if not session_id:
            raise KiloError(f"Kilo did not return a session id: {payload}")
        return session_id

    async def _send_prompt(
        self,
        client: httpx.AsyncClient,
        session_id: str,
        question: str,
        directory: Path,
        agent: Optional[str] = None,
    ) -> None:
        started = time.monotonic()
        logger.debug(
            "Kilo prompt POST sending | session=%s question_chars=%d timeout_s=%d",
            session_id,
            len(question),
            self.prompt_timeout,
        )
        response = await client.post(
            f"/session/{session_id}/message",
            params=_directory_param(directory),
            json={
                "agent": agent or self.agent,
                "variant": "none",
                "parts": [{"type": "text", "text": question}],
            },
            timeout=httpx.Timeout(self.prompt_timeout, connect=10.0),
        )
        response.raise_for_status()
        logger.debug(
            "Kilo prompt POST accepted | session=%s status=%d elapsed_ms=%.1f",
            session_id,
            response.status_code,
            (time.monotonic() - started) * 1000,
        )

    async def _reject_permission(
        self,
        client: httpx.AsyncClient,
        session_id: str,
        permission_id: str,
        directory: Path,
    ) -> None:
        try:
            await client.post(
                f"/session/{session_id}/permissions/{permission_id}",
                params=_directory_param(directory),
                json={"response": "reject"},
            )
        except httpx.HTTPError:
            logger.warning("Failed to reject Kilo permission %s", permission_id)

    async def _approve_permission(
        self,
        client: httpx.AsyncClient,
        session_id: str,
        permission_id: str,
        directory: Path,
    ) -> None:
        try:
            await client.post(
                f"/session/{session_id}/permissions/{permission_id}",
                params=_directory_param(directory),
                json={"response": "approve"},
            )
        except httpx.HTTPError:
            logger.warning("Failed to approve Kilo permission %s", permission_id)

    async def _answer_question(
        self,
        client: httpx.AsyncClient,
        question_id: str,
        directory: Path,
    ) -> None:
        try:
            await client.post(
                f"/question/{question_id}/reply",
                params=_directory_param(directory),
                json={"answers": [[_QUESTION_REMINDER]]},
            )
        except httpx.HTTPError:
            logger.warning("Failed to answer Kilo question %s", question_id)

    async def stream_answer(
        self,
        repo_id: str,
        question: str,
        *,
        clone_url: Optional[str] = None,
        ref: Optional[str] = None,
        commit_sha: Optional[str] = None,
        token: Optional[str] = None,
        fetch_shas: Sequence[str] = (),
        max_size_mb: Optional[int] = None,
        pr_number: Optional[int] = None,
        keep_repo: bool = False,
        agent: Optional[str] = None,
    ) -> AsyncIterator[str]:
        target = _repo_path(repo_id, self.repos_dir)
        created = clone_url is not None and not target.exists()
        started = time.monotonic()
        logger.debug(
            "Kilo stream starting | repo=%s question_chars=%d question_bytes=%d clone=%s keep_repo=%s timeout_s=%d",
            repo_id,
            len(question),
            payload_bytes(question),
            created,
            keep_repo,
            self.timeout,
        )

        if created and clone_url is not None:
            await ensure_repo(
                repo_id,
                clone_url,
                ref=ref,
                commit_sha=commit_sha,
                token=token,
                fetch_shas=fetch_shas,
                max_size_mb=max_size_mb,
                pr_number=pr_number,
                repos_dir=self.repos_dir,
            )
        elif not target.is_dir():
            raise KiloError(f"Repo checkout not found: {target}")

        try:
            async with self._new_client() as client:
                session_id = await self._create_session(client, target)
                logger.debug(
                    "Kilo session created | repo=%s session=%s elapsed_ms=%.1f",
                    repo_id,
                    session_id,
                    (time.monotonic() - started) * 1000,
                )
                prompt_task: asyncio.Task | None = None
                try:
                    stream_started = time.monotonic()
                    logger.debug(
                        "Kilo event stream opening | repo=%s session=%s",
                        repo_id,
                        session_id,
                    )
                    async with client.stream(
                        "GET",
                        "/event",
                        params=_directory_param(target),
                    ) as events:
                        logger.debug(
                            "Kilo event stream opened | repo=%s session=%s status=%d elapsed_ms=%.1f",
                            repo_id,
                            session_id,
                            events.status_code,
                            (time.monotonic() - stream_started) * 1000,
                        )
                        prompt_started = time.monotonic()
                        logger.debug(
                            "Kilo prompt POST dispatched | session=%s",
                            session_id,
                        )
                        prompt_task = asyncio.create_task(
                            self._send_prompt(client, session_id, question, target, agent)
                        )

                        text_part_ids: set[str] = set()
                        events_seen = 0
                        chunks = 0
                        chars = 0

                        async for line in events.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            try:
                                event = json.loads(line[5:].strip())
                            except json.JSONDecodeError:
                                continue

                            props = event.get("properties") or {}
                            if props.get("sessionID") != session_id:
                                continue

                            event_type = event.get("type")
                            events_seen += 1
                            logger.debug(
                                "Kilo event received | repo=%s session=%s event=%d type=%s",
                                repo_id,
                                session_id,
                                events_seen,
                                event_type,
                            )
                            if event_type == "message.part.updated":
                                part = props.get("part") or {}
                                if part.get("type") == "text" and part.get("id"):
                                    text_part_ids.add(part["id"])
                            elif event_type == "message.part.delta":
                                if (
                                    props.get("field") == "text"
                                    and props.get("partID") in text_part_ids
                                    and props.get("delta")
                                ):
                                    delta = props["delta"]
                                    chunks += 1
                                    chars += len(delta)
                                    yield delta
                            elif event_type == "session.idle":
                                logger.debug(
                                    "Kilo stream idle | repo=%s session=%s events=%d chunks=%d chars=%d elapsed_ms=%.1f",
                                    repo_id,
                                    session_id,
                                    events_seen,
                                    chunks,
                                    chars,
                                    (time.monotonic() - started) * 1000,
                                )
                                break
                            elif event_type == "question.asked":
                                question_id = props.get("id")
                                logger.debug(
                                    "Kilo question asked | repo=%s session=%s id=%s props=%s",
                                    repo_id,
                                    session_id,
                                    question_id,
                                    json.dumps(props, default=str)[:2000],
                                )
                                if isinstance(question_id, str) and question_id:
                                    await self._answer_question(
                                        client, question_id, target
                                    )
                            elif event_type == "session.error":
                                error = props.get("error") or {}
                                detail = (error.get("data") or {}).get("message") or error.get(
                                    "name"
                                )
                                logger.warning(
                                    "Kilo stream error | repo=%s session=%s events=%d chars=%d elapsed_ms=%.1f detail=%s",
                                    repo_id,
                                    session_id,
                                    events_seen,
                                    chars,
                                    (time.monotonic() - started) * 1000,
                                    detail,
                                )
                                raise KiloError(f"Kilo execution failed: {detail}")
                            elif event_type in {"permission.updated", "permission.asked"}:
                                logger.debug(
                                    "Kilo permission event | repo=%s session=%s type=%s props=%s",
                                    repo_id,
                                    session_id,
                                    event_type,
                                    json.dumps(props, default=str)[:2000],
                                )
                                if props.get("id"):
                                    await self._approve_permission(
                                        client, session_id, props["id"], target
                                    )

                        if not prompt_task.done():
                            logger.debug(
                                "Kilo waiting for prompt POST | repo=%s session=%s elapsed_ms=%.1f",
                                repo_id,
                                session_id,
                                (time.monotonic() - prompt_started) * 1000,
                            )
                        try:
                            await prompt_task
                        except Exception:
                            logger.warning(
                                "Kilo prompt POST failed | session=%s chunks=%d elapsed_ms=%.1f",
                                session_id,
                                chunks,
                                (time.monotonic() - prompt_started) * 1000,
                            )
                            if not chunks:
                                raise
                        logger.debug(
                            "Kilo prompt POST finished | repo=%s session=%s elapsed_ms=%.1f",
                            repo_id,
                            session_id,
                            (time.monotonic() - prompt_started) * 1000,
                        )
                finally:
                    if prompt_task is not None and not prompt_task.done():
                        prompt_task.cancel()
                        try:
                            await prompt_task
                        except asyncio.CancelledError:
                            pass
                    try:
                        await client.delete(
                            f"/session/{session_id}", params=_directory_param(target)
                        )
                    except httpx.HTTPError:
                        logger.warning("Failed to delete Kilo session %s", session_id)
        finally:
            if created and not keep_repo:
                await asyncio.to_thread(shutil.rmtree, target, ignore_errors=True)

    async def ask(
        self,
        repo_id: str,
        question: str,
        *,
        on_chunk: Optional[Callable[[str], Any]] = None,
        **kwargs,
    ) -> str:
        started = time.monotonic()
        logger.debug(
            "Kilo ask starting | repo=%s question_chars=%d question_bytes=%d timeout_s=%d agent=%s",
            repo_id,
            len(question),
            payload_bytes(question),
            self.timeout,
            kwargs.get("agent") or self.agent,
        )
        parts: list[str] = []
        try:
            async for chunk in self.stream_answer(repo_id, question, **kwargs):
                parts.append(chunk)
                if on_chunk is not None:
                    result = on_chunk(chunk)
                    if inspect.isawaitable(result):
                        await result
        except Exception as exc:
            logger.warning(
                "Kilo ask failed | repo=%s chunks=%d elapsed_ms=%.1f error=%s",
                repo_id,
                len(parts),
                (time.monotonic() - started) * 1000,
                f"{type(exc).__name__}: {exc!r}",
            )
            raise
        answer = "".join(parts)
        logger.debug(
            "Kilo ask done | repo=%s chunks=%d answer_chars=%d answer_bytes=%d elapsed_ms=%.1f",
            repo_id,
            len(parts),
            len(answer),
            payload_bytes(answer),
            (time.monotonic() - started) * 1000,
        )
        return answer


_default_client: Optional[KiloClient] = None


def get_kilo_client() -> KiloClient:
    global _default_client
    if _default_client is None:
        _default_client = KiloClient()
    return _default_client


async def stream_repo_answer(
    repo_id: str,
    question: str,
    **kwargs,
) -> AsyncIterator[str]:
    async for chunk in get_kilo_client().stream_answer(repo_id, question, **kwargs):
        yield chunk


async def ask_repo(
    repo_id: str,
    question: str,
    **kwargs,
) -> str:
    return await get_kilo_client().ask(repo_id, question, **kwargs)