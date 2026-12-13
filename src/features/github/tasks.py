import asyncio
import logging
import time
import uuid

from sqlalchemy import select

from src.config.constants import API_MAIN_LOGGER_NAME_PREFIX
from src.config.logging_config import payload_bytes
from src.core.celery_app import app
from src.db.session import create_worker_session_factory
from src.features.github.models import (
    ConnectedRepository,
    GitHubAppInstallation,
    PullRequest,
    PullRequestReviewCommit,
    ReviewMappingError,
)
from src.features.github.services.app_service import GitHubAppService
from src.features.github.services.review_data_service import GitHubReviewDataService
from src.features.github.services.review_inbox_service import ReviewInboxService
from src.features.github.services.scanner_service import RepoScannerService
from src.features.github.services.summary_service import generate_summaries

logger = logging.getLogger(f"{API_MAIN_LOGGER_NAME_PREFIX}.scanner.tasks")
review_logger = logging.getLogger(f"{API_MAIN_LOGGER_NAME_PREFIX}.review.tasks")

# Summary outcomes that complete the review normally.
_COMPLETED_SUMMARY_STATUSES = {"ready", "no_changes", "unsupported_framework"}

_MAPPING_ERROR_TYPES = {"unsupported_framework", "unmapped_path"}

# Retrying the whole PR pipeline is unlikely to fix these.
_NON_RETRYABLE_SUMMARY_ERRORS = _MAPPING_ERROR_TYPES | {"summary_timeout"}


class NonRetryableReviewError(RuntimeError):
    """Failure that should not be retried by Celery."""


def _is_non_retryable_summary_failure(result: dict) -> bool:
    return result.get("error_type") in _NON_RETRYABLE_SUMMARY_ERRORS


async def _record_mapping_errors(db, review, repo, result: dict) -> None:
    """Persist typed layer-mapping failures in the review's transaction.

    One row per distinct path/type; repeat failures increment ``count`` so the
    table becomes a durable list of framework-library gaps to fix.
    """
    error_type = result.get("error_type")
    if error_type not in _MAPPING_ERROR_TYPES:
        return
    framework = result.get("framework") or repo.framework or ""
    message = str(result.get("error") or "")
    if error_type == "unmapped_path":
        paths = result.get("paths") or [""]
    else:
        paths = [""]

    for path in paths:
        existing = (
            await db.execute(
                select(ReviewMappingError).where(
                    ReviewMappingError.review_id == review.id,
                    ReviewMappingError.error_type == error_type,
                    ReviewMappingError.path == path,
                )
            )
        ).scalars().first()
        if existing is not None:
            existing.count += 1
            existing.message = message
            continue
        db.add(
            ReviewMappingError(
                review_id=review.id,
                connected_repo_id=repo.id,
                framework=framework,
                path=path,
                error_type=error_type,
                message=message,
                count=1,
            )
        )
    review_logger.error(
        "Layer mapping errors recorded | review=%s framework=%s type=%s count=%d",
        review.id,
        framework,
        error_type,
        len(paths),
    )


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
    attempt = self.request.retries + 1
    started = time.monotonic()
    review_logger.info(
        "PR review task started | review=%s attempt=%d max_attempts=%d",
        review_id,
        attempt,
        self.max_retries + 1,
    )

    async def _process():
        stage = "load-review"
        async with create_worker_session_factory()() as db:
            review = await db.get(PullRequestReviewCommit, uuid.UUID(review_id))
            if review is None:
                review_logger.warning("PR review row not found | review=%s", review_id)
                return
            review_logger.info(
                "PR review loaded | review=%s pr_id=%s head_sha=%s status=%s sequence=%d",
                review_id,
                review.pr_id,
                review.head_sha,
                review.status,
                review.commit_sequence or 0,
            )
            review.status = "running"
            await db.commit()
            try:
                stage = "load-context"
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
                review_logger.info(
                    "PR review context loaded | review=%s repo=%s/%s pr_number=%d installation=%s",
                    review_id,
                    repo.owner,
                    repo.name,
                    pull_request.pr_number,
                    installation.installation_id,
                )
                review_logger.debug(
                    "PR review context stage done | review=%s stage=load-context repo_id=%s framework=%s elapsed_ms=%.1f",
                    review_id,
                    repo.id,
                    repo.framework,
                    (time.monotonic() - started) * 1000,
                )

                stage = "fetch-snapshot"
                snapshot_started = time.monotonic()
                snapshot = await GitHubReviewDataService().fetch_snapshot(
                    owner=repo.owner,
                    repo=repo.name,
                    pr_number=pull_request.pr_number,
                    installation_id=installation.installation_id,
                )
                review_logger.info(
                    "PR snapshot fetched | review=%s files=%d comments=%d commits=%d elapsed_ms=%.1f",
                    review_id,
                    len(snapshot.get("files") or []),
                    len(snapshot.get("comments") or []),
                    len(snapshot.get("commits") or []),
                    (time.monotonic() - snapshot_started) * 1000,
                )
                review_logger.debug(
                    "PR review snapshot stage done | review=%s stage=fetch-snapshot bytes=%d patches=%d elapsed_ms=%.1f",
                    review_id,
                    payload_bytes(snapshot),
                    sum(len(d.get("patches") or []) for d in snapshot.get("commit_diffs") or []),
                    (time.monotonic() - snapshot_started) * 1000,
                )

                stage = "store-snapshot"
                review.pr_meta = snapshot["pr_meta"]
                review.files = snapshot["files"]
                review.comments = snapshot["comments"]
                review.commits = snapshot["commits"]
                review.commit_diffs = snapshot["commit_diffs"]
                review_logger.debug(
                    "PR review store stage done | review=%s stage=store-snapshot files=%d comments=%d commits=%d",
                    review_id,
                    len(review.files),
                    len(review.comments),
                    len(review.commits),
                )

                stage = "generate-summaries"
                existing = review.summaries or {}
                if existing.get("status") == "ready":
                    review_logger.info(
                        "PR summaries reused | review=%s generated_at=%s",
                        review_id,
                        existing.get("generated_at"),
                    )
                    review_logger.debug(
                        "PR review summaries stage skipped | review=%s stage=generate-summaries reason=ready result_bytes=%d",
                        review_id,
                        payload_bytes(existing),
                    )
                else:
                    review_logger.info(
                        "PR summaries generating | review=%s previous_status=%s",
                        review_id,
                        existing.get("status") or "none",
                    )
                    review.summaries = {"status": "pending"}
                    await db.commit()
                    summary_started = time.monotonic()
                    review_logger.debug(
                        "PR review summaries stage starting | review=%s stage=generate-summaries input_bytes=%d files=%d",
                        review_id,
                        payload_bytes(snapshot),
                        len(snapshot.get("files") or []),
                    )
                    clone_token = await GitHubAppService().get_installation_token(
                        installation.installation_id
                    )
                    result = await generate_summaries(
                        snapshot,
                        repo_id=str(repo.id),
                        clone_url=repo.clone_url,
                        head_sha=review.head_sha,
                        framework=repo.framework,
                        clone_token=clone_token,
                    )
                    review.summaries = result
                    status = result.get("status")
                    elapsed_ms = (time.monotonic() - summary_started) * 1000
                    review_logger.debug(
                        "PR review summaries stage done | review=%s stage=generate-summaries status=%s error_type=%s result_bytes=%d elapsed_ms=%.1f",
                        review_id,
                        status,
                        result.get("error_type"),
                        payload_bytes(result),
                        elapsed_ms,
                    )
                    if status == "unsupported_framework":
                        await _record_mapping_errors(
                            db,
                            review,
                            repo,
                            {"error_type": status, "error": result.get("message")},
                        )

                    if status in _COMPLETED_SUMMARY_STATUSES:
                        review_logger.info(
                            "PR summaries done | review=%s status=%s layers=%d commits=%d elapsed_ms=%.1f",
                            review_id,
                            status,
                            len(result.get("layers") or []),
                            len(result.get("commits") or []),
                            elapsed_ms,
                        )
                    else:
                        await _record_mapping_errors(db, review, repo, result)
                        review_logger.error(
                            "PR summaries failed | review=%s type=%s error=%s elapsed_ms=%.1f",
                            review_id,
                            result.get("error_type"),
                            result.get("error"),
                            elapsed_ms,
                        )
                        error_class = (
                            NonRetryableReviewError
                            if _is_non_retryable_summary_failure(result)
                            else RuntimeError
                        )
                        raise error_class(
                            f"Summaries failed for review {review_id}: {result.get('error')}"
                        )

                stage = "append-inbox"
                inbox_started = time.monotonic()
                await ReviewInboxService().append_ready(db, pull_request, repo, review)
                review_logger.debug(
                    "PR review inbox stage done | review=%s stage=append-inbox elapsed_ms=%.1f",
                    review_id,
                    (time.monotonic() - inbox_started) * 1000,
                )

                review.status = "ready"
            except Exception as exc:
                review.status = "failed"
                failure = dict(review.summaries or {})
                failure.setdefault("status", "failed")
                if not failure.get("error"):
                    failure["error"] = f"pipeline stage '{stage}': {exc}"
                failure["stage"] = stage
                review.summaries = failure
                await db.commit()
                review_logger.exception(
                    "PR review failed | review=%s stage=%s attempt=%d elapsed_ms=%.1f error=%s",
                    review_id,
                    stage,
                    attempt,
                    (time.monotonic() - started) * 1000,
                    exc,
                )
                raise
            await db.commit()
            review_logger.info(
                "PR review ready | review=%s status=%s summaries=%s elapsed_ms=%.1f",
                review_id,
                review.status,
                (review.summaries or {}).get("status"),
                (time.monotonic() - started) * 1000,
            )
            review_logger.debug(
                "PR review pipeline done | review=%s status=%s summaries_bytes=%d elapsed_ms=%.1f",
                review_id,
                review.status,
                payload_bytes(review.summaries or {}),
                (time.monotonic() - started) * 1000,
            )

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(_process())
    except NonRetryableReviewError as exc:
        review_logger.error(
            "PR review failed permanently | review=%s attempt=%d/%d error=%s",
            review_id,
            self.request.retries + 1,
            self.max_retries + 1,
            str(exc),
        )
        raise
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