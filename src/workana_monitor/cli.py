from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from datetime import datetime, timezone

from .config import MonitorConfig, apply_web_config, load_config
from .email_tracker import EmailTracker
from .fetcher import WorkanaFetcher
from .llm_filter import OllamaJobFilter
from .monitor import RunOptions, WorkanaMonitor
from .scheduler import compute_next_run
from .sources import display_source_name
from .storage import JobStorage
from .telegram import TelegramNotifier
from .web import ConfigWebServer

logger = logging.getLogger(__name__)


class _LoggerNameFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name.startswith("workana_monitor"):
            record.name = "job_monitor" + record.name[len("workana_monitor"):]
        return True


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(_LoggerNameFilter())
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S%z",
        )
    )
    logging.basicConfig(
        level=level,
        handlers=[handler],
        force=True,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def _compute_sleep_seconds(config: MonitorConfig, backoff_seconds: int) -> float:
    next_dt = compute_next_run(
        config.schedule,
        poll_interval_seconds=config.poll_interval_seconds,
        poll_jitter_seconds=config.poll_jitter_seconds,
        backoff_seconds=backoff_seconds,
    )
    if next_dt is None:
        return 0.0
    now_utc = datetime.now(timezone.utc)
    return max(1.0, (next_dt.astimezone(timezone.utc) - now_utc).total_seconds())


def _run_test_telegram(config: MonitorConfig) -> int:
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    active_sources = sorted({display_source_name(s.source) for s in config.searches})
    message = (
        "✅ <b>Job Monitor: prueba de Telegram exitosa</b>\n"
        f"Conexión verificada el <code>{now_str}</code>.\n"
        f"Fuentes activas: <b>{', '.join(active_sources)}</b>\n"
        f"Búsquedas activas configuradas: <b>{len(config.searches)}</b>."
    )
    with TelegramNotifier(config.telegram) as notifier:
        ok = notifier.send_html(message)
    if ok:
        logger.info("Test Telegram message sent successfully.")
        return 0
    logger.error("Failed to send test Telegram message.")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="workana-monitor",
        description="Lightweight public multi-source job monitor (JobMonitor) with Telegram alerts and Web UI.",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to config.yaml (defaults to CONFIG_PATH env var or ./config.yaml).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Execute a single polling cycle and exit.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch, parse, and filter jobs without sending Telegram messages.",
    )
    parser.add_argument(
        "--test-telegram",
        action="store_true",
        help="Send a single verification message to Telegram and exit.",
    )
    parser.add_argument(
        "--no-web",
        action="store_true",
        help="Disable the built-in configuration Web UI server.",
    )
    parser.add_argument(
        "--web-only",
        action="store_true",
        help="Run only the configuration Web UI without polling jobs.",
    )
    parser.add_argument(
        "--web-host",
        default=None,
        help="Host interface for the Web UI (overrides config/WEB_HOST).",
    )
    parser.add_argument(
        "--web-port",
        type=int,
        default=None,
        help="Port for the Web UI (overrides config/WEB_PORT).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        base_config = load_config(args.config)
    except Exception as exc:
        _configure_logging("INFO")
        logger.error("Configuration error: %s", exc)
        return 2

    _configure_logging(base_config.log_level)

    if args.test_telegram:
        return _run_test_telegram(base_config)

    stop_event = threading.Event()
    wake_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        sig_name = signal.Signals(signum).name
        logger.info("Received %s; shutting down gracefully...", sig_name)
        stop_event.set()
        wake_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    with (
        JobStorage(base_config.db_path) as storage,
        WorkanaFetcher(
            user_agent=base_config.user_agent,
            accept_language=base_config.accept_language,
            timeout_seconds=base_config.request_timeout_seconds,
        ) as fetcher,
        TelegramNotifier(base_config.telegram) as notifier,
    ):
        active_config = base_config
        saved_web_cfg = storage.get_web_config()
        if saved_web_cfg is not None:
            try:
                active_config = apply_web_config(base_config, saved_web_cfg)
                logger.info("Loaded runtime configuration overrides from SQLite.")
            except Exception as exc:
                logger.warning(
                    "Ignoring invalid web_config_override in SQLite (%s); using config.yaml.",
                    exc,
                )

        active_sources = sorted({s.source for s in active_config.searches})
        logger.info(
            "Starting Job Monitor (mode=%s, sources=%s, searches=%d, poll=%ds ±%ds, db=%s, dry_run=%s)",
            active_config.schedule.mode,
            ",".join(active_sources),
            len(active_config.searches),
            active_config.poll_interval_seconds,
            active_config.poll_jitter_seconds,
            active_config.db_path,
            args.dry_run,
        )

        email_tracker = (
            EmailTracker(
                config=active_config.email,
                storage=storage,
                notifier=notifier,
            )
            if active_config.email.enabled
            else None
        )
        if email_tracker is not None:
            logger.info(
                "Gmail IMAP tracking enabled (host=%s, mailbox=%s, lookback=%dd, telegram=%s)",
                active_config.email.host,
                active_config.email.mailbox,
                active_config.email.lookback_days,
                active_config.email.notify_telegram,
            )

        llm_filter = (
            OllamaJobFilter(active_config.ollama)
            if active_config.ollama.enabled
            else None
        )
        if llm_filter is not None:
            logger.info(
                "Ollama Layer 3 filter enabled (url=%s, model=%s, min_score=%d, timeout=%.0fs, fail_open=%s)",
                active_config.ollama.url,
                active_config.ollama.model,
                active_config.ollama.min_score,
                active_config.ollama.timeout_seconds,
                active_config.ollama.fail_open,
            )

        cancel_sleep_monitor: list[WorkanaMonitor] = []

        def _interruptible_sleep(sec: float) -> None:
            remaining = max(0.0, float(sec))
            mon = cancel_sleep_monitor[0] if cancel_sleep_monitor else None
            while remaining > 0 and not stop_event.is_set():
                if mon is not None and mon.is_cancelled():
                    return
                step = min(remaining, 0.25)
                stop_event.wait(timeout=step)
                remaining -= step

        monitor = WorkanaMonitor(
            config=active_config,
            storage=storage,
            fetcher=fetcher,
            notifier=notifier,
            dry_run=args.dry_run,
            sleep_fn=_interruptible_sleep,
            email_tracker=email_tracker,
            llm_filter=llm_filter,
        )
        cancel_sleep_monitor.append(monitor)

        sched_lock = threading.Lock()
        wake_state: dict[str, object] = {
            "reason": "",
            "options": None,
            "next_run_at": "",
            "next_run_local": "",
        }

        def _trigger_cycle(options: RunOptions | None = None) -> None:
            with sched_lock:
                wake_state["reason"] = "run"
                wake_state["options"] = options
            wake_event.set()

        def _on_config_updated(new_cfg: MonitorConfig) -> None:
            monitor.update_config(new_cfg)
            with sched_lock:
                if wake_state["reason"] != "run":
                    wake_state["reason"] = "reschedule"
            wake_event.set()

        def _get_status_with_schedule() -> dict[str, object]:
            st = monitor.get_status()
            cfg = monitor.get_config()
            with sched_lock:
                next_run_at = str(wake_state["next_run_at"] or "")
                next_run_local = str(wake_state["next_run_local"] or "")
            st["next_run_at"] = next_run_at
            st["next_run_local"] = next_run_local
            st["schedule_mode"] = cfg.schedule.mode
            st["schedule_timezone"] = cfg.schedule.timezone
            return st

        web_server: ConfigWebServer | None = None
        should_start_web = (
            (active_config.web_enabled or args.web_only)
            and not args.no_web
            and not args.once
        )
        if should_start_web:
            web_host = args.web_host or active_config.web_host
            web_port = args.web_port if args.web_port is not None else active_config.web_port
            web_server = ConfigWebServer(
                host=web_host,
                port=web_port,
                base_config=base_config,
                storage=storage,
                get_current_config=monitor.get_config,
                on_config_updated=_on_config_updated,
                on_trigger_cycle=lambda: _trigger_cycle(None),
                on_trigger_cycle_with_options=_trigger_cycle,
                on_cancel_cycle=monitor.request_cancel,
                get_status=_get_status_with_schedule,
            )
            web_server.start()

        try:
            if args.web_only:
                while not stop_event.is_set():
                    stop_event.wait(timeout=1.0)
                return 0

            run_immediately = args.once or (
                active_config.schedule.mode != "manual"
                and active_config.schedule.run_on_startup
            )
            last_backoff = 0
            pending_options: RunOptions | None = None
            scheduled_next_dt = None

            while not stop_event.is_set():
                if run_immediately:
                    run_immediately = False
                    with sched_lock:
                        wake_state["next_run_at"] = ""
                        wake_state["next_run_local"] = ""
                    stats = monitor.run_cycle(options=pending_options)
                    pending_options = None
                    last_backoff = stats.recommended_backoff_seconds
                    logger.info(
                        "Cycle finished: searches_ok=%d blocked=%d failed=%d fetched=%d "
                        "seeded=%d filtered=%d notified=%d notify_failed=%d cancelled=%s",
                        stats.searches_ok,
                        stats.searches_blocked,
                        stats.searches_failed,
                        stats.jobs_fetched,
                        stats.jobs_seeded,
                        stats.jobs_filtered,
                        stats.jobs_notified,
                        stats.jobs_notify_failed,
                        stats.cancelled,
                    )
                    if args.once:
                        return 0 if stats.searches_ok > 0 or stats.searches_blocked == 0 else 1
                    scheduled_next_dt = None

                current_cfg = monitor.get_config()
                if scheduled_next_dt is None:
                    scheduled_next_dt = compute_next_run(
                        current_cfg.schedule,
                        poll_interval_seconds=current_cfg.poll_interval_seconds,
                        poll_jitter_seconds=current_cfg.poll_jitter_seconds,
                        backoff_seconds=last_backoff,
                    )
                    with sched_lock:
                        if scheduled_next_dt is not None:
                            wake_state["next_run_at"] = scheduled_next_dt.astimezone(timezone.utc).isoformat()
                            wake_state["next_run_local"] = scheduled_next_dt.isoformat()
                        else:
                            wake_state["next_run_at"] = ""
                            wake_state["next_run_local"] = ""
                    if scheduled_next_dt is not None:
                        wait_preview = max(
                            0.0,
                            (scheduled_next_dt.astimezone(timezone.utc) - datetime.now(timezone.utc)).total_seconds(),
                        )
                        logger.info(
                            "Next cycle scheduled for %s (mode=%s, in %.1fs).",
                            scheduled_next_dt.isoformat(),
                            current_cfg.schedule.mode,
                            wait_preview,
                        )
                    else:
                        logger.info("Automatic scheduling paused (mode=%s); waiting for manual run.", current_cfg.schedule.mode)

                wake_event.clear()
                with sched_lock:
                    pre_reason = str(wake_state["reason"] or "")
                if pre_reason:
                    with sched_lock:
                        wake_state["reason"] = ""
                        opts = wake_state["options"]
                        wake_state["options"] = None
                    if pre_reason == "run":
                        pending_options = opts if isinstance(opts, RunOptions) else None
                        run_immediately = True
                    elif pre_reason == "reschedule":
                        scheduled_next_dt = None
                    continue

                if scheduled_next_dt is None:
                    wake_event.wait(timeout=60.0)
                else:
                    remaining = (
                        scheduled_next_dt.astimezone(timezone.utc) - datetime.now(timezone.utc)
                    ).total_seconds()
                    if remaining <= 0:
                        run_immediately = True
                        pending_options = None
                        continue
                    wake_event.wait(timeout=min(remaining, 60.0))

                if stop_event.is_set():
                    break

                with sched_lock:
                    reason = str(wake_state["reason"] or "")
                    opts = wake_state["options"]
                    wake_state["reason"] = ""
                    wake_state["options"] = None

                if reason == "run":
                    pending_options = opts if isinstance(opts, RunOptions) else None
                    run_immediately = True
                elif reason == "reschedule":
                    scheduled_next_dt = None
                    logger.info("Schedule/config updated; recalculated next run.")
                elif scheduled_next_dt is not None:
                    remaining = (
                        scheduled_next_dt.astimezone(timezone.utc) - datetime.now(timezone.utc)
                    ).total_seconds()
                    if remaining <= 0.5:
                        run_immediately = True
                        pending_options = None
        finally:
            if web_server is not None:
                web_server.stop()
            if llm_filter is not None:
                llm_filter.close()

    logger.info("JobMonitor stopped cleanly.")
    return 0
