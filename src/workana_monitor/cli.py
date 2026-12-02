from __future__ import annotations

import argparse
import logging
import random
import signal
import sys
import threading
from datetime import datetime, timezone

from .config import MonitorConfig, load_config
from .fetcher import WorkanaFetcher
from .monitor import WorkanaMonitor
from .sources import display_source_name
from .storage import JobStorage
from .telegram import TelegramNotifier

logger = logging.getLogger(__name__)


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
        stream=sys.stdout,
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
        description="Lightweight public Workana job monitor with instant Telegram alerts.",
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
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config(args.config)
    except Exception as exc:
        _configure_logging("INFO")
        logger.error("Configuration error: %s", exc)
        return 2

    _configure_logging(config.log_level)

    if args.test_telegram:
        return _run_test_telegram(config)

    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        sig_name = signal.Signals(signum).name
        logger.info("Received %s; shutting down gracefully...", sig_name)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    active_sources = sorted({s.source for s in config.searches})
    logger.info(
        "Starting Job Monitor (sources=%s, searches=%d, poll=%ds ±%ds, db=%s, dry_run=%s)",
        ",".join(active_sources),
        len(config.searches),
        config.poll_interval_seconds,
        config.poll_jitter_seconds,
        config.db_path,
        args.dry_run,
    )

    with (
        JobStorage(config.db_path) as storage,
        WorkanaFetcher(
            user_agent=config.user_agent,
            accept_language=config.accept_language,
            timeout_seconds=config.request_timeout_seconds,
        ) as fetcher,
        TelegramNotifier(config.telegram) as notifier,
    ):
        monitor = WorkanaMonitor(
            config=config,
            storage=storage,
            fetcher=fetcher,
            notifier=notifier,
            dry_run=args.dry_run,
            sleep_fn=lambda sec: stop_event.wait(timeout=sec),
        )

        while not stop_event.is_set():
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

            sleep_seconds = _compute_sleep_seconds(config, stats.recommended_backoff_seconds)
            logger.info("Sleeping %.1fs until next cycle...", sleep_seconds)
            stop_event.wait(timeout=sleep_seconds)

    logger.info("Workana Monitor stopped cleanly.")
    return 0
