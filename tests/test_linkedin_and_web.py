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


def test_monitor_cycle_auto_populates_applications_without_overwriting() -> None:
    import json
    from unittest.mock import MagicMock

    from workana_monitor.monitor import WorkanaMonitor

    getonboard_payload = json.dumps(
        {
            "data": [
                {
                    "id": "sr-dotnet-1",
                    "type": "job",
                    "links": {"public_url": "https://www.getonbrd.com/jobs/sr-dotnet-1"},
                    "attributes": {
                        "title": "Senior .NET Backend",
                        "description": "<p>C# .NET Kafka PostgreSQL</p>",
                        "remote": True,
                        "remote_modality": "fully_remote",
                        "remote_zone": "LATAM",
                        "min_salary": 4500,
                        "max_salary": 6000,
                        "published_at": 1796053870,
                        "company": {"data": {"id": "c1", "type": "company", "attributes": {"name": "FinCorp"}}},
                        "tags": {"data": [{"id": "t1", "type": "tag", "attributes": {"name": "C#"}}]},
                    },
                },
                {
                    "id": "wp-dev-2",
                    "type": "job",
                    "links": {"public_url": "https://www.getonbrd.com/jobs/wp-dev-2"},
                    "attributes": {
                        "title": "WordPress Developer",
                        "description": "<p>Elementor PHP</p>",
                        "remote": True,
                        "remote_modality": "fully_remote",
                        "countries": ["Remote"],
                        "published_at": 1796053870,
                    },
                },
            ]
        }
    )

    cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="Get on Board: .NET",
                url="https://www.getonbrd.com/api/v0/search/jobs?query=.net",
                source="getonboard",
                enabled=True,
                filters=FilterConfig(
                    include_keywords=(".net", "kafka"),
                    exclude_keywords=("wordpress",),
                    require_include_match=True,
                    require_remote=True,
                ),
            ),
        ),
        filters=FilterConfig(),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=Path(":memory:"),
        seed_on_first_run=False,
        inter_search_delay_seconds=0.0,
    )

    fetcher = MagicMock()
    fetcher.fetch.return_value = getonboard_payload
    notifier = MagicMock()
    notifier.send_html.return_value = True

    with JobStorage(Path(":memory:")) as storage:
        monitor = WorkanaMonitor(
            config=cfg,
            storage=storage,
            fetcher=fetcher,
            notifier=notifier,
            dry_run=False,
        )
        stats = monitor.run_cycle()
        assert stats.jobs_notified == 1
        assert stats.jobs_filtered == 1

        apps = storage.list_applications()
        assert len(apps) == 1
        app = apps[0]
        assert app["job_slug"] == "getonboard:sr-dotnet-1"
        assert app["status"] == "to_apply"
        assert app["company"] == "FinCorp"
        assert app["budget"] == "USD 4,500 - 6,000 / mes"
        assert app["location"] == "LATAM"
        assert app["modality"] == "Fully Remote"
        assert ".net" in app["matched_keywords"]
        assert "kafka" in app["matched_keywords"]

        # Simulate user marking it as applied with notes
        storage.update_application(
            app["id"],
            {"status": "applied", "applied_at": "2026-12-24", "notes": "CV enviado"},
        )

        # Even if job is re-processed via pending status, user state must NEVER be overwritten
        storage.mark_filter_status("getonboard:sr-dotnet-1", "pending")
        storage._conn.execute(
            "UPDATE jobs SET notified = 0 WHERE job_slug = ?",
            ("getonboard:sr-dotnet-1",),
        )
        storage._conn.commit()
        monitor.run_cycle()

        after = storage.get_application(app["id"])
        assert after is not None
        assert after["status"] == "applied"
        assert after["applied_at"] == "2026-12-24"
        assert after["notes"] == "CV enviado"


def test_legacy_db_migration_and_import_seeded_endpoint(tmp_path: Path) -> None:
    import sqlite3

    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_file))
    with conn:
        conn.execute(
            """
            CREATE TABLE jobs (
                job_slug TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                title TEXT NOT NULL,
                search_name TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'workana',
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                bids_count INTEGER,
                notified INTEGER NOT NULL DEFAULT 0,
                filter_status TEXT NOT NULL DEFAULT 'pending'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO jobs VALUES (
                'linkedin:111', 'https://www.linkedin.com/jobs/view/111',
                'Staff .NET Engineer', 'LinkedIn .NET', 'linkedin',
                '2026-12-20T10:00:00+00:00', '2026-12-20T10:00:00+00:00',
                NULL, 1, 'notified'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO jobs VALUES (
                'getonboard:222', 'https://www.getonbrd.com/jobs/222',
                'Backend C# Dev', 'GoB', 'getonboard',
                '2026-12-19T10:00:00+00:00', '2026-12-19T10:00:00+00:00',
                NULL, 0, 'seeded'
            )
            """
        )
    conn.close()

    base_cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="LinkedIn .NET",
                url=build_linkedin_search_url(keywords=".net", location="Argentina", modality="remote"),
                source="linkedin",
                enabled=True,
            ),
        ),
        filters=FilterConfig(),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=db_file,
    )

    with JobStorage(db_file) as storage:
        # notified job was auto-backfilled on init; seeded job stays untracked until requested
        assert storage.get_application_counts()["total"] == 1
        assert storage.count_untracked_jobs(("seeded",)) == 1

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
                r_apps = client.get("/api/applications", params={"source": "linkedin"})
                assert r_apps.status_code == 200
                data = r_apps.json()
                assert len(data["applications"]) == 1
                assert data["applications"][0]["job_slug"] == "linkedin:111"
                assert data["untracked_seeded"] == 1

                r_imp = client.post("/api/applications/import-jobs", json={"include_seeded": True})
                assert r_imp.status_code == 200
                assert r_imp.json()["imported"] == 1
                assert r_imp.json()["untracked_seeded"] == 0
                assert r_imp.json()["counts"]["total"] == 2
        finally:
            server.stop()


def test_dry_run_does_not_create_applications() -> None:
    from unittest.mock import MagicMock

    from workana_monitor.monitor import WorkanaMonitor

    payload = (
        '<div class="base-card" data-entity-urn="urn:li:jobPosting:555">'
        '<a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/555"></a>'
        '<h3 class="base-search-card__title">Senior .NET Engineer</h3>'
        '<h4 class="base-search-card__subtitle">Acme</h4>'
        '<span class="job-search-card__location">Remote</span>'
        '</div>'
    )
    cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="LI",
                url=build_linkedin_search_url(keywords=".net", location="Argentina", modality="remote"),
                source="linkedin",
                enabled=True,
                filters=FilterConfig(include_keywords=(".net",), require_include_match=True),
            ),
        ),
        filters=FilterConfig(),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=Path(":memory:"),
        seed_on_first_run=False,
    )
    fetcher = MagicMock()
    fetcher.fetch.return_value = payload
    notifier = MagicMock()

    with JobStorage(Path(":memory:")) as storage:
        monitor = WorkanaMonitor(
            config=cfg,
            storage=storage,
            fetcher=fetcher,
            notifier=notifier,
            dry_run=True,
        )
        stats = monitor.run_cycle()
        assert stats.jobs_notified == 1
        assert storage.get_application_counts()["total"] == 0


def test_linkedin_detail_enrichment_filters_hidden_remote_limits() -> None:
    from unittest.mock import MagicMock

    from workana_monitor.models import FetchBlockedError
    from workana_monitor.monitor import WorkanaMonitor
    from workana_monitor.sources.linkedin import (
        build_linkedin_job_detail_url,
        extract_linkedin_job_id,
        parse_linkedin_job_detail_html,
    )

    assert extract_linkedin_job_id("linkedin:4123456789") == "4123456789"
    assert (
        extract_linkedin_job_id("https://www.linkedin.com/jobs/view/senior-net-4123456789")
        == "4123456789"
    )
    assert (
        build_linkedin_job_detail_url("4123456789")
        == "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4123456789"
    )

    search_html = """
    <li>
      <div class="base-card" data-entity-urn="urn:li:jobPosting:100001">
        <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/dotnet-br-100001"></a>
        <h3 class="base-search-card__title">Senior .NET Developer</h3>
        <h4 class="base-search-card__subtitle">Empresa BR</h4>
        <span class="job-search-card__location">Latin America</span>
      </div>
    </li>
    <li>
      <div class="base-card" data-entity-urn="urn:li:jobPosting:100002">
        <a class="base-card__full-link" href="https://www.linkedin.com/jobs/view/dotnet-latam-100002"></a>
        <h3 class="base-search-card__title">Senior .NET Engineer</h3>
        <h4 class="base-search-card__subtitle">GlobalCo</h4>
        <span class="job-search-card__location">Latin America</span>
      </div>
    </li>
    """
    detail_restricted_html = """
    <div class="show-more-less-html__markup">
      <p>Contrato: Home Office. Modalidade 100% remota.</p>
      <p>Candidatos de Vera Cruz, Lauro de Freitas, Itaparica ou Simões Filho também são considerados para esta vaga.</p>
    </div>
    """
    detail_open_html = """
    <div class="show-more-less-html__markup">
      <p>100% remote across Latin America. No in-office days required.</p>
      <p>Stack: C#, .NET 8, Kafka, PostgreSQL.</p>
    </div>
    """

    parsed_detail = parse_linkedin_job_detail_html(detail_restricted_html)
    assert "Vera Cruz" in parsed_detail.description
    assert "\n" in parsed_detail.description

    def fake_fetch(url: str, *, accept: str | None = None, source: str = "") -> str:
        if "jobPosting/100001" in url:
            return detail_restricted_html
        if "jobPosting/100002" in url:
            return detail_open_html
        return search_html

    cfg = MonitorConfig(
        searches=(
            SearchConfig(
                name="LI .NET",
                url=build_linkedin_search_url(keywords=".net", location="Latin America", modality="remote"),
                source="linkedin",
                enabled=True,
                filters=FilterConfig(
                    max_bids=None,
                    include_keywords=(".net",),
                    require_include_match=True,
                    require_remote=True,
                    check_remote_limits=True,
                    allowed_locations=("worldwide", "latam", "latin america", "argentina"),
                ),
            ),
        ),
        filters=FilterConfig(),
        telegram=TelegramConfig(bot_token="", chat_id=""),
        db_path=Path(":memory:"),
        seed_on_first_run=False,
        inter_search_delay_seconds=0.0,
    )

    fetcher = MagicMock()
    fetcher.fetch.side_effect = fake_fetch
    notifier = MagicMock()
    notifier.send_html.return_value = True

    with JobStorage(Path(":memory:")) as storage:
        monitor = WorkanaMonitor(
            config=cfg,
            storage=storage,
            fetcher=fetcher,
            notifier=notifier,
            dry_run=False,
            sleep_fn=lambda _: None,
        )
        stats = monitor.run_cycle()
        assert stats.jobs_filtered == 1
        assert stats.jobs_notified == 1
        sent_msg = notifier.send_html.call_args.args[0]
        assert "GlobalCo" in sent_msg
        assert "Kafka" in sent_msg
        assert storage.get_job("linkedin:100001")["filter_status"] == "filtered_out"
        assert "remote_limit:location:" in storage.get_job("linkedin:100001")["reject_reason"]
        assert storage.get_job("linkedin:100002")["filter_status"] == "notified"
        assert storage.get_job("linkedin:100002")["reject_reason"] == ""
        recent = storage.list_recent_jobs(limit=10, status="filtered_out")
        assert len(recent) == 1
        assert "Vera Cruz" in recent[0]["reject_reason"]

    # Circuit breaker: if detail endpoint blocks once, remaining candidate jobs skip detail fetch
    fetch_calls: list[str] = []

    def blocking_detail_fetch(url: str, *, accept: str | None = None, source: str = "") -> str:
        fetch_calls.append(url)
        if "jobPosting/" in url:
            raise FetchBlockedError(url=url, reason="429", status_code=429, source="linkedin")
        return search_html

    fetcher2 = MagicMock()
    fetcher2.fetch.side_effect = blocking_detail_fetch
    notifier2 = MagicMock()
    notifier2.send_html.return_value = True

    with JobStorage(Path(":memory:")) as storage2:
        monitor2 = WorkanaMonitor(
            config=cfg,
            storage=storage2,
            fetcher=fetcher2,
            notifier=notifier2,
            dry_run=False,
            sleep_fn=lambda _: None,
        )
        stats2 = monitor2.run_cycle()
        assert stats2.jobs_notified == 2
        assert len([u for u in fetch_calls if "jobPosting/" in u]) == 1


def test_web_status_endpoint_run_now_conflict_and_overlap_guard() -> None:
    from unittest.mock import MagicMock

    from workana_monitor.monitor import WorkanaMonitor

    status_holder = {
        "running": True,
        "phase": "llm",
        "current_search": "LinkedIn .NET",
        "current_job": "Senior .NET",
        "searches_done": 1,
        "searches_total": 4,
        "jobs_fetched": 12,
        "jobs_filtered": 8,
        "jobs_notified": 1,
        "elapsed_seconds": 25,
    }
    triggered = threading.Event()
    base_cfg = MonitorConfig(
        searches=(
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
        seed_on_first_run=False,
        inter_search_delay_seconds=0.0,
    )

    with JobStorage(Path(":memory:")) as storage:
        server = ConfigWebServer(
            host="127.0.0.1",
            port=0,
            base_config=base_cfg,
            storage=storage,
            get_current_config=lambda: base_cfg,
            on_config_updated=lambda _cfg: None,
            on_trigger_cycle=triggered.set,
            get_status=lambda: dict(status_holder),
        )
        server.start()
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            with httpx.Client(base_url=base_url, timeout=5.0) as client:
                r_html = client.get("/")
                assert "runStatusBar" in r_html.text
                assert "pollRunStatus" in r_html.text

                r_st = client.get("/api/status")
                assert r_st.status_code == 200
                assert r_st.json()["status"]["running"] is True
                assert r_st.json()["status"]["phase"] == "llm"

                r_conflict = client.post("/api/run-now")
                assert r_conflict.status_code == 409
                assert r_conflict.json()["running"] is True
                assert not triggered.is_set()

                status_holder["running"] = False
                status_holder["phase"] = "idle"
                r_ok = client.post("/api/run-now")
                assert r_ok.status_code == 200
                assert triggered.is_set()
        finally:
            server.stop()

        # Verify monitor tracks live status and prevents overlapping run_cycle calls
        entered = threading.Event()
        release = threading.Event()

        def slow_fetch(url: str, **_: object) -> str:
            entered.set()
            release.wait(timeout=3.0)
            return ""

        fetcher = MagicMock()
        fetcher.fetch.side_effect = slow_fetch
        notifier = MagicMock()
        monitor = WorkanaMonitor(base_cfg, storage, fetcher, notifier, sleep_fn=lambda _: None)

        t = threading.Thread(target=monitor.run_cycle)
        t.start()
        assert entered.wait(timeout=2.0)
        live = monitor.get_status()
        assert live["running"] is True
        assert live["phase"] == "fetching"
        assert live["searches_total"] == 1
        assert live["current_search"] == "LI"

        # Overlapping call must return immediately without calling fetch again
        overlap_stats = monitor.run_cycle()
        assert overlap_stats.searches_ok == 0
        assert fetcher.fetch.call_count == 1

        release.set()
        t.join(timeout=3.0)
        after = monitor.get_status()
        assert after["running"] is False
        assert after["phase"] == "idle"
        assert "1/1 búsquedas" in after["last_summary"]
