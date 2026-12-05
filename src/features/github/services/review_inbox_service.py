from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.features.github.models import (
    ConnectedRepository,
    PullRequest,
    PullRequestReviewCommit,
)
from src.features.inbox.models import InboxItem
from src.features.inbox.schema import InboxItemCreate
from src.features.user.models import User


class ReviewInboxService:
    @staticmethod
    def _source_ref(pull_request: PullRequest) -> str:
        return f"pr-review:{pull_request.id}"

    @staticmethod
    async def _user_ids(db: AsyncSession, account_id) -> list:
        return list(
            (
                await db.execute(select(User.id).where(User.account_id == account_id))
            ).scalars().all()
        )

    @staticmethod
    def _activity(icon: str, text: str, now: datetime) -> dict:
        return {"icon": icon, "text": text, "time": now.isoformat()}

    def _payload(
        self,
        pull_request: PullRequest,
        repo: ConnectedRepository,
        now: datetime,
        activity: list,
    ) -> InboxItemCreate:
        return InboxItemCreate(
            category="review",
            title=pull_request.title or f"Pull request #{pull_request.pr_number}",
            context=[repo.full_name, f"#{pull_request.pr_number}"],
            actor=pull_request.author or "GitHub",
            action="opened a pull request",
            timestamp=now,
            preview="Ramp is reviewing this pull request. Open the review to follow its progress.",
            activity=activity,
            action_label="Review PR",
            url=f"https://github.com/{repo.full_name}/pull/{pull_request.pr_number}",
            source_ref=self._source_ref(pull_request),
        )

    async def _insert(self, db: AsyncSession, account_id, payload: InboxItemCreate) -> None:
        for user_id in await self._user_ids(db, account_id):
            values = payload.model_dump()
            values["user_id"] = user_id
            await db.execute(
                pg_insert(InboxItem)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["user_id", "source_ref"])
            )

    async def create_for_new_pr(
        self,
        db: AsyncSession,
        pull_request: PullRequest,
        repo: ConnectedRepository,
    ) -> None:
        now = datetime.now(timezone.utc)
        activity = [
            self._activity(
                "git-pull-request",
                f"Pull request #{pull_request.pr_number} opened — review queued",
                now,
            )
        ]
        await self._insert(db, repo.account_id, self._payload(pull_request, repo, now, activity))

    async def append(
        self,
        db: AsyncSession,
        pull_request: PullRequest,
        repo: ConnectedRepository,
        entry: dict,
        *,
        mark_unread: bool = False,
        action: str | None = None,
        preview: str | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        source_ref = self._source_ref(pull_request)
        items = (
            await db.execute(
                select(InboxItem).where(InboxItem.source_ref == source_ref)
            )
        ).scalars().all()
        if not items:
            payload = self._payload(pull_request, repo, now, [entry])
            if action:
                payload.action = action
            if preview:
                payload.preview = preview
            await self._insert(db, repo.account_id, payload)
            return

        for item in items:
            item.activity = [*(item.activity or []), entry]
            item.timestamp = now
            item.cleared = False
            if mark_unread:
                item.unread = True
            if action:
                item.action = action
            if preview:
                item.preview = preview

    async def append_commit(
        self,
        db: AsyncSession,
        pull_request: PullRequest,
        repo: ConnectedRepository,
        review: PullRequestReviewCommit,
    ) -> None:
        await self.append(
            db,
            pull_request,
            repo,
            self._activity(
                "git-pull-request",
                f"New commit {review.head_sha[:7]} pushed — review queued",
                datetime.now(timezone.utc),
            ),
            action="pushed a new commit",
            preview=f"Commit {review.head_sha[:7]} is being reviewed. Open the review to follow its progress.",
        )

    async def append_ready(
        self,
        db: AsyncSession,
        pull_request: PullRequest,
        repo: ConnectedRepository,
        review: PullRequestReviewCommit,
    ) -> None:
        await self.append(
            db,
            pull_request,
            repo,
            self._activity(
                "check",
                f"Review ready for commit {review.head_sha[:7]}",
                datetime.now(timezone.utc),
            ),
            mark_unread=True,
            action="has a ready review",
            preview=(
                f"Ramp finished reviewing commit {review.head_sha[:7]}. "
                "Open the review to see the diff, checks, and comments."
            ),
        )
