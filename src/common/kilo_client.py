import asyncio
import inspect
import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import AsyncIterator, Callable, Optional

import httpx

from src.config import settings

logger = logging.getLogger("api-main.common.kilo_client")

_SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")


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


async def ensure_repo(
    repo_id: str,
    clone_url: str,
    *,
    ref: Optional[str] = None,
    depth: int = 1,
    max_size_mb: Optional[int] = None,
    repos_dir: Optional[Path] = None,
) -> Path:
    root = Path(repos_dir or settings.KILO_REPOS_DIR)
    target = _repo_path(repo_id, root)
    root.mkdir(parents=True, exist_ok=True)

    if target.exists():
        return target

    command = ["git", "clone", "--depth", str(depth)]
    if ref:
        command.extend(["--branch", ref])
    command.extend([clone_url, str(target)])

    env = os.environ.copy()
    env["GIT_LFS_SKIP_SMUDGE"] = "1"

    process = await asyncio.create_subprocess_exec(
        *command,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()

    if process.returncode != 0:
        await asyncio.to_thread(shutil.rmtree, target, ignore_errors=True)
        detail = stderr.decode(errors="replace").strip() or stdout.decode(errors="replace").strip()
        raise KiloError(f"git clone failed: {detail}")

    limit = settings.KILO_MAX_REPO_SIZE_MB if max_size_mb is None else max_size_mb
    if limit:
        size_mb = await asyncio.to_thread(_dir_size_mb, target)
        if size_mb > limit:
            await asyncio.to_thread(shutil.rmtree, target, ignore_errors=True)
            raise RepoTooLargeError(
                f"Checkout {repo_id!r} is {size_mb:.1f} MB, over the {limit} MB limit"
            )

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
        response = await client.post(
            f"/session/{session_id}/message",
            params=_directory_param(directory),
            json={
                "agent": agent or self.agent,
                "variant": "none",
                "parts": [{"type": "text", "text": question}],
            },
        )
        response.raise_for_status()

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

    async def stream_answer(
        self,
        repo_id: str,
        question: str,
        *,
        clone_url: Optional[str] = None,
        ref: Optional[str] = None,
        max_size_mb: Optional[int] = None,
        keep_repo: bool = False,
        agent: Optional[str] = None,
    ) -> AsyncIterator[str]:
        target = _repo_path(repo_id, self.repos_dir)
        created = clone_url is not None and not target.exists()

        if created and clone_url is not None:
            await ensure_repo(
                repo_id,
                clone_url,
                ref=ref,
                max_size_mb=max_size_mb,
                repos_dir=self.repos_dir,
            )
        elif not target.is_dir():
            raise KiloError(f"Repo checkout not found: {target}")

        try:
            async with self._new_client() as client:
                session_id = await self._create_session(client, target)
                try:
                    async with client.stream(
                        "GET",
                        "/event",
                        params=_directory_param(target),
                    ) as events:
                        await self._send_prompt(client, session_id, question, target, agent)

                        text_part_ids: set[str] = set()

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
                                    yield props["delta"]
                            elif event_type == "session.idle":
                                break
                            elif event_type == "session.error":
                                error = props.get("error") or {}
                                detail = (error.get("data") or {}).get("message") or error.get(
                                    "name"
                                )
                                raise KiloError(f"Kilo execution failed: {detail}")
                            elif event_type == "permission.updated":
                                if props.get("id"):
                                    await self._reject_permission(
                                        client, session_id, props["id"], target
                                    )
                finally:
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
        on_chunk: Optional[Callable[[str], None]] = None,
        **kwargs,
    ) -> str:
        parts: list[str] = []
        async for chunk in self.stream_answer(repo_id, question, **kwargs):
            parts.append(chunk)
            if on_chunk is not None:
                result = on_chunk(chunk)
                if inspect.isawaitable(result):
                    await result
        return "".join(parts)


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
