from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .config import MonitorConfig
from .email_tracker import EmailTracker
from .fetcher import WorkanaFetcher, compute_backoff_seconds
from .filters import evaluate_job
from .llm_filter import OllamaJobFilter
from .models import FetchBlockedError, FetchNetworkError, ParseError
from .sources import accept_header_for_source, parse_source_payload
from .sources.getonboard import ensure_getonboard_expand_params
from .sources.linkedin import (
    build_linkedin_job_detail_url,
    enrich_linkedin_job,
    extract_linkedin_job_id,
    parse_linkedin_job_detail_html,
)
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
    emails_updated: int = 0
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
        email_tracker: EmailTracker | None = None,
        llm_filter: OllamaJobFilter | None = None,
    ) -> None:
        self._config = config
        self._config_lock = threading.RLock()
        self._storage = storage
        self._fetcher = fetcher
        self._notifier = notifier
        self._dry_run = dry_run
        self._sleep = sleep_fn
        self._email_tracker = email_tracker
        self._llm_filter = llm_filter
        self._consecutive_blocks = 0

    def get_config(self) -> MonitorConfig:
        with self._config_lock:
            return self._config

    def update_config(self, config: MonitorConfig) -> None:
        with self._config_lock:
            self._config = config

    @property
    def consecutive_blocks(self) -> int:
        return self._consecutive_blocks

    def run_cycle(self) -> CycleStats:
        config = self.get_config()
        stats = CycleStats()
        seed_sources: set[str] = set()
        if not self._dry_run and config.seed_on_first_run:
            for search in config.searches:
                if not self._storage.is_source_initialized(search.source):
                    seed_sources.add(search.source)
        if seed_sources:
            logger.info(
                "First run detected for sources=%s with seed_on_first_run=true; "
                "indexing baseline jobs without alerts.",
                sorted(seed_sources),
            )

        cycle_seen_slugs: set[str] = set()
        any_blocked = False
        first_block_error: FetchBlockedError | None = None
        seeded_sources_ok: set[str] = set()
        seeded_searches_ok = 0
        linkedin_detail_blocked = False

        for idx, search in enumerate(config.searches):
            if idx > 0 and config.inter_search_delay_seconds > 0:
                self._sleep(config.inter_search_delay_seconds)

            is_seed_search = search.source in seed_sources
            logger.info("Checking search %r (source=%s)", search.name, search.source)
            try:
                fetch_url = (
                    ensure_getonboard_expand_params(search.url)
                    if search.source == "getonboard"
                    else search.url
                )
                payload = self._fetcher.fetch(
                    fetch_url,
                    accept=accept_header_for_source(search.source),
                    source=search.source,
                )
                jobs = parse_source_payload(
                    search.source,
                    payload,
                    search_name=search.name,
                    search_url=search.url,
                )
            except FetchBlockedError as exc:
                stats.searches_blocked += 1
                any_blocked = True
                if first_block_error is None:
                    first_block_error = exc
                logger.warning(
                    "Blocked on search %r (source=%s): %s",
                    search.name,
                    search.source,
                    exc,
                )
                continue
            except (FetchNetworkError, ParseError) as exc:
                stats.searches_failed += 1
                logger.error(
                    "Error on search %r (source=%s): %s",
                    search.name,
                    search.source,
                    exc,
                )
                continue

            stats.searches_ok += 1
            stats.jobs_fetched += len(jobs)
            if is_seed_search:
                seeded_sources_ok.add(search.source)
                seeded_searches_ok += 1
            logger.info(
                "Parsed %d jobs from %r (source=%s)",
                len(jobs),
                search.name,
                search.source,
            )

            effective_filters = config.effective_filters(search)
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

                if is_seed_search:
                    self._storage.upsert_seen_job(job, notified=False, filter_status="seeded")
                    stats.jobs_seeded += 1
                    continue

                result = evaluate_job(job, effective_filters)
                if not result.accepted:
                    if not self._dry_run:
                        self._storage.upsert_seen_job(
                            job,
                            notified=False,
                            filter_status="filtered_out",
                            reject_reason=result.reject_reason or "",
                        )
                        self._storage.mark_filter_status(
                            job.slug,
                            "filtered_out",
                            reject_reason=result.reject_reason or "",
                        )
                    else:
                        logger.info(
                            "[DRY-RUN] FILTERED source=%s job=%s bids=%s reason=%s",
                            job.source,
                            job.slug,
                            job.bids_count,
                            result.reject_reason,
                        )
                    stats.jobs_filtered += 1
                    logger.debug(
                        "Filtered job %s (source=%s, reason=%s)",
                        job.slug,
                        job.source,
                        result.reject_reason,
                    )
                    continue

                if (
                    job.source == "linkedin"
                    and effective_filters.check_remote_limits
                    and not linkedin_detail_blocked
                ):
                    job_id = extract_linkedin_job_id(job.slug) or extract_linkedin_job_id(job.url)
                    if job_id:
                        detail_url = build_linkedin_job_detail_url(job_id)
                        if config.inter_search_delay_seconds > 0:
                            self._sleep(min(config.inter_search_delay_seconds, 1.5))
                        try:
                            detail_html = self._fetcher.fetch(
                                detail_url,
                                accept=accept_header_for_source("linkedin"),
                                source="linkedin",
                            )
                            detail = parse_linkedin_job_detail_html(detail_html)
                            if detail.description or detail.workplace_type or detail.location:
                                job = enrich_linkedin_job(job, detail)
                                result = evaluate_job(job, effective_filters)
                                if not result.accepted:
                                    if not self._dry_run:
                                        self._storage.upsert_seen_job(
                                            job,
                                            notified=False,
                                            filter_status="filtered_out",
                                            reject_reason=result.reject_reason or "",
                                        )
                                        self._storage.mark_filter_status(
                                            job.slug,
                                            "filtered_out",
                                            reject_reason=result.reject_reason or "",
                                        )
                                    else:
                                        logger.info(
                                            "[DRY-RUN] FILTERED source=%s job=%s bids=%s reason=%s",
                                            job.source,
                                            job.slug,
                                            job.bids_count,
                                            result.reject_reason,
                                        )
                                    stats.jobs_filtered += 1
                                    logger.info(
                                        "Filtered LinkedIn job after detail check %s (reason=%s)",
                                        job.slug,
                                        result.reject_reason,
                                    )
                                    continue
                        except FetchBlockedError as exc:
                            linkedin_detail_blocked = True
                            logger.warning(
                                "Blocked fetching LinkedIn detail for %s; skipping remaining detail fetches this cycle: %s",
                                job.slug,
                                exc,
                            )
                        except (FetchNetworkError, ParseError) as exc:
                            logger.warning(
                                "Failed fetching LinkedIn detail for %s; continuing with card data: %s",
                                job.slug,
                                exc,
                            )

                llm_score: int | None = None
                llm_summary = ""
                if self._llm_filter is not None and self._llm_filter.is_enabled:
                    verdict = self._llm_filter.evaluate(job)
                    if verdict is None:
                        if not config.ollama.fail_open:
                            logger.warning(
                                "Skipping job=%s because Ollama returned no verdict and fail_open=false.",
                                job.slug,
                            )
                            continue
                        logger.warning(
                            "Ollama unavailable for job=%s; proceeding (fail_open=true).",
                            job.slug,
                        )
                    elif not verdict.accepted or verdict.score < config.ollama.min_score:
                        llm_reason = verdict.format_reject_reason()
                        if not self._dry_run:
                            self._storage.upsert_seen_job(
                                job,
                                notified=False,
                                filter_status="filtered_out",
                                reject_reason=llm_reason,
                            )
                            self._storage.mark_filter_status(
                                job.slug,
                                "filtered_out",
                                reject_reason=llm_reason,
                            )
                        else:
                            logger.info(
                                "[DRY-RUN] LLM_FILTERED source=%s job=%s score=%d reason=%s",
                                job.source,
                                job.slug,
                                verdict.score,
                                llm_reason,
                            )
                        stats.jobs_filtered += 1
                        logger.info(
                            "Filtered job by Ollama %s (score=%d, decision=%s, reason=%s)",
                            job.slug,
                            verdict.score,
                            verdict.decision,
                            verdict.summary(),
                        )
                        continue
                    else:
                        llm_score = verdict.score
                        llm_summary = verdict.summary()

                if self._dry_run:
                    logger.info(
                        "[DRY-RUN] MATCH source=%s job=%s title=%r loc=%s budget=%r matches=%s llm_score=%s",
                        job.source,
                        job.slug,
                        job.title,
                        job.country,
                        job.budget,
                        result.matched_include_keywords,
                        llm_score,
                    )
                    stats.jobs_notified += 1
                    continue

                self._storage.upsert_seen_job(
                    job,
                    notified=False,
                    filter_status="pending",
                    matched_keywords=result.matched_include_keywords,
                    reject_reason="",
                )
                self._storage.ensure_application_from_job(
                    job,
                    matched_keywords=result.matched_include_keywords,
                    status="to_apply",
                )
                message = format_job_message(
                    job,
                    matched_keywords=result.matched_include_keywords,
                    description_max_chars=config.description_max_chars,
                    llm_score=llm_score,
                    llm_summary=llm_summary,
                )

                if self._notifier.send_html(message):
                    self._storage.mark_notified(job.slug)
                    stats.jobs_notified += 1
                    logger.info(
                        "Notified source=%s job=%s bids=%s matches=%s",
                        job.source,
                        job.slug,
                        job.bids_count,
                        result.matched_include_keywords,
                    )
                else:
                    stats.jobs_notify_failed += 1
                    logger.error(
                        "Telegram notification failed for job=%s (source=%s); will retry later.",
                        job.slug,
                        job.source,
                    )

        if seeded_sources_ok:
            ordered_sources = tuple(sorted(seeded_sources_ok))
            for src in ordered_sources:
                self._storage.mark_source_initialized(src)
            logger.info(
                "Baseline seed complete for sources=%s: %d jobs indexed.",
                ordered_sources,
                stats.jobs_seeded,
            )
            if config.notify_on_startup_seed and not self._dry_run:
                seed_msg = format_seed_message(
                    indexed_count=stats.jobs_seeded,
                    searches_count=seeded_searches_ok,
                    sources=ordered_sources,
                )
                self._notifier.send_html(seed_msg)

        if any_blocked and first_block_error is not None:
            self._consecutive_blocks += 1
            backoff = compute_backoff_seconds(
                self._consecutive_blocks,
                base_seconds=config.backoff_base_seconds,
                max_seconds=config.backoff_max_seconds,
            )
            stats.recommended_backoff_seconds = backoff
            logger.warning(
                "Applying exponential backoff: %ds (consecutive_blocks=%d)",
                backoff,
                self._consecutive_blocks,
            )
            self._maybe_send_block_alert(first_block_error, backoff, config)
        elif stats.searches_ok > 0:
            if self._consecutive_blocks > 0:
                logger.info("Access restored; resetting consecutive block counter.")
            self._consecutive_blocks = 0

        if not self._dry_run and self._email_tracker is not None:
            email_stats = self._email_tracker.check_once()
            stats.emails_updated = email_stats.updated
            if email_stats.checked or email_stats.updated or email_stats.errors:
                logger.info(
                    "Email check finished: checked=%d matched=%d updated=%d errors=%d",
                    email_stats.checked,
                    email_stats.matched,
                    email_stats.updated,
                    email_stats.errors,
                )

        return stats

    def _maybe_send_block_alert(
        self,
        error: FetchBlockedError,
        backoff_seconds: int,
        config: MonitorConfig | None = None,
    ) -> None:
        cfg = config or self.get_config()
        if self._dry_run:
            logger.warning("[DRY-RUN] Block alert suppressed: %s", error)
            return

        source_key = error.source or None
        if not self._storage.can_send_block_alert(
            cfg.block_alert_cooldown_seconds,
            source=source_key,
        ):
            logger.info("Block alert skipped due to active cooldown (source=%s).", error.source)
            return

        alert = format_block_alert_message(
            url=error.url,
            status_code=error.status_code,
            reason=error.reason,
            backoff_seconds=backoff_seconds,
            source=error.source,
        )
        if self._notifier.send_html(alert):
            self._storage.record_block_alert(source=source_key)
            logger.info("Sent block notification alert to Telegram (source=%s).", error.source)
