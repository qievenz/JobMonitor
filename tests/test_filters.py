from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from workana_monitor.config import FilterConfig
from workana_monitor.filters import evaluate_job
from workana_monitor.models import Job
from workana_monitor.parser import parse_workana_jobs_html

FIXTURES = Path(__file__).parent / "fixtures"


def _make_job(**overrides: object) -> Job:
    base = Job(
        slug="sample-job",
        url="https://www.workana.com/job/sample-job",
        title="Backend Developer",
        budget="USD 500 - 1.000",
        bids_count=3,
        bids_raw="Propuestas: 3",
        has_verified_payment=True,
        is_hourly=False,
        skills=("Python", "Docker"),
        description="Necesitamos construir un servicio backend con API REST y PostgreSQL.",
        posted_date="Hace 10 minutos",
        country="Argentina",
        language="ES",
    )
    return replace(base, **overrides)


def test_filters_on_real_workana_fixtures() -> None:
    skills_html = (FIXTURES / "workana_skills_real.html").read_text(encoding="utf-8")
    category_html = (FIXTURES / "workana_category_real.html").read_text(encoding="utf-8")
    skills_jobs = parse_workana_jobs_html(skills_html)
    category_jobs = parse_workana_jobs_html(category_html)

    filters = FilterConfig(
        max_bids=10,
        include_keywords=("c#", ".net", "python", "api", "docker", "react"),
        exclude_keywords=("wordpress", "shopify", "1xbet", "apuestas"),
        require_verified_payment=False,
    )

    # The 1xbet job has 4 bids (<= 10) but MUST be excluded by exclude_keywords
    job_1xbet = next(j for j in skills_jobs if "1xbet" in j.slug)
    res_1xbet = evaluate_job(job_1xbet, filters)
    assert res_1xbet.accepted is False
    assert res_1xbet.reject_reason == "exclude_keyword:1xbet"

    # High-bid Python/AI job (124 bids) MUST be excluded by max_bids
    job_ai = skills_jobs[0]
    res_ai = evaluate_job(job_ai, filters)
    assert res_ai.accepted is False
    assert res_ai.reject_reason == "max_bids:124>10"

    # With higher max_bids, WordPress and Shopify real jobs are still rejected by exclude_keywords
    relaxed_bids = replace(filters, max_bids=200)
    wp_job = next(j for j in category_jobs if "wordpress" in j.slug)
    res_wp = evaluate_job(wp_job, relaxed_bids)
    assert res_wp.accepted is False
    assert res_wp.reject_reason == "exclude_keyword:wordpress"

    shopify_job = next(j for j in category_jobs if "landing-pages-y-tiendas-online" in j.slug)
    res_shopify = evaluate_job(shopify_job, relaxed_bids)
    assert res_shopify.accepted is False
    assert res_shopify.reject_reason in ("exclude_keyword:wordpress", "exclude_keyword:shopify")

    # Real SaaS job with Python, React.js, API, Docker should match strong include_keywords
    saas_job = next(j for j in skills_jobs if "plataforma-saas" in j.slug)
    res_saas = evaluate_job(saas_job, replace(filters, max_bids=300))
    assert res_saas.accepted is True
    assert set(res_saas.matched_include_keywords) == {"python", "api", "docker", "react"}


def test_include_keyword_boundary_matching_avoids_false_positives() -> None:
    filters = FilterConfig(
        max_bids=10,
        include_keywords=("c#", ".net", "api", "esp32"),
    )

    # "rápido" and "capital" must NOT match "api"
    non_api_job = _make_job(
        title="Sitio rápido para empresa de capital privado",
        skills=("HTML", "CSS"),
        description="Desarrollo sencillo y rápido.",
    )
    res = evaluate_job(non_api_job, filters)
    assert res.accepted is True
    assert res.matched_include_keywords == ()

    # Special symbol keywords C# and .NET (including ASP.NET) MUST match
    dotnet_job = _make_job(
        title="Integración ASP.NET Core con sensores ESP32",
        skills=("C#", ".NET Core", "REST API"),
        description="Servicio en C#/.NET para telemetría.",
    )
    res_dotnet = evaluate_job(dotnet_job, filters)
    assert res_dotnet.accepted is True
    assert res_dotnet.matched_include_keywords == ("c#", ".net", "api", "esp32")


def test_require_verified_payment_and_require_include_match() -> None:
    filters = FilterConfig(
        max_bids=10,
        include_keywords=("python",),
        require_verified_payment=True,
        require_include_match=True,
    )

    unverified = _make_job(has_verified_payment=False)
    assert evaluate_job(unverified, filters).reject_reason == "unverified_payment"

    no_kw = _make_job(title="App móvil", skills=("Kotlin",), description="Desarrollo Android")
    assert evaluate_job(no_kw, filters).reject_reason == "no_include_keyword_match"

    good = _make_job(has_verified_payment=True)
    res = evaluate_job(good, filters)
    assert res.accepted is True
    assert res.matched_include_keywords == ("python",)
