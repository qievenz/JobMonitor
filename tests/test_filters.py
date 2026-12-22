from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from workana_monitor.config import FilterConfig
from workana_monitor.filters import evaluate_job, parse_budget_usd_range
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


def test_parse_budget_usd_range_formats() -> None:
    assert parse_budget_usd_range("USD 1.000 - 3.000") == (1000.0, 3000.0)
    assert parse_budget_usd_range("USD 500 - 1.000") == (500.0, 1000.0)
    assert parse_budget_usd_range("USD 250 - 500") == (250.0, 500.0)
    assert parse_budget_usd_range("Más de USD 3.000") == (3000.0, None)
    assert parse_budget_usd_range("Menos de USD 50") == (0.0, 50.0)
    assert parse_budget_usd_range("USD 1,500 - 2,500") == (1500.0, 2500.0)
    assert parse_budget_usd_range("No especificado") == (None, None)


def test_workana_min_budget_and_client_rating_filters() -> None:
    filters = FilterConfig(
        max_bids=10,
        require_verified_payment=True,
        min_budget_usd=1000,
        min_client_rating=4.0,
        include_keywords=("c#", ".net", "postgresql"),
        require_include_match=True,
        exclude_keywords=("next.js", "nextjs"),
    )

    low_budget = _make_job(
        title="Backend .NET",
        skills=(".NET", "PostgreSQL"),
        budget="USD 250 - 500",
        client_rating=4.5,
    )
    assert evaluate_job(low_budget, filters).reject_reason == "budget_below_min:500<1000"

    low_rating = _make_job(
        title="Backend .NET",
        skills=(".NET", "PostgreSQL"),
        budget="USD 1.000 - 3.000",
        client_rating=3.2,
    )
    assert evaluate_job(low_rating, filters).reject_reason == "client_rating_below_min:3.20<4.00"

    nextjs_job = _make_job(
        title="Desarrollador Fullstack con IA (React, Next.js, Node.js)",
        skills=("React", "Node.js", "PostgreSQL"),
        budget="USD 1.000 - 3.000",
        client_rating=5.0,
    )
    assert evaluate_job(nextjs_job, filters).reject_reason == "exclude_keyword:next.js"

    hourly_job = _make_job(
        title="Backend .NET",
        skills=(".NET", "PostgreSQL"),
        budget="USD 35 - 50 / hora",
        is_hourly=True,
        client_rating=4.8,
    )
    assert evaluate_job(hourly_job, filters).accepted is True

    more_than_3k = _make_job(
        title="Arquitectura C#/.NET",
        skills=("C#", ".NET", "PostgreSQL"),
        budget="Más de USD 3.000",
        client_rating=4.7,
    )
    assert evaluate_job(more_than_3k, filters).accepted is True

    no_rating = _make_job(
        title="Backend .NET",
        skills=(".NET",),
        budget="USD 1.000 - 3.000",
        client_rating=None,
    )
    assert evaluate_job(no_rating, filters).accepted is True
