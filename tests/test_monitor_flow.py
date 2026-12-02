from __future__ import annotations

import html
import json
from pathlib import Path

import httpx

from workana_monitor.config import FilterConfig, MonitorConfig, SearchConfig, TelegramConfig
from workana_monitor.fetcher import WorkanaFetcher
from workana_monitor.monitor import WorkanaMonitor
from workana_monitor.storage import JobStorage
from workana_monitor.telegram import TelegramNotifier

FIXTURES = Path(__file__).parent / "fixtures"


def _build_html_with_jobs(items: list[dict[str, object]]) -> str:
    payload = {
        "resultDescription": {"count": len(items)},
        "results": items,
        "pagination": {"total": len(items), "page": 1, "pages": 1},
    }
    encoded = html.escape(json.dumps(payload), quote=True)
    return f"<!DOCTYPE html><html><body><search :results-initials='{encoded}'></search></body></html>"


def _make_raw_item(
    slug: str,
    title: str,
    bids: str = "Propuestas: 2",
    verified: bool = True,
    skills: list[str] | None = None,
) -> dict[str, object]:
    return {
        "slug": slug,
        "title": f'<a href="/job/{slug}"><span title="{title}">{title}</span></a>',
        "description": "Necesitamos desarrollar una API REST en Python con Docker y PostgreSQL.",
        "budget": "USD 500 - 1.000",
        "totalBids": bids,
        "hasVerifiedPaymentMethod": verified,
        "isHourly": False,
        "postedDate": "Hace 5 minutos",
        "skills": [{"anchorText": s} for s in (skills or ["Python", "API", "Docker"])],
        "country": '<span class="country-name"><a>Argentina</a></span>',
    }


def _make_config(tmp_path: Path, urls: list[tuple[str, str]]) -> MonitorConfig:
    return MonitorConfig(
        searches=tuple(SearchConfig(name=n, url=u) for n, u in urls),
        filters=FilterConfig(
            max_bids=10,
            include_keywords=("python", "api", "docker"),
            exclude_keywords=("wordpress", "1xbet"),
            require_verified_payment=False,
        ),
        telegram=TelegramConfig(bot_token="tok", chat_id="123", max_retries=2, retry_base_seconds=0.01),
        db_path=tmp_path / "monitor.db",
        inter_search_delay_seconds=0.0,
        seed_on_first_run=True,
        notify_on_startup_seed=True,
        block_alert_cooldown_seconds=3600,
        backoff_base_seconds=60,
        backoff_max_seconds=600,
    )


def test_seed_then_deduplicate_then_notify_new_job(tmp_path: Path) -> None:
    real_skills_html = (FIXTURES / "workana_skills_real.html").read_text(encoding="utf-8")
    current_html = {"s1": real_skills_html, "s2": real_skills_html}
    sent_messages: list[str] = []

    def workana_handler(request: httpx.Request) -> httpx.Response:
        key = "s1" if "search=1" in str(request.url) else "s2"
        return httpx.Response(200, text=current_html[key])

    def tg_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sent_messages.append(body["text"])
        return httpx.Response(200, json={"ok": True})

    cfg = _make_config(
        tmp_path,
        [
            ("Search 1", "https://www.workana.com/jobs?search=1"),
            ("Search 2", "https://www.workana.com/jobs?search=2"),
        ],
    )

    with (
        JobStorage(cfg.db_path) as storage,
        WorkanaFetcher(user_agent="test", transport=httpx.MockTransport(workana_handler)) as fetcher,
        TelegramNotifier(cfg.telegram, transport=httpx.MockTransport(tg_handler), sleep_fn=lambda _: None) as notifier,
    ):
        monitor = WorkanaMonitor(cfg, storage, fetcher, notifier, sleep_fn=lambda _: None)

        # Cycle 1: Seed on first run -> 8 unique jobs indexed, 1 startup message, 0 job alerts
        stats1 = monitor.run_cycle()
        assert stats1.searches_ok == 2
        assert stats1.jobs_seeded == 8
        assert stats1.jobs_notified == 0
        assert len(sent_messages) == 1
        assert "Workana Monitor iniciado" in sent_messages[0]
        assert "8" in sent_messages[0]

        # Cycle 2: Same HTML -> 0 alerts
        stats2 = monitor.run_cycle()
        assert stats2.jobs_notified == 0
        assert len(sent_messages) == 1

        # Cycle 3: Brand new matching job appears in BOTH searches + one WordPress noise job
        new_good = _make_raw_item("nuevo-backend-python", "API Backend en Python y Docker", bids="Propuestas: 2")
        new_noise = _make_raw_item("sitio-wordpress-barato", "Tienda en WordPress", bids="Propuestas: 1", skills=["WordPress"])
        updated_html = _build_html_with_jobs([new_good, new_noise])
        current_html["s1"] = updated_html
        current_html["s2"] = updated_html

        stats3 = monitor.run_cycle()
        assert stats3.jobs_notified == 1
        assert stats3.jobs_filtered == 1
        assert len(sent_messages) == 2
        assert "API Backend en Python y Docker" in sent_messages[1]
        assert "Match fuerte" in sent_messages[1]

        # Cycle 4: Repeat -> deduplicated, no second alert
        stats4 = monitor.run_cycle()
        assert stats4.jobs_notified == 0
        assert len(sent_messages) == 2


def test_block_detection_triggers_single_alert_with_cooldown_and_exponential_backoff(
    tmp_path: Path,
) -> None:
    response_mode = {"status": 429, "body": "Too Many Requests"}
    sent_messages: list[str] = []

    def workana_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(response_mode["status"], text=response_mode["body"])

    def tg_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sent_messages.append(body["text"])
        return httpx.Response(200, json={"ok": True})

    cfg = _make_config(tmp_path, [("Search 1", "https://www.workana.com/jobs?search=1")])

    with (
        JobStorage(cfg.db_path) as storage,
        WorkanaFetcher(user_agent="test", transport=httpx.MockTransport(workana_handler)) as fetcher,
        TelegramNotifier(cfg.telegram, transport=httpx.MockTransport(tg_handler), sleep_fn=lambda _: None) as notifier,
    ):
        monitor = WorkanaMonitor(cfg, storage, fetcher, notifier, sleep_fn=lambda _: None)

        # First 429 -> sends 1 alert, backoff = 60s
        s1 = monitor.run_cycle()
        assert s1.searches_blocked == 1
        assert s1.recommended_backoff_seconds == 60
        assert len(sent_messages) == 1
        assert "acceso bloqueado" in sent_messages[0]

        # Second block (403) within cooldown -> NO duplicate alert, backoff doubles to 120s
        response_mode["status"] = 403
        response_mode["body"] = "Forbidden"
        s2 = monitor.run_cycle()
        assert s2.searches_blocked == 1
        assert s2.recommended_backoff_seconds == 120
        assert len(sent_messages) == 1

        # Third block (Turnstile 200) -> NO duplicate alert, backoff doubles to 240s
        response_mode["status"] = 200
        response_mode["body"] = "<html><head><title>Just a moment...</title></head><body><div class='cf-turnstile'></div></body></html>"
        s3 = monitor.run_cycle()
        assert s3.searches_blocked == 1
        assert s3.recommended_backoff_seconds == 240
        assert len(sent_messages) == 1

        # Access recovers -> consecutive_blocks resets to 0
        response_mode["status"] = 200
        response_mode["body"] = (FIXTURES / "workana_empty_real.html").read_text(encoding="utf-8")
        s4 = monitor.run_cycle()
        assert s4.searches_ok == 1
        assert s4.searches_blocked == 0
        assert s4.recommended_backoff_seconds == 0
        assert monitor.consecutive_blocks == 0
