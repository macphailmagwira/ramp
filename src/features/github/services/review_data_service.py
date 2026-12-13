import logging
import time

import httpx

from src.config.constants import API_MAIN_LOGGER_NAME_PREFIX, GITHUB_API_BASE
from src.config.logging_config import payload_bytes
from src.features.github.services.app_service import GitHubAppService

logger = logging.getLogger(f"{API_MAIN_LOGGER_NAME_PREFIX}.review.data")
MAX_PAGES = 30
PER_PAGE = 100


class GitHubReviewDataService:
    def __init__(self, app_service: GitHubAppService | None = None):
        self._app_service = app_service or GitHubAppService()

    async def _client(self, installation_id: str) -> httpx.AsyncClient:
        token = await self._app_service.get_installation_token(installation_id)
        return httpx.AsyncClient(headers=GitHubAppService._headers(token), timeout=30.0)

    async def _get_all(
        self,
        client: httpx.AsyncClient,
        url: str,
        params: dict | None = None,
        *,
        list_key: str | None = None,
    ) -> list:
        results: list = []
        for page in range(1, MAX_PAGES + 1):
            response = await client.get(
                url,
                params={**(params or {}), "per_page": PER_PAGE, "page": page},
            )
            if response.status_code != 200:
                logger.warning(
                    "GitHub list request failed | url=%s status=%d body=%r",
                    url,
                    response.status_code,
                    response.text[:200],
                )
                raise RuntimeError(
                    f"GitHub API returned {response.status_code} for {url}"
                )
            items = response.json()
            if list_key is not None and isinstance(items, dict):
                items = items.get(list_key)
            if not isinstance(items, list):
                logger.warning(
                    "GitHub list response unexpected | url=%s type=%s list_key=%s keys=%s",
                    url,
                    type(items).__name__,
                    list_key,
                    sorted(items)[:10] if isinstance(items, dict) else None,
                )
                raise RuntimeError(f"Unexpected GitHub response for {url}")
            results.extend(items)
            if len(items) < PER_PAGE:
                break
        return results

    async def _get_commit_diff(
        self,
        client: httpx.AsyncClient,
        url: str,
    ) -> dict:
        """Parents and all changed files of one commit. Raises rather than returning a partial diff."""
        files: list = []
        payload: dict = {}
        for page in range(1, MAX_PAGES + 1):
            response = await client.get(url, params={"per_page": PER_PAGE, "page": page})
            if response.status_code != 200:
                logger.warning(
                    "Commit diff request failed | url=%s status=%d",
                    url,
                    response.status_code,
                )
                raise RuntimeError(
                    f"GitHub API returned {response.status_code} for {url}"
                )
            payload = response.json()
            files.extend(payload.get("files") or [])
            if "next" not in response.links:
                break
        return {
            "parents": [p["sha"] for p in payload.get("parents") or []],
            "patches": [
                {
                    "path": item.get("filename"),
                    "status": item.get("status"),
                    "additions": item.get("additions", 0),
                    "deletions": item.get("deletions", 0),
                    "patch": item.get("patch"),
                }
                for item in files
            ],
        }

    async def fetch_snapshot(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        installation_id: str,
    ) -> dict:
        base = f"{GITHUB_API_BASE}/repos/{owner}/{repo}"
        pulls = f"{base}/pulls/{pr_number}"
        started = time.monotonic()
        logger.info(
            "PR snapshot fetching | repo=%s/%s pr_number=%d installation=%s",
            owner,
            repo,
            pr_number,
            installation_id,
        )

        async def _part(label: str, coro):
            part_started = time.monotonic()
            value = await coro
            logger.debug(
                "PR snapshot part | repo=%s/%s pr_number=%d part=%s count=%d bytes=%d elapsed_ms=%.1f",
                owner,
                repo,
                pr_number,
                label,
                len(value),
                payload_bytes(value),
                (time.monotonic() - part_started) * 1000,
            )
            return value

        async with await self._client(installation_id) as client:
            pr_response = await client.get(pulls)
            if pr_response.status_code != 200:
                logger.warning(
                    "PR snapshot metadata failed | repo=%s/%s pr_number=%d status=%d body=%r",
                    owner,
                    repo,
                    pr_number,
                    pr_response.status_code,
                    pr_response.text[:200],
                )
                raise RuntimeError(
                    f"GitHub API returned {pr_response.status_code} for {pulls}"
                )
            pr = pr_response.json()
            logger.debug(
                "PR snapshot part | repo=%s/%s pr_number=%d part=metadata bytes=%d elapsed_ms=%.1f",
                owner,
                repo,
                pr_number,
                payload_bytes(pr),
                (time.monotonic() - started) * 1000,
            )
            files = await _part("files", self._get_all(client, f"{pulls}/files"))
            inline_comments = await _part("inline_comments", self._get_all(client, f"{pulls}/comments"))
            issue_comments = await _part(
                "issue_comments", self._get_all(client, f"{base}/issues/{pr_number}/comments")
            )
            reviews = await _part("reviews", self._get_all(client, f"{pulls}/reviews"))
            commits = await _part("commits", self._get_all(client, f"{pulls}/commits"))
            commit_diffs = []
            logger.debug(
                "PR snapshot commit diffs starting | repo=%s/%s pr_number=%d commits=%d",
                owner,
                repo,
                pr_number,
                len(commits),
            )
            for commit in commits:
                sha = commit.get("sha")
                if not sha:
                    continue
                commit_started = time.monotonic()
                diff = await self._get_commit_diff(client, f"{base}/commits/{sha}")
                commit_diffs.append({"sha": sha, **diff})
                logger.debug(
                    "PR snapshot commit diff | repo=%s/%s pr_number=%d sha=%s patches=%d bytes=%d elapsed_ms=%.1f",
                    owner,
                    repo,
                    pr_number,
                    sha,
                    len(diff.get("patches") or []),
                    payload_bytes(diff),
                    (time.monotonic() - commit_started) * 1000,
                )
            logger.debug(
                "PR snapshot parts | repo=%s/%s pr_number=%d files=%d inline=%d issues=%d reviews=%d commits=%d",
                owner,
                repo,
                pr_number,
                len(files),
                len(inline_comments),
                len(issue_comments),
                len(reviews),
                len(commits),
            )

        result = {
            "pr_meta": self._map_meta(pr),
            "files": [self._map_file(item) for item in files],
            "comments": (
                [self._map_inline_comment(item) for item in inline_comments]
                + [self._map_issue_comment(item) for item in issue_comments]
                + [self._map_review(item) for item in reviews if item.get("body")]
            ),
            "commits": [self._map_commit(item) for item in commits],
            "commit_diffs": commit_diffs,
        }
        logger.info(
            "PR snapshot fetched | repo=%s/%s pr_number=%d files=%d comments=%d commits=%d commit_diffs=%d bytes=%d elapsed_ms=%.1f",
            owner,
            repo,
            pr_number,
            len(result["files"]),
            len(result["comments"]),
            len(result["commits"]),
            len(commit_diffs),
            payload_bytes(result),
            (time.monotonic() - started) * 1000,
        )
        return result

    async def fetch_checks(
        self,
        owner: str,
        repo: str,
        head_sha: str,
        installation_id: str,
    ) -> list:
        url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/commits/{head_sha}/check-runs"
        logger.info("PR checks fetching | repo=%s/%s head_sha=%s", owner, repo, head_sha)
        async with await self._client(installation_id) as client:
            items = await self._get_all(client, url, list_key="check_runs")
        logger.info("PR checks fetched | repo=%s/%s head_sha=%s count=%d", owner, repo, head_sha, len(items))
        return [
            {
                "name": item.get("name"),
                "status": item.get("status"),
                "conclusion": item.get("conclusion"),
                "html_url": item.get("html_url"),
                "started_at": item.get("started_at"),
                "completed_at": item.get("completed_at"),
            }
            for item in items
        ]

    @staticmethod
    def _map_meta(pr: dict) -> dict:
        head = pr.get("head") or {}
        base = pr.get("base") or {}
        user = pr.get("user") or {}
        head_repo = head.get("repo") or {}
        base_repo = base.get("repo") or {}
        return {
            "body": pr.get("body"),
            "html_url": pr.get("html_url"),
            "created_at": pr.get("created_at"),
            "updated_at": pr.get("updated_at"),
            "merged_at": pr.get("merged_at"),
            "draft": bool(pr.get("draft")),
            "mergeable": pr.get("mergeable"),
            "mergeable_state": pr.get("mergeable_state"),
            "commits": pr.get("commits", 0),
            "changed_files": pr.get("changed_files", 0),
            "additions": pr.get("additions", 0),
            "deletions": pr.get("deletions", 0),
            "head_ref": head.get("ref"),
            "head_sha": head.get("sha"),
            "head_repo": head_repo.get("full_name"),
            "base_ref": base.get("ref"),
            "base_repo": base_repo.get("full_name"),
            "author": user.get("login"),
            "avatar_url": user.get("avatar_url"),
            "labels": [
                label.get("name") for label in pr.get("labels", []) if label.get("name")
            ],
            "assignees": [
                user.get("login") for user in pr.get("assignees", []) if user.get("login")
            ],
            "requested_reviewers": [
                reviewer.get("login")
                for reviewer in pr.get("requested_reviewers", [])
                if reviewer.get("login")
            ],
        }

    @staticmethod
    def _map_file(item: dict) -> dict:
        return {
            "path": item.get("filename"),
            "previous_path": item.get("previous_filename"),
            "status": item.get("status"),
            "additions": item.get("additions", 0),
            "deletions": item.get("deletions", 0),
            "changes": item.get("changes", 0),
            "patch": item.get("patch"),
        }

    @staticmethod
    def _map_inline_comment(item: dict) -> dict:
        user = item.get("user") or {}
        line = item.get("line")
        if line is None:
            line = item.get("original_line")
        return {
            "source": "inline",
            "path": item.get("path"),
            "line": line,
            "diff_hunk": item.get("diff_hunk"),
            "body": item.get("body"),
            "author": user.get("login"),
            "avatar_url": user.get("avatar_url"),
            "created_at": item.get("created_at"),
        }

    @staticmethod
    def _map_issue_comment(item: dict) -> dict:
        user = item.get("user") or {}
        return {
            "source": "issue",
            "path": None,
            "line": None,
            "body": item.get("body"),
            "author": user.get("login"),
            "avatar_url": user.get("avatar_url"),
            "created_at": item.get("created_at"),
        }

    @staticmethod
    def _map_review(item: dict) -> dict:
        user = item.get("user") or {}
        return {
            "source": "review",
            "state": item.get("state"),
            "path": None,
            "line": None,
            "body": item.get("body"),
            "author": user.get("login"),
            "avatar_url": user.get("avatar_url"),
            "created_at": item.get("submitted_at") or item.get("created_at"),
        }

    @staticmethod
    def _map_commit(item: dict) -> dict:
        commit = item.get("commit") or {}
        author = commit.get("author") or {}
        return {
            "sha": item.get("sha"),
            "message": commit.get("message"),
            "author": author.get("name"),
            "author_login": (item.get("author") or {}).get("login"),
            "date": author.get("date"),
            "file_count": len(item.get("files") or []),
            "stats": item.get("stats") or {},
            "html_url": item.get("html_url"),
        }