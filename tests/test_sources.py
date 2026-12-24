from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import httpx
import pytest

from workana_monitor.config import FilterConfig, MonitorConfig, SearchConfig, TelegramConfig
from workana_monitor.fetcher import WorkanaFetcher
from workana_monitor.filters import evaluate_job
from workana_monitor.models import Job, ParseError
from workana_monitor.monitor import WorkanaMonitor
from workana_monitor.sources import infer_source_from_url, parse_source_payload
from workana_monitor.storage import JobStorage
from workana_monitor.telegram import format_job_message, TelegramNotifier


def test_source_inference_from_url() -> None:
    assert infer_source_from_url("https://www.workana.com/jobs?skills=net") == "workana"
    assert infer_source_from_url("https://himalayas.app/jobs/api/search?q=.net") == "himalayas"
    assert infer_source_from_url("https://remoteok.com/api") == "remoteok"
    assert infer_source_from_url("https://weworkremotely.com/remote-jobs.rss") == "weworkremotely"
    assert infer_source_from_url("https://www.getonbrd.com/api/v0/search/jobs?query=.net") == "getonboard"


def test_search_config_rejects_unknown_source() -> None:
    with pytest.raises(ValueError, match="Unsupported source"):
        SearchConfig(name="Bad", url="https://example.com", source="unknown_board")


def test_parse_himalayas_json_and_rss() -> None:
    json_payload = json.dumps(
        {
            "jobs": [
                {
                    "title": "Senior Backend Engineer (.NET / Kafka)",
                    "excerpt": "Build resilient distributed systems.",
                    "companyName": "Opinov8",
                    "companySlug": "opinov8",
                    "employmentType": "Contract",
                    "minSalary": 90000,
                    "maxSalary": 120000,
                    "salaryPeriod": "annual",
                    "seniority": ["Senior"],
                    "currency": "USD",
                    "locationRestrictions": [],
                    "categories": [".NET-Developer", "Backend-Engineer"],
                    "description": "<p>We use C#, .NET 8, Kafka, and PostgreSQL.</p>",
                    "pubDate": 1796243174,
                    "guid": "https://himalayas.app/companies/opinov8/jobs/senior-backend-net",
                    "applicationLink": "https://himalayas.app/companies/opinov8/jobs/senior-backend-net?utm_source=api",
                },
                {
                    "title": "UK Only .NET Developer",
                    "companyName": "UKCorp",
                    "companySlug": "ukcorp",
                    "employmentType": "Full Time",
                    "locationRestrictions": ["United Kingdom"],
                    "categories": [".NET-Developer"],
                    "description": "<p>C# and .NET role restricted to UK.</p>",
                    "pubDate": 1796243174,
                    "guid": "https://himalayas.app/companies/ukcorp/jobs/uk-only-net",
                },
            ]
        }
    )

    jobs = parse_source_payload("himalayas", json_payload, search_name="Himalayas: .NET")
    assert len(jobs) == 2

    first = jobs[0]
    assert first.source == "himalayas"
    assert first.slug == "himalayas:opinov8/senior-backend-net"
    assert first.company == "Opinov8"
    assert first.employment_type == "Contract"
    assert first.budget == "USD 90,000 - 120,000 / annual"
    assert first.location_restrictions == ()
    assert first.country == "Worldwide"
    assert ".NET Developer" in first.skills
    assert "Kafka" in first.description

    second = jobs[1]
    assert second.location_restrictions == ("United Kingdom",)
    assert second.country == "United Kingdom"

    rss_payload = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:himalayasJobs="https://himalayas.app/ns/jobs" xmlns:content="http://purl.org/rss/1.0/modules/content/">
      <channel>
        <title>Himalayas</title>
        <item>
          <title>Staff C# Engineer</title>
          <link>https://himalayas.app/companies/acme/jobs/staff-csharp</link>
          <category>.NET-Developer</category>
          <pubDate>Wed, 02 Dec 2026 20:36:28 GMT</pubDate>
          <himalayasJobs:companyName>Acme</himalayasJobs:companyName>
          <himalayasJobs:locationRestriction>Argentina</himalayasJobs:locationRestriction>
          <content:encoded><![CDATA[<p>C# .NET event-driven architecture.</p>]]></content:encoded>
        </item>
      </channel>
    </rss>"""
    rss_jobs = parse_source_payload("himalayas", rss_payload, search_name="Himalayas RSS")
    assert len(rss_jobs) == 1
    assert rss_jobs[0].slug == "himalayas:staff-csharp"
    assert rss_jobs[0].company == "Acme"
    assert rss_jobs[0].location_restrictions == ("Argentina",)


def test_parse_remoteok_json() -> None:
    payload = json.dumps(
        [
            {"last_updated": 1796242821, "legal": "Link back to Remote OK"},
            {
                "id": "1138416",
                "slug": "remote-senior-dotnet-engineer-fintech-1138416",
                "date": "2026-12-01T20:21:08+00:00",
                "company": "FinTechCo",
                "position": "Senior .NET Engineer",
                "tags": ["csharp", "dotnet", "contract"],
                "description": "<p>High throughput C#/.NET with Kafka &amp; Redis.</p>",
                "location": "Latin America, Worldwide",
                "salary_min": 80000,
                "salary_max": 110000,
                "url": "https://remoteok.com/remote-jobs/remote-senior-dotnet-engineer-fintech-1138416",
            },
            {
                "id": "1138417",
                "slug": "us-only-net-1138417",
                "company": "USCorp",
                "position": "Senior .NET Developer",
                "tags": ["dotnet"],
                "description": "<p>C# .NET US only.</p>",
                "location": "US Only",
                "salary_min": 0,
                "salary_max": 0,
                "url": "https://remoteok.com/remote-jobs/us-only-net-1138417",
            },
        ]
    )

    jobs = parse_source_payload("remoteok", payload, search_name="Remote OK")
    assert len(jobs) == 2

    j1, j2 = jobs
    assert j1.source == "remoteok"
    assert j1.slug == "remoteok:1138416"
    assert j1.company == "FinTechCo"
    assert j1.employment_type == "Contract / Freelance"
    assert j1.budget == "USD 80,000 - 110,000 / año"
    assert j1.location_restrictions == ()
    assert j1.country == "Worldwide"

    assert j2.slug == "remoteok:1138417"
    assert j2.location_restrictions == ("US Only",)
    assert j2.budget == "No especificado"


def test_parse_weworkremotely_rss() -> None:
    rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>We Work Remotely: Back-End Programming Jobs</title>
        <item>
          <title>Acme Corp: Senior .NET Backend Engineer</title>
          <region>Anywhere in the World</region>
          <skills>C#, .NET, PostgreSQL</skills>
          <category>Back-End Programming</category>
          <type>Contract</type>
          <description>&lt;p&gt;Build resilient .NET services with Polly and Redis.&lt;/p&gt;</description>
          <pubDate>Tue, 01 Dec 2026 18:33:49 +0000</pubDate>
          <link>https://weworkremotely.com/remote-jobs/acme-corp-senior-net-backend-engineer</link>
        </item>
        <item>
          <title>USBank: .NET Architect</title>
          <region>USA Only</region>
          <skills>C#</skills>
          <category>Back-End Programming</category>
          <type>Full-Time</type>
          <description>&lt;p&gt;US residents only.&lt;/p&gt;</description>
          <pubDate>Tue, 01 Dec 2026 18:33:49 +0000</pubDate>
          <link>https://weworkremotely.com/remote-jobs/usbank-net-architect</link>
        </item>
      </channel>
    </rss>"""

    jobs = parse_source_payload("weworkremotely", rss, search_name="WWR Back-End")
    assert len(jobs) == 2

    j1, j2 = jobs
    assert j1.source == "weworkremotely"
    assert j1.slug == "weworkremotely:acme-corp-senior-net-backend-engineer"
    assert j1.company == "Acme Corp"
    assert j1.title == "Senior .NET Backend Engineer"
    assert j1.employment_type == "Contract"
    assert j1.location_restrictions == ()
    assert j1.country == "Worldwide"
    assert "C#" in j1.skills
    assert "Back-End Programming" in j1.skills

    assert j2.location_restrictions == ("USA Only",)


def test_parse_getonboard_json() -> None:
    payload = json.dumps(
        {
            "data": [
                {
                    "id": "senior-dotnet-alluxi-remote",
                    "type": "job",
                    "links": {"public_url": "https://www.getonbrd.com/jobs/senior-dotnet-alluxi-remote"},
                    "attributes": {
                        "title": "Senior Backend C# (.NET)",
                        "projects": "<p>Arquitectura distribuida en fintech con Kafka.</p>",
                        "description": "<ul><li>Experiencia con C# y .NET 8</li></ul>",
                        "functions": "<p>Diseño de APIs resilientes.</p>",
                        "desirable": "<p>Docker y PostgreSQL.</p>",
                        "remote": True,
                        "remote_modality": "fully_remote",
                        "remote_zone": None,
                        "countries": ["Remote"],
                        "lang": "lang_not_specified",
                        "category_name": "Programming",
                        "min_salary": 4000,
                        "max_salary": 5500,
                        "published_at": 1796053870,
                        "applications_count": 42,
                        "company": {"data": {"id": "alluxi", "type": "company", "attributes": {"name": "Alluxi"}}},
                        "tags": {
                            "data": [
                                {"id": "net", "type": "tag", "attributes": {"name": ".Net"}},
                                {"id": "c-sharp", "type": "tag", "attributes": {"name": "C#"}},
                            ]
                        },
                    },
                },
                {
                    "id": "remoto-spanish-net",
                    "type": "job",
                    "attributes": {
                        "title": "Senior .NET Backend Engineer",
                        "description": "<p>C# .NET Azure remoto.</p>",
                        "remote": True,
                        "remote_modality": "fully_remote",
                        "remote_zone": "Remoto",
                        "countries": ["Remoto"],
                        "lang": "es",
                        "category_name": "Programming",
                        "min_salary": None,
                        "max_salary": None,
                        "published_at": 1796053870,
                    },
                },
                {
                    "id": "onsite-santiago-net",
                    "type": "job",
                    "attributes": {
                        "title": "Desarrollador .NET Presencial",
                        "description": "<p>Trabajo en oficina en Santiago.</p>",
                        "remote": False,
                        "remote_modality": "no_remote",
                        "remote_zone": None,
                        "countries": ["Chile"],
                        "lang": "es",
                        "category_name": "Programming",
                        "min_salary": None,
                        "max_salary": None,
                        "published_at": 1796053870,
                    },
                },
            ]
        }
    )

    jobs = parse_source_payload("getonboard", payload, search_name="Get on Board: .NET")
    assert len(jobs) == 3

    j1, j_remoto, j2 = jobs
    assert j1.source == "getonboard"
    assert j1.slug == "getonboard:senior-dotnet-alluxi-remote"
    assert j1.company == "Alluxi"
    assert j1.budget == "USD 4,000 - 5,500 / mes"
    assert j1.employment_type == "Fully Remote"
    assert j1.is_remote is True
    assert j1.location_restrictions == ()
    assert j1.bids_count is None
    assert j1.bids_raw == "42 postulaciones"
    assert ".Net" in j1.skills and "C#" in j1.skills
    assert j1.language == "ES"

    assert j_remoto.is_remote is True
    assert j_remoto.location_restrictions == ()
    assert j_remoto.country == "Remote"

    assert j2.is_remote is False
    assert j2.location_restrictions == ("Chile",)


def test_location_and_remote_filters() -> None:
    filters = FilterConfig(
        max_bids=10,
        require_verified_payment=True,
        require_include_match=True,
        require_remote=True,
        include_keywords=("c#", ".net", "kafka"),
        allowed_locations=("worldwide", "anywhere", "latam", "latin america", "argentina"),
    )

    # Worldwide .NET job from Himalayas -> accepted (even though has_verified_payment=False)
    himalayas_ok = Job(
        slug="himalayas:ok",
        url="https://himalayas.app/companies/a/jobs/ok",
        title="Senior .NET Engineer",
        budget="USD 100,000 / annual",
        bids_count=None,
        bids_raw="",
        has_verified_payment=False,
        is_hourly=False,
        skills=("C#", ".NET"),
        description="Event-driven architecture with Kafka.",
        posted_date="2026-12-02 10:00 UTC",
        country="Worldwide",
        language="EN",
        source="himalayas",
        company="Acme",
        location_restrictions=(),
        is_remote=True,
    )
    res_ok = evaluate_job(himalayas_ok, filters)
    assert res_ok.accepted is True
    assert set(res_ok.matched_include_keywords) == {"c#", ".net", "kafka"}

    # US Only job -> rejected by allowed_locations
    us_only = Job(
        slug="remoteok:us",
        url="https://remoteok.com/remote-jobs/us",
        title="Senior .NET Engineer",
        budget="No especificado",
        bids_count=None,
        bids_raw="",
        has_verified_payment=False,
        is_hourly=False,
        skills=(".NET",),
        description="C# backend.",
        posted_date="",
        country="US Only",
        language="EN",
        source="remoteok",
        location_restrictions=("US Only",),
        is_remote=True,
    )
    res_us = evaluate_job(us_only, filters)
    assert res_us.accepted is False
    assert res_us.reject_reason == "location_restricted:US Only"

    # Multi-country including Argentina -> accepted
    multi_country = Job(
        slug="himalayas:ar",
        url="https://himalayas.app/companies/a/jobs/ar",
        title="Senior .NET Engineer",
        budget="No especificado",
        bids_count=None,
        bids_raw="",
        has_verified_payment=False,
        is_hourly=False,
        skills=(".NET",),
        description="C# backend.",
        posted_date="",
        country="United States, Argentina",
        language="EN",
        source="himalayas",
        location_restrictions=("United States", "Argentina"),
        is_remote=True,
    )
    assert evaluate_job(multi_country, filters).accepted is True

    # Non-remote Get on Board job -> rejected by require_remote
    onsite = Job(
        slug="getonboard:onsite",
        url="https://www.getonbrd.com/jobs/onsite",
        title="Senior .NET Engineer",
        budget="No especificado",
        bids_count=None,
        bids_raw="",
        has_verified_payment=False,
        is_hourly=False,
        skills=(".NET",),
        description="C# backend.",
        posted_date="",
        country="Chile",
        language="ES",
        source="getonboard",
        location_restrictions=("Chile",),
        is_remote=False,
    )
    assert evaluate_job(onsite, filters).reject_reason == "not_remote"


def test_format_non_workana_job_message() -> None:
    job = Job(
        slug="remoteok:123",
        url="https://remoteok.com/remote-jobs/123",
        title="Staff C# / .NET Engineer",
        budget="USD 90,000 - 120,000 / año",
        bids_count=None,
        bids_raw="",
        has_verified_payment=False,
        is_hourly=False,
        skills=("C#", ".NET", "Kafka"),
        description="Build distributed fintech systems.",
        posted_date="2026-12-02 15:00 UTC",
        country="Worldwide",
        language="EN",
        search_name="Remote OK: Feed Global",
        source="remoteok",
        company="FinTechCo",
        employment_type="Contract / Freelance",
        location_restrictions=(),
        is_remote=True,
    )
    msg = format_job_message(job, matched_keywords=("c#", ".net", "kafka"))
    assert "Match fuerte en Remote OK" in msg
    assert "FinTechCo" in msg
    assert "USD 90,000 - 120,000 / año" in msg
    assert "Contract / Freelance" in msg
    assert "Fuente: Remote OK" in msg
    assert "Pago verificado" not in msg
    assert "Propuestas:" not in msg


def test_getonboard_remote_local_expands_and_filters_country_tenants() -> None:
    from urllib.parse import parse_qs, urlparse

    from workana_monitor.sources.getonboard import ensure_getonboard_expand_params

    raw_url = 'https://www.getonbrd.com/api/v0/search/jobs?query=.net&per_page=25&page=1&expand=["company","tags"]'
    expanded_url = ensure_getonboard_expand_params(raw_url)
    expand_val = json.loads(parse_qs(urlparse(expanded_url).query)["expand"][0])
    assert set(expand_val) >= {
        "company",
        "tags",
        "location_tenants",
        "location_regions",
        "location_cities",
    }

    payload = json.dumps(
        {
            "data": [
                {
                    "id": "desarrollador-a-java-quarkus-agilesoft-spa-remote",
                    "type": "job",
                    "attributes": {
                        "title": "Desarrollador/a Java Quarkus",
                        "description": "<p>Apache Kafka, Docker, SQL.</p>",
                        "benefits": "<ul><li>Modalidad: Remota</li><li>Seguro Yunén (REPÚBLICA DOMINICANA)</li></ul>",
                        "remote": True,
                        "remote_modality": "remote_local",
                        "remote_zone": None,
                        "countries": ["Remote"],
                        "location_regions": {"data": []},
                        "location_tenants": {
                            "data": [
                                {
                                    "id": "dominican_republic",
                                    "type": "country",
                                    "attributes": {"name": "Dominican Republic"},
                                }
                            ]
                        },
                        "location_cities": {"data": []},
                    },
                },
                {
                    "id": "unexpanded-local-remote",
                    "type": "job",
                    "attributes": {
                        "title": "Senior .NET Kafka",
                        "description": "<p>C# .NET Kafka.</p>",
                        "remote": True,
                        "remote_modality": "remote_local",
                        "remote_zone": None,
                        "countries": ["Remote"],
                        "location_regions": {"data": []},
                        "location_tenants": {"data": [{"id": 114, "type": "location_tenant"}]},
                        "location_cities": {"data": []},
                    },
                },
                {
                    "id": "niuro-sudamerica-net",
                    "type": "job",
                    "attributes": {
                        "title": "Lead .NET Backend Engineer",
                        "description": "<p>C# .NET Kafka.</p>",
                        "remote": True,
                        "remote_modality": "remote_local",
                        "remote_zone": None,
                        "countries": ["Remote"],
                        "location_regions": {
                            "data": [
                                {"id": "central_america", "type": "region", "attributes": {"name": "Centroamérica"}},
                                {"id": "south_america", "type": "region", "attributes": {"name": "Sudamérica"}},
                            ]
                        },
                        "location_tenants": {
                            "data": [
                                {"id": "mexico", "type": "country", "attributes": {"name": "Mexico"}}
                            ]
                        },
                        "location_cities": {"data": []},
                    },
                },
            ]
        }
    )

    jobs = parse_source_payload("getonboard", payload, search_name="GoB")
    assert len(jobs) == 3
    j_dr, j_unexp, j_niuro = jobs

    assert j_dr.location_restrictions == ("Dominican Republic",)
    assert "REPÚBLICA DOMINICANA" in j_dr.description
    assert j_unexp.location_restrictions == ("Local Remote (restricted)",)
    assert j_niuro.location_restrictions == ("Centroamérica", "Sudamérica", "Mexico")

    filters = FilterConfig(
        max_bids=None,
        require_include_match=True,
        require_remote=True,
        check_remote_limits=True,
        include_keywords=("kafka", ".net"),
        allowed_locations=("worldwide", "anywhere", "global", "latam", "latin america", "south america", "argentina"),
    )
    assert evaluate_job(j_dr, filters).reject_reason == "location_restricted:Dominican Republic"
    assert evaluate_job(j_unexp, filters).reject_reason == "location_restricted:Local Remote (restricted)"
    assert evaluate_job(j_niuro, filters).accepted is True


def test_incremental_per_source_seeding_on_existing_db(tmp_path: Path) -> None:
    """When a legacy Workana DB adds new sources, only new sources seed without spamming Telegram."""
    db_path = tmp_path / "monitor.db"

    # Simulate an existing legacy SQLite DB (without the 'source' column yet)
    conn = sqlite3.connect(str(db_path))
    with conn:
        conn.execute(
            """
            CREATE TABLE jobs (
                job_slug TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                title TEXT NOT NULL,
                search_name TEXT NOT NULL DEFAULT '',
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
            INSERT INTO jobs (job_slug, url, title, search_name, first_seen_at, last_seen_at, bids_count, notified, filter_status)
            VALUES ('old-workana-job', 'https://www.workana.com/job/old', 'Old', 'Workana', '2026-11-01', '2026-11-01', 2, 1, 'notified')
            """
        )
        conn.execute("CREATE TABLE monitor_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT INTO monitor_state (key, value) VALUES ('initialized', '1')")
    conn.close()

    sent_messages: list[str] = []
    remoteok_jobs = [
        {"last_updated": 1796242821, "legal": "Remote OK"},
        {
            "id": "1001",
            "slug": "existing-dotnet-job",
            "company": "OldCo",
            "position": "Senior .NET Engineer",
            "tags": ["dotnet"],
            "description": "C# .NET backend",
            "location": "Worldwide",
            "url": "https://remoteok.com/remote-jobs/existing-dotnet-job",
        },
    ]

    def fetch_handler(request: httpx.Request) -> httpx.Response:
        if "remoteok.com" in str(request.url):
            return httpx.Response(200, json=remoteok_jobs)
        return httpx.Response(
            200,
            text='<!DOCTYPE html><html><body><search :results-initials=\'{"results":[]}\'></search></body></html>',
        )

    def tg_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sent_messages.append(body["text"])
        return httpx.Response(200, json={"ok": True})

    cfg = MonitorConfig(
        searches=(
            SearchConfig(name="Workana", url="https://www.workana.com/jobs?skills=net"),
            SearchConfig(
                name="Remote OK",
                url="https://remoteok.com/api",
                filters=FilterConfig(
                    max_bids=None,
                    include_keywords=("c#", ".net", "dotnet"),
                    require_include_match=True,
                ),
            ),
        ),
        filters=FilterConfig(include_keywords=("c#", ".net")),
        telegram=TelegramConfig(bot_token="tok", chat_id="123", max_retries=1, retry_base_seconds=0.01),
        db_path=db_path,
        inter_search_delay_seconds=0.0,
        seed_on_first_run=True,
        notify_on_startup_seed=True,
    )

    with (
        JobStorage(db_path) as storage,
        WorkanaFetcher(user_agent="test", transport=httpx.MockTransport(fetch_handler)) as fetcher,
        TelegramNotifier(cfg.telegram, transport=httpx.MockTransport(tg_handler), sleep_fn=lambda _: None) as notifier,
    ):
        assert storage.is_source_initialized("workana") is True
        assert storage.is_source_initialized("remoteok") is False

        monitor = WorkanaMonitor(cfg, storage, fetcher, notifier, sleep_fn=lambda _: None)

        # Cycle 1: Remote OK seeds its baseline job without alerting it as a new job
        s1 = monitor.run_cycle()
        assert s1.searches_ok == 2
        assert s1.jobs_seeded == 1
        assert s1.jobs_notified == 0
        assert len(sent_messages) == 1
        assert "Remote OK" in sent_messages[0]
        assert "Job Monitor iniciado" in sent_messages[0]
        assert storage.is_source_initialized("remoteok") is True

        # Cycle 2: A brand-new matching .NET job appears on Remote OK -> alerts immediately
        remoteok_jobs.append(
            {
                "id": "1002",
                "slug": "brand-new-dotnet-job",
                "company": "NewFinTech",
                "position": "Staff .NET & Kafka Engineer",
                "tags": ["csharp", "dotnet", "contract"],
                "description": "High throughput C# .NET services.",
                "location": "Worldwide",
                "url": "https://remoteok.com/remote-jobs/brand-new-dotnet-job",
            }
        )
        s2 = monitor.run_cycle()
        assert s2.jobs_seeded == 0
        assert s2.jobs_notified == 1
        assert len(sent_messages) == 2
        assert "Staff .NET &amp; Kafka Engineer" in sent_messages[1]
        assert "Match fuerte en Remote OK" in sent_messages[1]


def test_invalid_payloads_raise_parse_error() -> None:
    with pytest.raises(ParseError):
        parse_source_payload("himalayas", "not json or xml")
    with pytest.raises(ParseError):
        parse_source_payload("remoteok", '{"not": "a list"}')
    with pytest.raises(ParseError):
        parse_source_payload("weworkremotely", "<broken><xml>")
    with pytest.raises(ParseError):
        parse_source_payload("getonboard", '{"missing": "data"}')
