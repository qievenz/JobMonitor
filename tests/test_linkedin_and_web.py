from __future__ import annotations

import threading
from pathlib import Path

import httpx

from workana_monitor.config import (
    FilterConfig,
    MonitorConfig,
    SearchConfig,
    TelegramConfig,
    apply_web_config,
    export_web_config,
)
from workana_monitor.filters import evaluate_job
from workana_monitor.sources import infer_source_from_url, parse_source_payload
from workana_monitor.sources.linkedin import build_linkedin_search_url
from workana_monitor.storage import JobStorage
from workana_monitor.web import ConfigWebServer


def test_linkedin_url_builder_and_inference() -> None:
    url = build_linkedin_search_url(
        keywords=".net",
        location="Argentina",
        modality="remote",
        time_range="r86400",
    )
    assert url.startswith("https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?")
    assert "keywords=.net" in url
    assert "location=Argentina" in url
    assert "f_WT=2" in url
    assert "f_TPR=r86400" in url
    assert infer_source_from_url(url) == "linkedin"


def test_parse_linkedin_guest_html() -> None:
    html = """
    <li>
      <div class="base-card base-search-card job-search-card" data-entity-urn="urn:li:jobPosting:4123456789">
        <a class="base-card__full-link" href="https://ar.linkedin.com/jobs/view/senior-dotnet-engineer-at-fintech-4123456789?refId=abc&trackingId=xyz">
          <span class="sr-only">Senior .NET Engineer</span>
        </a>
        <div class="base-search-card__info">
          <h3 class="base-search-card__title">Senior .NET Engineer</h3>
          <h4 class="base-search-card__subtitle">
            <a class="hidden-nested-link" href="https://www.linkedin.com/company/fintech">FinTech AR</a>
          </h4>
          <div class="base-search-card__metadata">
            <span class="job-search-card__location">Buenos Aires, Argentina</span>
            <span class="job-search-card__salary-info">$4,500 - $6,000</span>
            <time class="job-search-card__listdate--new" datetime="2026-12-24">2 hours ago</time>
          </div>
        </div>
      </div>
    </li>
    <li>
      <div class="base-card base-search-card job-search-card" data-entity-urn="urn:li:jobPosting:4999999999">
        <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/csharp-dev-hybrid-4999999999?trackingId=111"></a>
        <div class="base-search-card__info">
          <h3 class="base-search-card__title">C# Backend Developer (Hybrid)</h3>
          <h4 class="base-search-card__subtitle">Corp Hybrid</h4>
          <div class="base-search-card__metadata">
            <span class="job-search-card__location">Córdoba, Argentina</span>
            <time class="job-search-card__listdate" datetime="2026-12-23">1 day ago</time>
          </div>
        </div>
      </div>
    </li>
    """
    search_url = build_linkedin_search_url(keywords=".net", location="Argentina", modality="remote")
    jobs = parse_source_payload(
        "linkedin",
        html,
        search_name="LinkedIn: .NET Remoto",
        search_url=search_url,
    )
    assert len(jobs) == 2

    j1, j2 = jobs
    assert j1.source == "linkedin"
    assert j1.slug == "linkedin:4123456789"
    assert j1.url == "https://ar.linkedin.com/jobs/view/senior-dotnet-engineer-at-fintech-4123456789"
    assert j1.title == "Senior .NET Engineer"
    assert j1.company == "FinTech AR"
    assert j1.budget == "$4,500 - $6,000"
    assert j1.is_remote is True
    assert j1.employment_type == "Remote"
    assert j1.location_restrictions == ("Buenos Aires", "Argentina")

    # Explicit "(Hybrid)" in title overrides f_WT=2
    assert j2.slug == "linkedin:4999999999"
    assert j2.is_remote is False
    assert j2.employment_type == "Hybrid"

    # Verify filter evaluation respects require_remote and allowed_locations
    strict_remote = FilterConfig(
        require_remote=True,
        require_include_match=True,
        include_keywords=(".net", "c#"),
        allowed_locations=("argentina", "latam"),
    )
    assert evaluate_job(j1, strict_remote).accepted is True
    assert evaluate_job(j2, strict_remote).accepted is False


def test_parse_linkedin_empty_html() -> None:
    assert parse_source_payload("linkedin", "   ", search_name="Empty") == []


def test_web_server_per_source_config_persistence() -> None:
    base_cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="LinkedIn .NET",
                url=build_linkedin_search_url(keywords=".net", location="Argentina", modality="remote"),
                source="linkedin",
                enabled=True,
            ),
            SearchConfig(
                name="Get on Board .NET",
                url="https://www.getonbrd.com/api/v0/search/jobs?query=.net",
                source="getonboard",
                enabled=True,
            ),
        ),
        all_searches=(
            SearchConfig(
                name="LinkedIn .NET",
                url=build_linkedin_search_url(keywords=".net", location="Argentina", modality="remote"),
                source="linkedin",
                enabled=True,
            ),
            SearchConfig(
                name="Get on Board .NET",
                url="https://www.getonbrd.com/api/v0/search/jobs?query=.net",
                source="getonboard",
                enabled=True,
            ),
        ),
        filters=FilterConfig(include_keywords=(".net",), require_include_match=True),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=Path(":memory:"),
    )

    current_holder = {"cfg": base_cfg}
    triggered = threading.Event()

    with JobStorage(Path(":memory:")) as storage:
        server = ConfigWebServer(
            host="127.0.0.1",
            port=0,
            base_config=base_cfg,
            storage=storage,
            get_current_config=lambda: current_holder["cfg"],
            on_config_updated=lambda new_cfg: current_holder.__setitem__("cfg", new_cfg),
            on_trigger_cycle=triggered.set,
        )
        server.start()
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            with httpx.Client(base_url=base_url, timeout=5.0) as client:
                # 1. Serve HTML UI
                r_html = client.get("/")
                assert r_html.status_code == 200
                assert "JobMonitor" in r_html.text

                # 2. Fetch initial config
                r_cfg = client.get("/api/config")
                assert r_cfg.status_code == 200
                payload = r_cfg.json()
                assert payload["has_override"] is False
                source_ids = [s["id"] for s in payload["sources"]]
                assert "linkedin" in source_ids
                assert "getonboard" in source_ids

                # 3. Build LinkedIn URL via API
                r_li = client.post(
                    "/api/linkedin-url",
                    json={"keywords": "kafka", "location": "Latin America", "modality": "remote_hybrid"},
                )
                assert r_li.status_code == 200
                li_url = r_li.json()["url"]
                assert "f_WT=2%2C3" in li_url

                # 4. Update per-source filters independently (LinkedIn vs Get on Board)
                updated_cfg = payload["config"]
                updated_cfg["source_filters"]["linkedin"]["include_keywords"] = ["kafka", "c#"]
                updated_cfg["source_filters"]["linkedin"]["require_remote"] = False
                updated_cfg["source_filters"]["getonboard"]["include_keywords"] = [".net", "postgresql"]
                updated_cfg["source_filters"]["getonboard"]["require_remote"] = True
                updated_cfg["searches"].append(
                    {
                        "name": "LinkedIn Kafka",
                        "source": "linkedin",
                        "url": li_url,
                        "enabled": True,
                        "filters": None,
                    }
                )

                r_put = client.put("/api/config", json=updated_cfg)
                assert r_put.status_code == 200
                assert r_put.json()["ok"] is True

                # Verify live MonitorConfig reflects independent per-source filters
                live_cfg = current_holder["cfg"]
                assert len(live_cfg.searches) == 3
                li_search = next(s for s in live_cfg.searches if s.source == "linkedin")
                gob_search = next(s for s in live_cfg.searches if s.source == "getonboard")
                assert live_cfg.effective_filters(li_search).include_keywords == ("kafka", "c#")
                assert live_cfg.effective_filters(li_search).require_remote is False
                assert live_cfg.effective_filters(gob_search).include_keywords == (".net", "postgresql")
                assert live_cfg.effective_filters(gob_search).require_remote is True

                # Verify persisted in SQLite
                saved = storage.get_web_config()
                assert saved is not None
                reloaded = apply_web_config(base_cfg, saved)
                assert reloaded.source_filters["linkedin"].include_keywords == ("kafka", "c#")
                assert reloaded.source_filters["getonboard"].require_remote is True

                # 5. Trigger run-now
                r_run = client.post("/api/run-now")
                assert r_run.status_code == 200
                assert triggered.is_set()

                # 6. Reset back to base config.yaml
                r_reset = client.post("/api/config/reset")
                assert r_reset.status_code == 200
                assert storage.get_web_config() is None
                assert current_holder["cfg"] == base_cfg
        finally:
            server.stop()


def test_web_server_applications_tracker_crud() -> None:
    base_cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="LinkedIn .NET",
                url=build_linkedin_search_url(keywords=".net", location="Argentina", modality="remote"),
                source="linkedin",
                enabled=True,
            ),
        ),
        filters=FilterConfig(include_keywords=(".net",)),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=Path(":memory:"),
    )

    from workana_monitor.models import Job

    with JobStorage(Path(":memory:")) as storage:
        sample_job = Job(
            slug="linkedin:987654321",
            url="https://www.linkedin.com/jobs/view/987654321",
            title="Senior .NET Backend",
            budget="USD 5,000",
            bids_count=None,
            bids_raw="",
            has_verified_payment=False,
            is_hourly=False,
            skills=(".NET", "Kafka"),
            description="FinTech role",
            posted_date="2026-12-24",
            country="Argentina",
            language="ES",
            source="linkedin",
            search_name="LinkedIn .NET",
        )
        storage.upsert_seen_job(sample_job, notified=True, filter_status="notified")

        server = ConfigWebServer(
            host="127.0.0.1",
            port=0,
            base_config=base_cfg,
            storage=storage,
            get_current_config=lambda: base_cfg,
            on_config_updated=lambda _cfg: None,
        )
        server.start()
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            with httpx.Client(base_url=base_url, timeout=5.0) as client:
                # 1. Create application from discovered job
                r_create = client.post(
                    "/api/applications",
                    json={
                        "job_slug": sample_job.slug,
                        "title": sample_job.title,
                        "company": "FinTech AR",
                        "source": "linkedin",
                        "url": sample_job.url,
                        "status": "to_apply",
                        "notes": "Buen match con Kafka y .NET",
                    },
                )
                assert r_create.status_code == 200
                app_id = r_create.json()["application"]["id"]
                assert r_create.json()["counts"]["to_apply"] == 1

                # 2. Create manual skipped entry with reason
                r_skip = client.post(
                    "/api/applications",
                    json={
                        "title": "Dev .NET Presencial",
                        "company": "Legacy SA",
                        "source": "manual",
                        "status": "skipped",
                        "reason": "100% presencial",
                    },
                )
                assert r_skip.status_code == 200
                skip_id = r_skip.json()["application"]["id"]
                assert r_skip.json()["counts"]["skipped"] == 1

                # 3. Verify /api/jobs exposes joined app_status
                r_jobs = client.get("/api/jobs")
                assert r_jobs.status_code == 200
                assert r_jobs.json()["jobs"][0]["app_status"] == "to_apply"

                # 4. Reject invalid status
                r_bad = client.put(f"/api/applications/{app_id}", json={"status": "inventado"})
                assert r_bad.status_code == 400

                # 5. Advance to interview with dates
                r_upd = client.put(
                    f"/api/applications/{app_id}",
                    json={
                        "status": "interview",
                        "applied_at": "2026-12-24",
                        "contacted_at": "2026-12-26",
                        "interview_at": "2026-12-29",
                        "notes": "Entrevista técnica con TL",
                    },
                )
                assert r_upd.status_code == 200
                assert r_upd.json()["application"]["status"] == "interview"
                assert r_upd.json()["counts"]["interview"] == 1

                # 6. Filter by status and query
                r_list = client.get("/api/applications", params={"status": "skipped", "q": "presencial"})
                assert r_list.status_code == 200
                apps = r_list.json()["applications"]
                assert len(apps) == 1
                assert apps[0]["reason"] == "100% presencial"

                # 7. Delete entry
                r_del = client.delete(f"/api/applications/{skip_id}")
                assert r_del.status_code == 200
                assert r_del.json()["counts"]["skipped"] == 0
                assert r_del.json()["counts"]["total"] == 1
        finally:
            server.stop()
