import base64
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException
from jose import jwt

from src.config import settings
from src.config.constants import GITHUB_API_BASE
from src.features.github.schema import GitHubRepoListSchema, GitHubRepoSchema


class GitHubAppService:
    def _private_key(self) -> str:
        key = settings.GITHUB_APP_PRIVATE_KEY
        if not key:
            raise HTTPException(status_code=500, detail="GitHub App private key is not configured.")
        key = key.replace("\\n", "\n")
        if "BEGIN" not in key:
            try:
                key = base64.b64decode(key).decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                pass
        return key

    def _create_jwt(self) -> str:
        if not settings.GITHUB_APP_ID:
            raise HTTPException(status_code=500, detail="GitHub App ID is not configured.")
        now = datetime.now(timezone.utc)
        payload = {
            "iat": int((now - timedelta(minutes=1)).timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
            "iss": settings.GITHUB_APP_ID,
        }
        return jwt.encode(payload, self._private_key(), algorithm="RS256")

    async def get_installation_token(self, installation_id: str) -> str:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{GITHUB_API_BASE}/app/installations/{installation_id}/access_tokens",
                headers={
                    "Authorization": f"Bearer {self._create_jwt()}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        if response.status_code == 401:
            raise HTTPException(
                status_code=401,
                detail="GitHub App credentials are invalid. Check the App ID and private key.",
            )
        if response.status_code != 201:
            raise HTTPException(status_code=502, detail="Failed to get GitHub App installation token.")
        return response.json()["token"]

    async def uninstall(self, installation_id: str) -> None:
        async with httpx.AsyncClient() as client:
            response = await client.delete(
                f"{GITHUB_API_BASE}/app/installations/{installation_id}",
                headers={
                    "Authorization": f"Bearer {self._create_jwt()}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        if response.status_code not in (204, 404):
            raise HTTPException(status_code=502, detail="Failed to uninstall GitHub App.")

    @staticmethod
    def _headers(token: str) -> dict:
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def list_repositories(self, installation_id: str) -> GitHubRepoListSchema:
        token = await self.get_installation_token(installation_id)
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{GITHUB_API_BASE}/installation/repositories",
                headers=self._headers(token),
                params={"per_page": 100, "page": 1},
            )
        if response.status_code != 200:
            raise HTTPException(status_code=502, detail="Failed to list GitHub App repositories.")

        raw_repos = response.json().get("repositories", [])
        repos = [
            GitHubRepoSchema(
                id=r["id"],
                name=r["name"],
                full_name=r["full_name"],
                owner=r["owner"]["login"],
                description=r.get("description"),
                is_private=r.get("private", False),
                clone_url=r.get("clone_url") or "",
                default_branch=r.get("default_branch") or "main",
                updated_at=r.get("updated_at"),
                language=r.get("language"),
                stargazers_count=r.get("stargazers_count", 0),
                forks_count=r.get("forks_count", 0),
            )
            for r in raw_repos
        ]
        return GitHubRepoListSchema(repositories=repos, total=len(repos))
