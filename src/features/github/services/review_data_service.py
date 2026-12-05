import httpx

from src.config.constants import GITHUB_API_BASE
from src.features.github.services.app_service import GitHubAppService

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
    ) -> list:
        results: list = []
        for page in range(1, MAX_PAGES + 1):
            response = await client.get(
                url,
                params={**(params or {}), "per_page": PER_PAGE, "page": page},
            )
            if response.status_code != 200:
                raise RuntimeError(
                    f"GitHub API returned {response.status_code} for {url}"
                )
            items = response.json()
            if not isinstance(items, list):
                raise RuntimeError(f"Unexpected GitHub response for {url}")
            results.extend(items)
            if len(items) < PER_PAGE:
                break
        return results

    async def fetch_snapshot(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        installation_id: str,
    ) -> dict:
        base = f"{GITHUB_API_BASE}/repos/{owner}/{repo}"
        pulls = f"{base}/pulls/{pr_number}"
        async with await self._client(installation_id) as client:
            pr_response = await client.get(pulls)
            if pr_response.status_code != 200:
                raise RuntimeError(
                    f"GitHub API returned {pr_response.status_code} for {pulls}"
                )
            pr = pr_response.json()
            files = await self._get_all(client, f"{pulls}/files")
            inline_comments = await self._get_all(client, f"{pulls}/comments")
            issue_comments = await self._get_all(client, f"{base}/issues/{pr_number}/comments")
            reviews = await self._get_all(client, f"{pulls}/reviews")
            commits = await self._get_all(client, f"{pulls}/commits")

        return {
            "pr_meta": self._map_meta(pr),
            "files": [self._map_file(item) for item in files],
            "comments": (
                [self._map_inline_comment(item) for item in inline_comments]
                + [self._map_issue_comment(item) for item in issue_comments]
                + [self._map_review(item) for item in reviews if item.get("body")]
            ),
            "commits": [self._map_commit(item) for item in commits],
        }

    async def fetch_checks(
        self,
        owner: str,
        repo: str,
        head_sha: str,
        installation_id: str,
    ) -> list:
        url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/commits/{head_sha}/check-runs"
        async with await self._client(installation_id) as client:
            items = await self._get_all(client, url)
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
            "html_url": item.get("html_url"),
        }
