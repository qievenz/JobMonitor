from __future__ import annotations

import argparse
import logging
import random
import signal
import sys
import threading
from datetime import datetime, timezone

from .config import MonitorConfig, apply_web_config, load_config
from .email_tracker import EmailTracker
from .fetcher import WorkanaFetcher
from .llm_filter import OllamaJobFilter
from .monitor import WorkanaMonitor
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
    jitter = random.uniform(-config.poll_jitter_seconds, config.poll_jitter_seconds)
    base_sleep = max(10.0, config.poll_interval_seconds + jitter)
    if backoff_seconds > 0:
        return max(base_sleep, float(backoff_seconds))
    return base_sleep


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
            "Starting Job Monitor (sources=%s, searches=%d, poll=%ds ±%ds, db=%s, dry_run=%s)",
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

        monitor = WorkanaMonitor(
            config=active_config,
            storage=storage,
            fetcher=fetcher,
            notifier=notifier,
            dry_run=args.dry_run,
            sleep_fn=lambda sec: stop_event.wait(timeout=sec),
            email_tracker=email_tracker,
            llm_filter=llm_filter,
        )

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
                on_config_updated=monitor.update_config,
                on_trigger_cycle=wake_event.set,
                get_status=monitor.get_status,
            )
            web_server.start()

        try:
            if args.web_only:
                while not stop_event.is_set():
                    stop_event.wait(timeout=1.0)
                return 0

            while not stop_event.is_set():
                wake_event.clear()
                stats = monitor.run_cycle()
                logger.info(
                    "Cycle finished: searches_ok=%d blocked=%d failed=%d fetched=%d "
                    "seeded=%d filtered=%d notified=%d notify_failed=%d",
                    stats.searches_ok,
                    stats.searches_blocked,
                    stats.searches_failed,
                    stats.jobs_fetched,
                    stats.jobs_seeded,
                    stats.jobs_filtered,
                    stats.jobs_notified,
                    stats.jobs_notify_failed,
                )

                if args.once:
                    return 0 if stats.searches_ok > 0 or stats.searches_blocked == 0 else 1

                current_cfg = monitor.get_config()
                sleep_seconds = _compute_sleep_seconds(
                    current_cfg, stats.recommended_backoff_seconds
                )
                logger.info("Sleeping %.1fs until next cycle...", sleep_seconds)
                wake_event.wait(timeout=sleep_seconds)
        finally:
            if web_server is not None:
                web_server.stop()
            if llm_filter is not None:
                llm_filter.close()

    logger.info("JobMonitor stopped cleanly.")
    return 0
