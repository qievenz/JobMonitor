from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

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


@dataclass(frozen=True, slots=True)
class RunOptions:
    sources: tuple[str, ...] | None = None
    dry_run: bool = False
    skip_llm: bool = False
    skip_email: bool = False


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
    cancelled: bool = False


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
        self._cycle_lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._status_lock = threading.RLock()
        self._started_monotonic: float | None = None
        self._status: dict[str, Any] = {
            "running": False,
            "cancelling": False,
            "phase": "idle",
            "current_search": "",
            "current_source": "",
            "current_job": "",
            "searches_done": 0,
            "searches_total": 0,
            "jobs_fetched": 0,
            "jobs_processed": 0,
            "jobs_total_in_search": 0,
            "jobs_filtered": 0,
            "jobs_notified": 0,
            "jobs_seeded": 0,
            "started_at": "",
            "finished_at": "",
            "last_summary": "",
            "elapsed_seconds": 0,
            "dry_run": False,
            "active_options": {},
        }

    def request_cancel(self) -> bool:
        with self._status_lock:
            if not self._status["running"]:
                return False
            self._status["cancelling"] = True
        self._cancel_event.set()
        logger.info("Cancellation requested for current monitor cycle.")
        return True

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def is_running(self) -> bool:
        with self._status_lock:
            return bool(self._status["running"])

    def get_status(self) -> dict[str, Any]:
        with self._status_lock:
            snapshot = dict(self._status)
            if snapshot["running"] and self._started_monotonic is not None:
                snapshot["elapsed_seconds"] = max(
                    0, int(time.monotonic() - self._started_monotonic)
                )
            return snapshot

    def _update_status(self, **fields: Any) -> None:
        with self._status_lock:
            self._status.update(fields)

    def get_config(self) -> MonitorConfig:
        with self._config_lock:
            return self._config

    def update_config(self, config: MonitorConfig) -> None:
        with self._config_lock:
            old_ollama = self._config.ollama
            old_timeout = self._config.request_timeout_seconds
            self._config = config
            if config.request_timeout_seconds != old_timeout and hasattr(self._fetcher, "set_timeout"):
                self._fetcher.set_timeout(config.request_timeout_seconds)
            if self._llm_filter is not None and config.ollama != old_ollama:
                self._llm_filter = (
                    OllamaJobFilter(config.ollama) if config.ollama.enabled else None
                )
            elif self._llm_filter is None and config.ollama.enabled:
                self._llm_filter = OllamaJobFilter(config.ollama)

    @property
    def consecutive_blocks(self) -> int:
        return self._consecutive_blocks

    def run_cycle(self, options: RunOptions | None = None) -> CycleStats:
        if not self._cycle_lock.acquire(blocking=False):
            logger.info("Skipping overlapping run_cycle call because another cycle is already running.")
            return CycleStats()

        opts = options or RunOptions()
        config = self.get_config()
        effective_dry_run = self._dry_run or opts.dry_run
        selected_sources = set(opts.sources) if opts.sources else None
        selected_searches = tuple(
            s for s in config.searches if selected_sources is None or s.source in selected_sources
        )
        stats = CycleStats()
        self._cancel_event.clear()
        self._started_monotonic = time.monotonic()
        self._update_status(
            running=True,
            cancelling=False,
            phase="starting",
            current_search="",
            current_source="",
            current_job="",
            searches_done=0,
            searches_total=len(selected_searches),
            jobs_fetched=0,
            jobs_processed=0,
            jobs_total_in_search=0,
            jobs_filtered=0,
            jobs_notified=0,
            jobs_seeded=0,
            started_at=datetime.now(timezone.utc).isoformat(),
            elapsed_seconds=0,
            dry_run=effective_dry_run,
            active_options={
                "sources": list(opts.sources) if opts.sources else [],
                "dry_run": opts.dry_run,
                "skip_llm": opts.skip_llm,
                "skip_email": opts.skip_email,
            },
        )
        try:
            return self._run_cycle_locked(
                config,
                stats,
                searches=selected_searches,
                dry_run=effective_dry_run,
                skip_llm=opts.skip_llm,
                skip_email=opts.skip_email,
            )
        finally:
            elapsed = (
                max(0, int(time.monotonic() - self._started_monotonic))
                if self._started_monotonic is not None
                else 0
            )
            self._started_monotonic = None
            prefix = "Cancelado · " if stats.cancelled else ""
            if effective_dry_run and not self._dry_run:
                prefix += "[Prueba] "
            summary = (
                f"{prefix}{stats.searches_ok}/{len(selected_searches)} búsquedas · "
                f"{stats.jobs_fetched} vistas · {stats.jobs_filtered} filtradas · "
                f"{stats.jobs_notified} notificadas"
                + (f" · {stats.jobs_seeded} seed" if stats.jobs_seeded else "")
                + f" ({elapsed}s)"
            )
            self._update_status(
                running=False,
                cancelling=False,
                phase="idle",
                current_search="",
                current_source="",
                current_job="",
                searches_done=len(selected_searches)
                if not stats.cancelled and stats.searches_ok + stats.searches_blocked + stats.searches_failed >= len(selected_searches)
                else self._status.get("searches_done", 0),
                jobs_fetched=stats.jobs_fetched,
                jobs_filtered=stats.jobs_filtered,
                jobs_notified=stats.jobs_notified,
                jobs_seeded=stats.jobs_seeded,
                finished_at=datetime.now(timezone.utc).isoformat(),
                elapsed_seconds=elapsed,
                last_summary=summary,
                dry_run=False,
                active_options={},
            )
            self._cycle_lock.release()

    def _run_cycle_locked(
        self,
        config: MonitorConfig,
        stats: CycleStats,
        *,
        searches: tuple[Any, ...] | None = None,
        dry_run: bool | None = None,
        skip_llm: bool = False,
        skip_email: bool = False,
    ) -> CycleStats:
        active_searches = config.searches if searches is None else searches
        is_dry_run = self._dry_run if dry_run is None else dry_run

        seed_sources: set[str] = set()
        if not is_dry_run and config.seed_on_first_run:
            for search in active_searches:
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

        for idx, search in enumerate(active_searches):
            if self._cancel_event.is_set():
                stats.cancelled = True
                logger.info("Cycle cancelled before search %r.", search.name)
                break
            if idx > 0 and config.inter_search_delay_seconds > 0:
                self._sleep(config.inter_search_delay_seconds)
                if self._cancel_event.is_set():
                    stats.cancelled = True
                    logger.info("Cycle cancelled during inter-search delay.")
                    break

            self._update_status(
                phase="fetching",
                current_search=search.name,
                current_source=search.source,
                current_job="",
                searches_done=idx,
                jobs_processed=0,
                jobs_total_in_search=0,
            )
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
            self._update_status(
                phase="filtering",
                jobs_fetched=stats.jobs_fetched,
                jobs_total_in_search=len(jobs),
            )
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
            for job_idx, job in enumerate(jobs, start=1):
                if self._cancel_event.is_set():
                    stats.cancelled = True
                    logger.info("Cycle cancelled while processing jobs in %r.", search.name)
                    break
                self._update_status(
                    jobs_processed=job_idx,
                    current_job=job.title,
                    jobs_filtered=stats.jobs_filtered,
                    jobs_notified=stats.jobs_notified,
                    jobs_seeded=stats.jobs_seeded,
                )
                if job.slug in cycle_seen_slugs:
                    continue
                cycle_seen_slugs.add(job.slug)

                existing = self._storage.get_job(job.slug)
                if existing is not None:
                    if not is_dry_run:
                        self._storage.upsert_seen_job(job)
                    if existing["filter_status"] != "pending" or existing["notified"] == 1:
                        continue

                if is_seed_search:
                    self._storage.upsert_seen_job(job, notified=False, filter_status="seeded")
                    stats.jobs_seeded += 1
                    continue

                result = evaluate_job(job, effective_filters)
                if not result.accepted:
                    if not is_dry_run:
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
                        self._update_status(phase="linkedin_detail", current_job=job.title)
                        detail_url = build_linkedin_job_detail_url(job_id)
                        if config.inter_search_delay_seconds > 0:
                            self._sleep(min(config.inter_search_delay_seconds, 1.5))
                        if self._cancel_event.is_set():
                            stats.cancelled = True
                            break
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
                                    if not is_dry_run:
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
                with self._config_lock:
                    active_llm = self._llm_filter
                if not skip_llm and active_llm is not None and active_llm.is_enabled:
                    self._update_status(phase="llm", current_job=job.title)
                    verdict = active_llm.evaluate(job)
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
                        if not is_dry_run:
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

                if is_dry_run:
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
                    self._update_status(jobs_notified=stats.jobs_notified)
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

            if stats.cancelled:
                break
            self._update_status(searches_done=idx + 1, phase="filtering")

        if seeded_sources_ok and not stats.cancelled:
            ordered_sources = tuple(sorted(seeded_sources_ok))
            for src in ordered_sources:
                self._storage.mark_source_initialized(src)
            logger.info(
                "Baseline seed complete for sources=%s: %d jobs indexed.",
                ordered_sources,
                stats.jobs_seeded,
            )
            if config.notify_on_startup_seed and not is_dry_run:
                seed_msg = format_seed_message(
                    indexed_count=stats.jobs_seeded,
                    searches_count=seeded_searches_ok,
                    sources=ordered_sources,
                )
                self._notifier.send_html(seed_msg)

        if any_blocked and first_block_error is not None and not is_dry_run:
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
        elif stats.searches_ok > 0 and not is_dry_run:
            if self._consecutive_blocks > 0:
                logger.info("Access restored; resetting consecutive block counter.")
            self._consecutive_blocks = 0

        if not is_dry_run and not skip_email and not stats.cancelled and self._email_tracker is not None:
            self._update_status(phase="email", current_search="", current_job="")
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
