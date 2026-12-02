from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable

from .config import MonitorConfig
from .fetcher import WorkanaFetcher, compute_backoff_seconds
from .filters import evaluate_job
from .models import FetchBlockedError, FetchNetworkError, ParseError
from .parser import parse_workana_jobs_html
from .storage import JobStorage
from .telegram import (
    TelegramNotifier,
    format_block_alert_message,
    format_job_message,
    format_seed_message,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class CycleStats:
    searches_ok: int = 0
    searches_blocked: int = 0
    searches_failed: int = 0
    jobs_fetched: int = 0
    jobs_seeded: int = 0
    jobs_filtered: int = 0
    jobs_notified: int = 0
    jobs_notify_failed: int = 0
    recommended_backoff_seconds: int = 0


class WorkanaMonitor:
    def __init__(
        self,
        config: MonitorConfig,
        storage: JobStorage,
        fetcher: WorkanaFetcher,
        notifier: TelegramNotifier,
        *,
        dry_run: bool = False,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config
        self._storage = storage
        self._fetcher = fetcher
        self._notifier = notifier
        self._dry_run = dry_run
        self._sleep = sleep_fn
        self._consecutive_blocks = 0

    @property
    def consecutive_blocks(self) -> int:
        return self._consecutive_blocks

    def run_cycle(self) -> CycleStats:
        stats = CycleStats()
        is_seed_cycle = (
            not self._dry_run
            and self._config.seed_on_first_run
            and not self._storage.is_initialized()
        )
        if is_seed_cycle:
            logger.info("First run detected with seed_on_first_run=true; indexing baseline jobs without alerts.")

        cycle_seen_slugs: set[str] = set()
        any_blocked = False
        first_block_error: FetchBlockedError | None = None

        for idx, search in enumerate(self._config.searches):
            if idx > 0 and self._config.inter_search_delay_seconds > 0:
                self._sleep(self._config.inter_search_delay_seconds)

            logger.info("Checking search %r", search.name)
            try:
                html_text = self._fetcher.fetch_html(search.url)
                jobs = parse_workana_jobs_html(html_text, search_name=search.name)
            except FetchBlockedError as exc:
                stats.searches_blocked += 1
                any_blocked = True
                if first_block_error is None:
                    first_block_error = exc
                logger.warning("Blocked on search %r: %s", search.name, exc)
                continue
            except (FetchNetworkError, ParseError) as exc:
                stats.searches_failed += 1
                logger.error("Error on search %r: %s", search.name, exc)
                continue

            stats.searches_ok += 1
            stats.jobs_fetched += len(jobs)
            logger.info("Parsed %d jobs from %r", len(jobs), search.name)

            effective_filters = self._config.effective_filters(search)
            for job in jobs:
                if job.slug in cycle_seen_slugs:
                    continue
                cycle_seen_slugs.add(job.slug)

                existing = self._storage.get_job(job.slug)
                if existing is not None:
                    if not self._dry_run:
                        self._storage.upsert_seen_job(job)
                    if existing["filter_status"] != "pending" or existing["notified"] == 1:
                        continue

                if is_seed_cycle:
                    self._storage.upsert_seen_job(job, notified=False, filter_status="seeded")
                    stats.jobs_seeded += 1
                    continue

                result = evaluate_job(job, effective_filters)
                if not result.accepted:
                    if not self._dry_run:
                        self._storage.upsert_seen_job(job, notified=False, filter_status="filtered_out")
                        self._storage.mark_filter_status(job.slug, "filtered_out")
                    else:
                        logger.info(
                            "[DRY-RUN] FILTERED job=%s bids=%s reason=%s",
                            job.slug,
                            job.bids_count,
                            result.reject_reason,
                        )
                    stats.jobs_filtered += 1
                    logger.debug("Filtered job %s (%s)", job.slug, result.reject_reason)
                    continue

                if self._dry_run:
                    logger.info(
                        "[DRY-RUN] MATCH job=%s bids=%s budget=%r verified=%s matches=%s",
                        job.slug,
                        job.bids_count,
                        job.budget,
                        job.has_verified_payment,
                        result.matched_include_keywords,
                    )
                    stats.jobs_notified += 1
                    continue

                self._storage.upsert_seen_job(job, notified=False, filter_status="pending")
                message = format_job_message(
                    job,
                    matched_keywords=result.matched_include_keywords,
                    description_max_chars=self._config.description_max_chars,
                )

                if self._notifier.send_html(message):
                    self._storage.mark_notified(job.slug)
                    stats.jobs_notified += 1
                    logger.info(
                        "Notified job=%s bids=%s verified=%s matches=%s",
                        job.slug,
                        job.bids_count,
                        job.has_verified_payment,
                        result.matched_include_keywords,
                    )
                else:
                    stats.jobs_notify_failed += 1
                    logger.error("Telegram notification failed for job=%s; will retry later.", job.slug)

        if is_seed_cycle and stats.searches_ok > 0:
            self._storage.mark_initialized()
            logger.info("Baseline seed complete: %d jobs indexed.", stats.jobs_seeded)
            if self._config.notify_on_startup_seed and not self._dry_run:
                seed_msg = format_seed_message(
                    indexed_count=stats.jobs_seeded,
                    searches_count=stats.searches_ok,
                )
                self._notifier.send_html(seed_msg)

        if any_blocked and first_block_error is not None:
            self._consecutive_blocks += 1
            backoff = compute_backoff_seconds(
                self._consecutive_blocks,
                base_seconds=self._config.backoff_base_seconds,
                max_seconds=self._config.backoff_max_seconds,
            )
            stats.recommended_backoff_seconds = backoff
            logger.warning(
                "Applying exponential backoff: %ds (consecutive_blocks=%d)",
                backoff,
                self._consecutive_blocks,
            )
            self._maybe_send_block_alert(first_block_error, backoff)
        elif stats.searches_ok > 0:
            if self._consecutive_blocks > 0:
                logger.info("Access restored; resetting consecutive block counter.")
            self._consecutive_blocks = 0

        return stats

    def _maybe_send_block_alert(self, error: FetchBlockedError, backoff_seconds: int) -> None:
        if self._dry_run:
            logger.warning("[DRY-RUN] Block alert suppressed: %s", error)
            return

        if not self._storage.can_send_block_alert(self._config.block_alert_cooldown_seconds):
            logger.info("Block alert skipped due to active cooldown.")
            return

        alert = format_block_alert_message(
            url=error.url,
            status_code=error.status_code,
            reason=error.reason,
            backoff_seconds=backoff_seconds,
        )
        if self._notifier.send_html(alert):
            self._storage.record_block_alert()
            logger.info("Sent block notification alert to Telegram.")
