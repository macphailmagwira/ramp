import asyncio
import logging
import uuid

from sqlalchemy import select

from src.config.constants import API_MAIN_LOGGER_NAME_PREFIX
from src.core.celery_app import app
from src.db.session import create_worker_session_factory
from src.features.github.models import (
    ConnectedRepository,
    GitHubAppInstallation,
    PullRequest,
    PullRequestReviewCommit,
)
from src.features.github.services.review_data_service import GitHubReviewDataService
from src.features.github.services.review_inbox_service import ReviewInboxService
from src.features.github.services.scanner_service import RepoScannerService
from src.features.github.services.summary_service import generate_summaries

logger = logging.getLogger(f"{API_MAIN_LOGGER_NAME_PREFIX}.scanner.tasks")
review_logger = logging.getLogger(f"{API_MAIN_LOGGER_NAME_PREFIX}.review.tasks")
review_logger.setLevel(logging.INFO)


@app.task(
    bind=True,
    name="scanner.scan_repository",
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
)
def scan_repository_task( 
    self,
    connected_repo_id: str,
    user_id: str,
    clone_url: str,
    access_token: str,
    default_branch: str = "main",
):
    logger.info(
        "Starting repo scan | repo=%s user=%s branch=%s",
        connected_repo_id, user_id, default_branch,
    )

    async def _process():
        logger.debug("Opening DB session for repo=%s", connected_repo_id)
        # Create engine in the current event loop to avoid loop mismatch
        SessionLocal = create_worker_session_factory()
        async with SessionLocal() as db:
            svc = RepoScannerService(db)

            logger.debug(
                "Handing off to RepoScannerService | repo=%s clone_url=%s",
                connected_repo_id, clone_url,
            )

            count = await svc.scan(
                connected_repo_id=uuid.UUID(connected_repo_id),
                user_id=uuid.UUID(user_id),
                clone_url=clone_url,
                access_token=access_token,
                default_branch=default_branch,
            )

            logger.debug("DB session closing for repo=%s", connected_repo_id)
            return count

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            count = loop.run_until_complete(_process())
        finally:
            loop.close()
        logger.info(
            "Repo scan complete | repo=%s user=%s files_indexed=%d",
            connected_repo_id, user_id, count,
        )
        return {"status": "success", "files_indexed": count}

    except Exception as exc:
        logger.exception(
            "Repo scan failed | repo=%s user=%s attempt=%d/%d error=%s",
            connected_repo_id, user_id,
            self.request.retries + 1, self.max_retries + 1,
            str(exc),
        )
        raise self.retry(exc=exc)


@app.task(
    bind=True,
    name="github.review_pr",
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
)
def review_pr_task(self, review_id: str):
    review_logger.info("Starting PR review | review=%s", review_id)

    async def _process():
        async with create_worker_session_factory()() as db:
            review = await db.get(PullRequestReviewCommit, uuid.UUID(review_id))
            if review is None:
                review_logger.warning("PR review row not found | review=%s", review_id)
                return
            review.status = "running"
            await db.commit()
            try:
                pull_request = await db.get(PullRequest, review.pr_id)
                if pull_request is None:
                    raise RuntimeError("Pull request not found for review")
                repo = await db.get(ConnectedRepository, pull_request.connected_repo_id)
                if repo is None:
                    raise RuntimeError("Connected repository not found for review")
                installation = (
                    await db.execute(
                        select(GitHubAppInstallation).where(
                            GitHubAppInstallation.account_id == repo.account_id
                        )
                    )
                ).scalars().first()
                if installation is None:
                    raise RuntimeError("GitHub App installation not found for review")
                snapshot = await GitHubReviewDataService().fetch_snapshot(
                    owner=repo.owner,
                    repo=repo.name,
                    pr_number=pull_request.pr_number,
                    installation_id=installation.installation_id,
                )
                review.pr_meta = snapshot["pr_meta"]
                review.files = snapshot["files"]
                review.comments = snapshot["comments"]
                review.commits = snapshot["commits"]

                if (review.summaries or {}).get("status") != "ready":
                    review.summaries = {"status": "pending"}
                    await db.commit()
                    review.summaries = await generate_summaries(
                        snapshot,
                        repo_id=str(repo.id),
                        clone_url=repo.clone_url,
                        head_sha=review.head_sha,
                    )

                await ReviewInboxService().append_ready(db, pull_request, repo, review)

                review.status = "ready"
            except Exception:
                review.status = "failed"
                await db.commit()
                raise
            await db.commit()
            review_logger.info("PR review ready | review=%s", review_id)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(_process())
    except Exception as exc:
        review_logger.exception(
            "PR review failed | review=%s attempt=%d/%d error=%s",
            review_id,
            self.request.retries + 1,
            self.max_retries + 1,
            str(exc),
        )
        raise self.retry(exc=exc)
    finally:
        loop.close()
