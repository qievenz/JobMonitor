from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest

from workana_monitor.config import (
    FilterConfig,
    MonitorConfig,
    ScheduleConfig,
    SearchConfig,
    TelegramConfig,
    apply_web_config,
    export_web_config,
    load_config,
)
from workana_monitor.fetcher import WorkanaFetcher
from workana_monitor.monitor import RunOptions, WorkanaMonitor
from workana_monitor.scheduler import (
    compute_next_run,
    normalize_days,
    normalize_times,
    parse_hhmm,
    resolve_timezone,
)
from workana_monitor.sources.linkedin import build_linkedin_search_url
from workana_monitor.storage import JobStorage
from workana_monitor.web import ConfigWebServer


def test_scheduler_parsing_helpers() -> None:
    assert parse_hhmm("9:05") == (9, 5)
    assert parse_hhmm("23:59") == (23, 59)
    with pytest.raises(ValueError):
        parse_hhmm("24:00")
    with pytest.raises(ValueError):
        parse_hhmm("12:60")
    with pytest.raises(ValueError):
        parse_hhmm("invalid")

    assert normalize_times(["18:00", "9:00", "09:00", "13:30"]) == ("09:00", "13:30", "18:00")
    assert normalize_times("14:00, 08:00; 20:00") == ("08:00", "14:00", "20:00")
    assert normalize_days([4, 0, 2, 0]) == (0, 2, 4)
    with pytest.raises(ValueError):
        normalize_days([7])


def test_compute_next_run_manual_returns_none() -> None:
    sc = ScheduleConfig(mode="manual")
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    assert compute_next_run(sc, now=now) is None


def test_compute_next_run_daily_same_day_and_next_allowed_day() -> None:
    tz = resolve_timezone("America/Argentina/Buenos_Aires")
    sc = ScheduleConfig(
        mode="daily",
        times=("09:00", "13:00", "18:00"),
        days=(0, 1, 2, 3, 4),  # Mon-Fri
        timezone="America/Argentina/Buenos_Aires",
    )

    # Friday 2026-12-25 10:00 ART -> 13:00 ART same day
    now_fri = datetime(2026, 12, 25, 10, 0, tzinfo=tz)
    nxt = compute_next_run(sc, now=now_fri)
    assert nxt is not None
    assert nxt.astimezone(tz) == datetime(2026, 12, 25, 13, 0, tzinfo=tz)

    # Friday 2026-12-25 19:00 ART -> skips Sat/Sun -> Monday 2026-12-28 09:00 ART
    now_fri_late = datetime(2026, 12, 25, 19, 0, tzinfo=tz)
    nxt2 = compute_next_run(sc, now=now_fri_late)
    assert nxt2 is not None
    assert nxt2.astimezone(tz) == datetime(2026, 12, 28, 9, 0, tzinfo=tz)

    # Backoff pushes daily run forward when later than scheduled slot
    now_just_before = datetime(2026, 12, 25, 12, 59, 0, tzinfo=tz)
    nxt_backoff = compute_next_run(sc, now=now_just_before, backoff_seconds=300)
    assert nxt_backoff is not None
    assert nxt_backoff.astimezone(tz) == datetime(2026, 12, 25, 13, 4, 0, tzinfo=tz)


def test_compute_next_run_interval_window_and_days() -> None:
    sc = ScheduleConfig(
        mode="interval",
        days=(0, 1, 2, 3, 4),  # Mon-Fri
        timezone="UTC",
        active_window_enabled=True,
        active_window_start="08:00",
        active_window_end="22:00",
    )

    # Inside window: Wednesday 10:00 + 300s + 0 jitter
    now_ok = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
    nxt = compute_next_run(
        sc,
        now=now_ok,
        poll_interval_seconds=300,
        poll_jitter_seconds=30,
        rng=lambda _a, _b: 0.0,
    )
    assert nxt == datetime(2026, 12, 23, 10, 5, tzinfo=timezone.utc)

    # After 22:00 on Friday -> jumps to Monday 08:00
    now_fri_night = datetime(2026, 12, 25, 22, 10, tzinfo=timezone.utc)
    nxt2 = compute_next_run(
        sc,
        now=now_fri_night,
        poll_interval_seconds=300,
        poll_jitter_seconds=0,
    )
    assert nxt2 == datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)

    # Overnight window 22:00 -> 06:00
    sc_night = ScheduleConfig(
        mode="interval",
        days=(0, 1, 2, 3, 4, 5, 6),
        timezone="UTC",
        active_window_enabled=True,
        active_window_start="22:00",
        active_window_end="06:00",
    )
    now_midday = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    assert compute_next_run(
        sc_night,
        now=now_midday,
        poll_interval_seconds=300,
        poll_jitter_seconds=0,
    ) == datetime(2026, 12, 23, 22, 0, tzinfo=timezone.utc)

    now_late = datetime(2026, 12, 23, 23, 30, tzinfo=timezone.utc)
    assert compute_next_run(
        sc_night,
        now=now_late,
        poll_interval_seconds=600,
        poll_jitter_seconds=0,
    ) == datetime(2026, 12, 23, 23, 40, tzinfo=timezone.utc)


def test_config_schedule_and_execution_roundtrip_and_yaml(tmp_path: Path) -> None:
    yaml_file = tmp_path / "cfg.yaml"
    yaml_file.write_text(
        """
monitor:
  poll_interval_seconds: 600
  poll_jitter_seconds: 15
  inter_search_delay_seconds: 1.5
  request_timeout_seconds: 12
  seed_on_first_run: false
  notify_on_startup_seed: false
  backoff_base_seconds: 45
  backoff_max_seconds: 1800
  block_alert_cooldown_seconds: 900
  description_max_chars: 400
schedule:
  mode: daily
  times: ["09:00", "18:30"]
  days: [0, 1, 2, 3, 4]
  timezone: "America/Argentina/Buenos_Aires"
  run_on_startup: false
  active_window_enabled: true
  active_window_start: "08:00"
  active_window_end: "21:00"
searches:
  - name: "GoB"
    source: getonboard
    url: "https://www.getonbrd.com/api/v0/search/jobs?query=.net"
    enabled: true
""",
        encoding="utf-8",
    )
    cfg = load_config(yaml_file)
    assert cfg.schedule.mode == "daily"
    assert cfg.schedule.times == ("09:00", "18:30")
    assert cfg.schedule.days == (0, 1, 2, 3, 4)
    assert cfg.schedule.run_on_startup is False
    assert cfg.schedule.active_window_enabled is True
    assert cfg.poll_interval_seconds == 600
    assert cfg.inter_search_delay_seconds == 1.5
    assert cfg.request_timeout_seconds == 12.0

    exported = export_web_config(cfg)
    assert exported["schedule"]["mode"] == "daily"
    assert exported["execution"]["backoff_max_seconds"] == 1800

    exported["schedule"]["mode"] = "interval"
    exported["schedule"]["active_window_start"] = "07:30"
    exported["execution"]["poll_interval_seconds"] = 900
    exported["execution"]["request_timeout_seconds"] = 30
    exported["execution"]["description_max_chars"] = 500
    updated = apply_web_config(cfg, exported)
    assert updated.schedule.mode == "interval"
    assert updated.schedule.active_window_start == "07:30"
    assert updated.poll_interval_seconds == 900
    assert updated.request_timeout_seconds == 30.0
    assert updated.description_max_chars == 500

    # Validation checks
    bad_mode = export_web_config(cfg)
    bad_mode["schedule"]["mode"] = "cron"
    with pytest.raises(ValueError):
        apply_web_config(cfg, bad_mode)

    bad_daily = export_web_config(cfg)
    bad_daily["schedule"]["mode"] = "daily"
    bad_daily["schedule"]["times"] = []
    with pytest.raises(ValueError):
        apply_web_config(cfg, bad_daily)

    bad_timeout = export_web_config(cfg)
    bad_timeout["execution"]["request_timeout_seconds"] = 0
    with pytest.raises(ValueError):
        apply_web_config(cfg, bad_timeout)


def test_monitor_run_options_and_cancellation_and_timeout_update() -> None:
    gob_payload = json.dumps(
        {
            "data": [
                {
                    "id": "dot-1",
                    "type": "job",
                    "links": {"public_url": "https://www.getonbrd.com/jobs/dot-1"},
                    "attributes": {
                        "title": "Senior .NET Engineer",
                        "description": "<p>C# .NET remote</p>",
                        "remote": True,
                        "remote_modality": "fully_remote",
                        "remote_zone": "LATAM",
                    },
                }
            ]
        }
    )

    cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="LI",
                url=build_linkedin_search_url(keywords=".net", location="Argentina", modality="remote"),
                source="linkedin",
                enabled=True,
            ),
            SearchConfig(
                name="GoB",
                url="https://www.getonbrd.com/api/v0/search/jobs?query=.net",
                source="getonboard",
                enabled=True,
            ),
        ),
        filters=FilterConfig(include_keywords=(".net",), require_include_match=True),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=Path(":memory:"),
        seed_on_first_run=False,
        inter_search_delay_seconds=0.0,
    )

    fetcher = MagicMock()
    fetcher.fetch.return_value = gob_payload
    notifier = MagicMock()
    notifier.send_html.return_value = True
    email_tracker = MagicMock()
    llm_filter = MagicMock()
    llm_filter.is_enabled = True

    with JobStorage(Path(":memory:")) as storage:
        monitor = WorkanaMonitor(
            cfg,
            storage,
            fetcher,
            notifier,
            sleep_fn=lambda _: None,
            email_tracker=email_tracker,
            llm_filter=llm_filter,
        )

        # Only run getonboard, dry_run, skip_llm, skip_email
        stats = monitor.run_cycle(
            RunOptions(
                sources=("getonboard",),
                dry_run=True,
                skip_llm=True,
                skip_email=True,
            )
        )
        assert stats.searches_ok == 1
        assert stats.jobs_notified == 1
        assert fetcher.fetch.call_count == 1
        assert "getonbrd" in fetcher.fetch.call_args.args[0]
        notifier.send_html.assert_not_called()
        llm_filter.evaluate.assert_not_called()
        email_tracker.check_once.assert_not_called()
        assert storage.get_application_counts()["total"] == 0

        # update_config propagates request_timeout_seconds to fetcher.set_timeout
        new_cfg = apply_web_config(cfg, {"execution": {"request_timeout_seconds": 42}})
        monitor.update_config(new_cfg)
        fetcher.set_timeout.assert_called_once_with(42.0)

        # Real fetcher set_timeout works cleanly
        with WorkanaFetcher(user_agent="test", timeout_seconds=10.0) as real_fetcher:
            real_fetcher.set_timeout(25.0)
            assert real_fetcher._client.timeout.read == 25.0

        # Cancellation stops cycle mid-flight
        entered = threading.Event()
        release = threading.Event()

        def slow_fetch(url: str, **_: object) -> str:
            entered.set()
            release.wait(timeout=3.0)
            return ""

        fetcher.fetch.side_effect = slow_fetch
        fetcher.fetch.reset_mock()
        results: list[object] = []
        t = threading.Thread(target=lambda: results.append(monitor.run_cycle()))
        t.start()
        assert entered.wait(timeout=2.0)
        assert monitor.request_cancel() is True
        release.set()
        t.join(timeout=3.0)
        assert len(results) == 1
        assert results[0].cancelled is True
        assert fetcher.fetch.call_count == 1
        assert "Cancelado" in monitor.get_status()["last_summary"]
        assert monitor.request_cancel() is False


def test_web_api_schedule_and_run_options() -> None:
    base_cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="GoB",
                url="https://www.getonbrd.com/api/v0/search/jobs?query=.net",
                source="getonboard",
                enabled=True,
            ),
            SearchConfig(
                name="LI",
                url=build_linkedin_search_url(keywords=".net", location="Argentina", modality="remote"),
                source="linkedin",
                enabled=True,
            ),
        ),
        filters=FilterConfig(),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=Path(":memory:"),
    )

    holder = {"cfg": base_cfg}
    captured_opts: list[RunOptions] = []
    running_state = {"running": False}
    cancel_calls = {"count": 0}

    def on_cancel() -> bool:
        if not running_state["running"]:
            return False
        cancel_calls["count"] += 1
        return True

    with JobStorage(Path(":memory:")) as storage:
        server = ConfigWebServer(
            host="127.0.0.1",
            port=0,
            base_config=base_cfg,
            storage=storage,
            get_current_config=lambda: holder["cfg"],
            on_config_updated=lambda c: holder.__setitem__("cfg", c),
            on_trigger_cycle_with_options=lambda opts: captured_opts.append(opts),
            on_cancel_cycle=on_cancel,
            get_status=lambda: {"running": running_state["running"], "phase": "idle"},
        )
        server.start()
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            with httpx.Client(base_url=base_url, timeout=5.0) as client:
                r_html = client.get("/")
                assert r_html.status_code == 200
                for marker in ("navSchedule", "btnCancelRun", "btnRunCustom", "navApps", "navActivity"):
                    assert marker in r_html.text

                r_cfg = client.get("/api/config")
                assert r_cfg.status_code == 200
                data = r_cfg.json()
                assert len(data["timezones"]) >= 5
                assert data["config"]["schedule"]["mode"] == "interval"
                assert data["config"]["execution"]["poll_interval_seconds"] == 300

                updated = data["config"]
                updated["schedule"]["mode"] = "daily"
                updated["schedule"]["times"] = ["08:30", "17:45"]
                updated["schedule"]["days"] = [0, 1, 2, 3, 4]
                updated["execution"]["inter_search_delay_seconds"] = 4.0
                r_put = client.put("/api/config", json=updated)
                assert r_put.status_code == 200
                assert holder["cfg"].schedule.mode == "daily"
                assert holder["cfg"].schedule.times == ("08:30", "17:45")
                assert holder["cfg"].inter_search_delay_seconds == 4.0

                # Invalid schedule returns 400
                bad = dict(updated)
                bad["schedule"] = dict(updated["schedule"], times=["99:00"])
                assert client.put("/api/config", json=bad).status_code == 400

                # Invalid source in run-now returns 400
                assert client.post("/api/run-now", json={"sources": ["noexiste"]}).status_code == 400

                # Custom run options forwarded
                r_run = client.post(
                    "/api/run-now",
                    json={
                        "sources": ["getonboard"],
                        "dry_run": True,
                        "skip_llm": True,
                        "skip_email": True,
                    },
                )
                assert r_run.status_code == 200
                assert captured_opts[-1] == RunOptions(
                    sources=("getonboard",),
                    dry_run=True,
                    skip_llm=True,
                    skip_email=True,
                )

                # Cancel returns 409 when idle, 200 when running
                assert client.post("/api/run-cancel").status_code == 409
                running_state["running"] = True
                assert client.post("/api/run-cancel").status_code == 200
                assert cancel_calls["count"] == 1
        finally:
            server.stop()
