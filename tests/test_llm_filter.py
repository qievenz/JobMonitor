from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import httpx

from workana_monitor.config import (
    FilterConfig,
    MonitorConfig,
    OllamaConfig,
    SearchConfig,
    TelegramConfig,
    load_config,
)
from workana_monitor.llm_filter import OllamaJobFilter, _parse_verdict
from workana_monitor.models import Job
from workana_monitor.monitor import WorkanaMonitor
from workana_monitor.storage import JobStorage
from workana_monitor.telegram import format_job_message


def _sample_job(slug: str = "linkedin:1", title: str = "Senior .NET Engineer", desc: str = "C# .NET Kafka LATAM") -> Job:
    return Job(
        slug=slug,
        url=f"https://www.linkedin.com/jobs/view/{slug.split(':')[-1]}",
        title=title,
        budget="No especificado",
        bids_count=None,
        bids_raw="",
        has_verified_payment=False,
        is_hourly=False,
        skills=(".NET", "Kafka"),
        description=desc,
        posted_date="2026-12-24",
        country="LATAM",
        language="ES",
        source="linkedin",
        company="FinTech",
        employment_type="Remote",
        location_restrictions=("LATAM",),
        is_remote=True,
    )


def test_ollama_payload_and_verdict_parsing() -> None:
    captured: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://192.168.0.109:11434/api/chat"
        captured.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "decision": "reject",
                            "score": 25,
                            "reasons": ["Exige más de 10 años como DBA", "Guardia 24x7"],
                        }
                    )
                }
            },
        )

    cfg = OllamaConfig(enabled=True, url="http://192.168.0.109:11434", model="qwen3.5:4b", min_score=50)
    with OllamaJobFilter(cfg, transport=httpx.MockTransport(handler)) as flt:
        verdict = flt.evaluate(_sample_job())

    assert verdict is not None
    assert verdict.accepted is False
    assert verdict.score == 25
    assert verdict.format_reject_reason() == "llm_reject:25:Exige más de 10 años como DBA; Guardia 24x7"

    sent = captured[0]
    assert sent["model"] == "qwen3.5:4b"
    assert sent["stream"] is False
    assert sent["think"] is False
    assert sent["options"]["num_ctx"] == 4096
    assert sent["options"]["temperature"] == 0
    assert sent["format"] == "json"

    assert _parse_verdict("no json") is None
    assert _parse_verdict('{"decision": "maybe", "score": 50, "reasons": []}') is None


def test_ollama_monitor_integration_reject_low_score_accept_and_fail_open() -> None:
    search_html = """
    <li>
      <div class="base-card" data-entity-urn="urn:li:jobPosting:700001">
        <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/dotnet-bad-700001"></a>
        <h3 class="base-search-card__title">Senior .NET Architect</h3>
        <h4 class="base-search-card__subtitle">BadCo</h4>
        <span class="job-search-card__location">LATAM</span>
      </div>
    </li>
    <li>
      <div class="base-card" data-entity-urn="urn:li:jobPosting:700002">
        <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/dotnet-good-700002"></a>
        <h3 class="base-search-card__title">Senior .NET Backend</h3>
        <h4 class="base-search-card__subtitle">GoodCo</h4>
        <span class="job-search-card__location">LATAM</span>
      </div>
    </li>
    """
    detail_good = '<div class="show-more-less-html__markup"><p>100% remote LATAM. C#, .NET 8, Kafka, Polly.</p></div>'

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_msg = body["messages"][1]["content"]
        if "BadCo" in user_msg:
            return httpx.Response(
                200,
                json={"message": {"content": json.dumps({"decision": "accept", "score": 35, "reasons": ["Bajo encaje"]})}},
            )
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps({"decision": "accept", "score": 88, "reasons": ["Match fuerte .NET y Kafka"]})}},
        )

    base_cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="LI",
                url="https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=.net&f_WT=2",
                source="linkedin",
                enabled=True,
                filters=FilterConfig(
                    max_bids=None,
                    core_keywords=(".net",),
                    require_include_match=True,
                    require_remote=True,
                    allowed_locations=("latam",),
                ),
            ),
        ),
        filters=FilterConfig(),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=Path(":memory:"),
        seed_on_first_run=False,
        inter_search_delay_seconds=0.0,
        ollama=OllamaConfig(enabled=True, url="http://192.168.0.109:11434", model="qwen3.5:4b", min_score=50),
    )

    fetcher = MagicMock()
    fetcher.fetch.side_effect = lambda url, **_: detail_good if "jobPosting/" in url else search_html
    notifier = MagicMock()
    notifier.send_html.return_value = True

    with (
        JobStorage(Path(":memory:")) as storage,
        OllamaJobFilter(base_cfg.ollama, transport=httpx.MockTransport(handler)) as llm,
    ):
        monitor = WorkanaMonitor(base_cfg, storage, fetcher, notifier, sleep_fn=lambda _: None, llm_filter=llm)
        stats = monitor.run_cycle()
        assert stats.jobs_filtered == 1
        assert stats.jobs_notified == 1
        assert storage.get_job("linkedin:700001")["reject_reason"] == "llm_reject:35:Bajo encaje"
        sent = notifier.send_html.call_args.args[0]
        assert "Fit IA:</b> 88/100" in sent
        assert "Match fuerte .NET y Kafka" in sent

    # fail_open=True notifies when Ollama is unreachable
    def fail_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable")

    notifier2 = MagicMock()
    notifier2.send_html.return_value = True
    with (
        JobStorage(Path(":memory:")) as storage2,
        OllamaJobFilter(base_cfg.ollama, transport=httpx.MockTransport(fail_handler)) as llm_down,
    ):
        monitor2 = WorkanaMonitor(base_cfg, storage2, fetcher, notifier2, sleep_fn=lambda _: None, llm_filter=llm_down)
        stats2 = monitor2.run_cycle()
        assert stats2.jobs_notified == 2


def test_config_yaml_loads_ollama_block() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    cfg = load_config(repo_root / "config.yaml")
    assert cfg.ollama.enabled is True
    assert cfg.ollama.url == "http://192.168.0.109:11434"
    assert cfg.ollama.model == "qwen3.5:4b"
    assert cfg.ollama.min_score == 50
    assert cfg.ollama.fail_open is True


def test_format_job_message_with_llm_score() -> None:
    msg = format_job_message(_sample_job(), matched_keywords=(".net", "kafka"), llm_score=84, llm_summary="Buen encaje")
    assert "🤖 <b>Fit IA:</b> 84/100 — Buen encaje" in msg


def test_ollama_web_config_roundtrip_endpoints_and_live_reload() -> None:
    from unittest.mock import patch

    from workana_monitor.config import apply_web_config, export_web_config
    from workana_monitor.llm_filter import LlmVerdict
    from workana_monitor.web import ConfigWebServer

    base_cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="LI",
                url="https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=.net&f_WT=2",
                source="linkedin",
                enabled=True,
            ),
        ),
        filters=FilterConfig(),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=Path(":memory:"),
        ollama=OllamaConfig(
            enabled=True,
            url="http://192.168.0.109:11434",
            model="qwen3.5:4b",
            min_score=50,
            profile="Perfil inicial",
        ),
    )

    exported = export_web_config(base_cfg)
    assert exported["ollama"]["url"] == "http://192.168.0.109:11434"
    assert exported["ollama"]["profile"] == "Perfil inicial"

    # Backwards compatibility when legacy override lacks "ollama"
    legacy = dict(exported)
    legacy.pop("ollama")
    assert apply_web_config(base_cfg, legacy).ollama == base_cfg.ollama

    # Editing profile / min_score persists and hot-swaps inside monitor
    updated_payload = dict(exported)
    updated_payload["ollama"] = {
        **exported["ollama"],
        "min_score": 70,
        "profile": "9 años C#/.NET, solo contractor USD.",
    }
    updated_cfg = apply_web_config(base_cfg, updated_payload)
    assert updated_cfg.ollama.min_score == 70
    assert updated_cfg.ollama.profile == "9 años C#/.NET, solo contractor USD."

    with JobStorage(Path(":memory:")) as storage:
        monitor = WorkanaMonitor(
            base_cfg,
            storage,
            MagicMock(),
            MagicMock(),
            sleep_fn=lambda _: None,
        )
        monitor.update_config(updated_cfg)
        assert monitor._llm_filter is not None
        assert monitor._llm_filter.config.min_score == 70
        assert "contractor USD" in monitor._llm_filter.config.profile

        server = ConfigWebServer(
            host="127.0.0.1",
            port=0,
            base_config=base_cfg,
            storage=storage,
            get_current_config=monitor.get_config,
            on_config_updated=monitor.update_config,
        )
        server.start()
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            with httpx.Client(base_url=base_url, timeout=5.0) as client:
                r_html = client.get("/")
                assert "navOllama" in r_html.text
                assert "ol_profile" in r_html.text
                assert "btnTestOllama" in r_html.text

                r_cfg = client.get("/api/config")
                assert r_cfg.status_code == 200
                body = r_cfg.json()
                assert "Iván Velázquez" in body["default_ollama_profile"]
                assert "9 años en C#/.NET" in body["default_ollama_profile"]

                with patch("workana_monitor.web.list_ollama_models", return_value=["qwen3.5:4b", "qwen3.5:2b"]):
                    r_models = client.post("/api/ollama/models", json={"url": "http://192.168.0.109:11434"})
                    assert r_models.status_code == 200
                    assert r_models.json()["models"] == ["qwen3.5:4b", "qwen3.5:2b"]

                mocked_verdict = LlmVerdict(decision="accept", score=82, reasons=("Buen match .NET",))
                with patch.object(OllamaJobFilter, "evaluate", return_value=mocked_verdict):
                    r_test = client.post(
                        "/api/ollama/test",
                        json={
                            "ollama": {"url": "http://192.168.0.109:11434", "model": "qwen3.5:4b", "min_score": 70},
                            "job": {"title": "Senior .NET", "location": "LATAM", "description": "C# Kafka"},
                        },
                    )
                    assert r_test.status_code == 200
                    data = r_test.json()
                    assert data["passes"] is True
                    assert data["verdict"]["score"] == 82
        finally:
            server.stop()
