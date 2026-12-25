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


def test_remote_limits_detection_portuguese_example_and_variants() -> None:
    from workana_monitor.filters import detect_remote_restrictions
    from workana_monitor.sources.common import normalize_location_restrictions

    filters = FilterConfig(
        max_bids=None,
        include_keywords=("c#", ".net", "dotnet"),
        require_include_match=True,
        require_remote=True,
        check_remote_limits=True,
        # Even if legacy user config still contains "remote", geographic limits must NOT be bypassed
        allowed_locations=("worldwide", "anywhere", "global", "remote", "latam", "latin america", "argentina"),
    )

    # Exact user LinkedIn example (PT)
    pt_city_limit = _make_job(
        source="linkedin",
        title="Desenvolvedor .NET Senior",
        skills=(".NET",),
        description=(
            "Contrato: Home Office. Modalidade 100% remota. "
            "Candidatos de Vera Cruz, Lauro de Freitas, Itaparica ou Simões Filho "
            "também são considerados para esta vaga."
        ),
        country="Remote",
        location_restrictions=(),
        is_remote=True,
    )
    res_pt = evaluate_job(pt_city_limit, filters)
    assert res_pt.accepted is False
    assert res_pt.reject_reason is not None
    assert res_pt.reject_reason.startswith("remote_limit:location:")
    assert "Vera Cruz" in res_pt.reject_reason
    assert "também são considerados" not in res_pt.reject_reason

    # Other PT/ES/EN hidden restrictions
    blocked_cases = [
        "Vaga 100% remota, mas apenas para moradores de São Paulo.",
        "Modalidade 100% remota. Necessário residir no Brasil.",
        "Trabajo remoto, solo residentes en México.",
        "Candidatos radicados en Madrid o Barcelona.",
        "Remote position. Must reside in the US or Canada.",
        "Remote (US/Canada only). Great .NET stack.",
        "Remote - Brazil. Working with C# and Kafka.",
        "W2 only, no C2C or visa sponsorship.",
        "Must be legally authorized to work in the United States.",
        "Candidates from Texas or Austin are also considered.",
        "This is a hybrid role (3 days a week in office).",
        "Modalidade híbrida: 2 dias por semana presencial no escritório.",
        "Esquema presencial obligatorio en Santiago.",
        "Relocation is required after 3 months.",
    ]
    for desc in blocked_cases:
        job = _make_job(
            source="linkedin",
            title="Senior .NET Engineer",
            skills=(".NET",),
            description=desc,
            country="Remote",
            location_restrictions=(),
            is_remote=True,
        )
        res = evaluate_job(job, filters)
        assert res.accepted is False, f"Expected rejection for: {desc!r}"
        assert res.reject_reason is not None and res.reject_reason.startswith("remote_limit:")

    # Allowed remote cases and negation guards (no false positives)
    allowed_cases = [
        "100% Remote (Worldwide). Not a hybrid role, no in-office days required.",
        "Remote (LATAM). Candidates based in Argentina, Brazil, or Colombia are welcome.",
        "Solo residentes en Argentina o Uruguay.",
        "We welcome candidates from diverse backgrounds and skill levels.",
        "This position is only open to senior engineers with .NET experience.",
        "Fully remote from anywhere. Work authorization in the US is not required.",
        "Sin trabajo presencial, modalidad 100% remota.",
    ]
    for desc in allowed_cases:
        job = _make_job(
            source="linkedin",
            title="Senior .NET Engineer",
            skills=(".NET",),
            description=desc,
            country="Remote",
            location_restrictions=(),
            is_remote=True,
        )
        res = evaluate_job(job, filters)
        assert res.accepted is True, f"Unexpected rejection for: {desc!r} ({res.reject_reason})"

    # Disabling check_remote_limits allows the job through
    disabled_filters = replace(filters, check_remote_limits=False)
    assert evaluate_job(pt_city_limit, disabled_filters).accepted is True

    # Generic "remote" in allowed_locations must not bypass explicit "Remote - US Only" restriction
    remote_us_job = _make_job(
        source="remoteok",
        title="Senior .NET Engineer",
        skills=(".NET",),
        description="Backend role.",
        country="Remote, US Only",
        location_restrictions=normalize_location_restrictions(["Remote, US Only"]),
        is_remote=True,
    )
    assert remote_us_job.location_restrictions == ("US Only",)
    assert evaluate_job(remote_us_job, filters).accepted is False

    # Pure remote/worldwide still normalizes to ()
    assert normalize_location_restrictions(["Remote"]) == ()
    assert normalize_location_restrictions(["Remoto"]) == ()
    assert normalize_location_restrictions(["Latin America", "Worldwide"]) == ()

    # exclude_locations mode works with detected description restrictions
    excl_filters = FilterConfig(
        max_bids=None,
        include_keywords=(".net",),
        require_include_match=True,
        require_remote=True,
        check_remote_limits=True,
        allowed_locations=(),
        exclude_locations=("brasil", "brazil"),
    )
    br_job = _make_job(
        source="linkedin",
        title="Senior .NET",
        description="Trabalho remoto. Necessário residir no Brasil.",
        location_restrictions=(),
        is_remote=True,
    )
    assert evaluate_job(br_job, excl_filters).accepted is False
    assert len(detect_remote_restrictions(br_job, exclude_locations=("brasil",))) >= 1


def test_layer1_and_layer2_core_title_years_and_oncall_filters() -> None:
    from workana_monitor.filters import detect_on_call_requirement, extract_required_years

    filters = FilterConfig(
        max_bids=None,
        core_keywords=("c#", ".net", "dotnet", "asp.net", "playwright"),
        include_keywords=("kafka", "redis", "sql server", "postgresql", "docker"),
        exclude_title_keywords=("dba", "java", "php", "sap"),
        require_include_match=True,
        require_remote=True,
        check_remote_limits=True,
        max_years_experience=8,
        exclude_on_call=True,
        allowed_locations=("worldwide", "latam", "argentina"),
    )

    # 1. Exact DBA offer from LinkedIn -> rejected by exclude_title_keyword:dba
    dba_job = _make_job(
        source="linkedin",
        title="DBA Senior Freelance (SQL Server, MariaDB, PostgreSQL y Cloud)",
        skills=("SQL Server", "PostgreSQL"),
        description="Más de 10 años de experiencia como DBA en entornos productivos críticos. Disponibilidad de guardia 24x7.",
        country="Argentina",
        location_restrictions=("Argentina",),
        is_remote=True,
    )
    res_dba = evaluate_job(dba_job, filters)
    assert res_dba.accepted is False
    assert res_dba.reject_reason == "exclude_title_keyword:dba"

    # 2. Even without exclude_title_keywords, secondary skill "sql server" alone cannot pass core_keywords
    no_title_excl = replace(filters, exclude_title_keywords=())
    res_dba_core = evaluate_job(
        replace(dba_job, description="SQL Server y PostgreSQL."),
        no_title_excl,
    )
    assert res_dba_core.accepted is False
    assert res_dba_core.reject_reason == "no_core_keyword_match"

    # 3. JavaScript title must NOT match "java" in exclude_title_keywords; .NET mentioning DBA/Java in description PASSES
    dotnet_mentioning_dba = _make_job(
        source="linkedin",
        title="Senior .NET Backend Engineer",
        skills=(".NET", "Kafka", "SQL Server"),
        description="Migrating legacy services from Java and collaborating with the DBA team. 5-10 años de experiencia en C#.",
        country="Argentina",
        location_restrictions=("Argentina",),
        is_remote=True,
    )
    res_ok = evaluate_job(dotnet_mentioning_dba, filters)
    assert res_ok.accepted is True
    assert res_ok.matched_include_keywords == ("c#", ".net", "kafka", "sql server")

    # 4. Years of experience extraction (ES / EN / PT + company-age false-positive guards)
    assert extract_required_years("Más de 10 años de experiencia como DBA en entornos productivos.")[0] == 11
    assert extract_required_years("10+ years of experience with C# and .NET")[0] == 10
    assert extract_required_years("5-10 años de experiencia en backend")[0] == 5
    assert extract_required_years("Mais de 9 anos de experiência em desenvolvimento")[0] == 10
    assert extract_required_years("Somos una empresa con más de 15 años en el mercado.") is None
    assert extract_required_years("Over 20 years serving enterprise clients worldwide.") is None

    too_senior = _make_job(
        source="linkedin",
        title="Staff .NET Engineer",
        skills=(".NET",),
        description="Más de 10 años de experiencia en sistemas distribuidos.",
        country="Argentina",
        location_restrictions=("Argentina",),
        is_remote=True,
    )
    res_years = evaluate_job(too_senior, filters)
    assert res_years.accepted is False
    assert res_years.reject_reason is not None
    assert res_years.reject_reason.startswith("years_above_max:11>8:")

    # 5. On-call detection + negation guard
    assert detect_on_call_requirement("Disponibilidad de guardia 24x7 para incidentes P1.") is not None
    assert detect_on_call_requirement("On-call rotation 24/7 required.") is not None
    assert detect_on_call_requirement("Sin guardias ni turnos nocturnos.") is None
    assert detect_on_call_requirement("No on-call required for this role.") is None

    oncall_job = _make_job(
        source="linkedin",
        title="Senior .NET Engineer",
        skills=(".NET",),
        description="Soporte nivel 3 con disponibilidad de guardia 24x7.",
        country="Argentina",
        location_restrictions=("Argentina",),
        is_remote=True,
    )
    res_oc = evaluate_job(oncall_job, filters)
    assert res_oc.accepted is False
    assert res_oc.reject_reason is not None
    assert res_oc.reject_reason.startswith("on_call_required:")

    # 6. Exact same offer with max_years_experience=8 (no title exclude, no core gate) rejects on years
    years_only = FilterConfig(
        max_bids=None,
        include_keywords=("sql server",),
        require_include_match=True,
        max_years_experience=8,
    )
    assert evaluate_job(dba_job, years_only).reject_reason.startswith("years_above_max:11>8:")


def test_allow_hybrid_and_onsite_allowed_locations() -> None:
    filters = FilterConfig(
        max_bids=None,
        include_keywords=(".net", "c#"),
        require_include_match=True,
        require_remote=True,
        allow_hybrid=True,
        onsite_allowed_locations=("cordoba",),
        check_remote_limits=True,
        allowed_locations=("worldwide", "latam", "argentina"),
    )

    # 1. Remote in Argentina -> accepted
    remote_ar = _make_job(
        source="linkedin",
        title="Senior .NET Engineer",
        description="100% remoto.",
        country="Argentina",
        location_restrictions=("Argentina",),
        employment_type="Remote",
        is_remote=True,
    )
    assert evaluate_job(remote_ar, filters).accepted is True

    # 2. Hybrid in Buenos Aires (even with day count / hybrid wording) -> accepted
    hybrid_ba = _make_job(
        source="linkedin",
        title="Developer .NET Sr",
        description="Modelo: Híbrido. 2 días por semana presencial en oficinas de Buenos Aires.",
        country="Provincia de Buenos Aires, Argentina",
        location_restrictions=("Provincia de Buenos Aires", "Argentina"),
        employment_type="Hybrid",
        is_remote=False,
    )
    assert evaluate_job(hybrid_ba, filters).accepted is True

    # 3. Hybrid outside Argentina/LATAM -> still rejected by allowed_locations
    hybrid_mx = _make_job(
        source="linkedin",
        title="Senior .NET Engineer",
        description="Esquema híbrido en CDMX.",
        country="Ciudad de México, México",
        location_restrictions=("Ciudad de México", "México"),
        employment_type="Hybrid",
        is_remote=False,
    )
    res_mx = evaluate_job(hybrid_mx, filters)
    assert res_mx.accepted is False
    assert (res_mx.reject_reason or "").startswith("location_restricted:")

    # 4. On-site in Córdoba (accent-insensitive, even without "Argentina") -> accepted
    onsite_cba = _make_job(
        source="linkedin",
        title="Senior C# Developer",
        description="Modalidad: presencial en Córdoba Capital. 100% presencial.",
        country="Córdoba y alrededores",
        location_restrictions=("Córdoba y alrededores",),
        employment_type="On-site",
        is_remote=False,
    )
    assert evaluate_job(onsite_cba, filters).accepted is True

    # 5. On-site in Buenos Aires (explicit employment_type) -> rejected
    onsite_ba = _make_job(
        source="linkedin",
        title="Senior .NET Developer",
        description="Excelente equipo de tecnología.",
        country="Buenos Aires, Argentina",
        location_restrictions=("Buenos Aires", "Argentina"),
        employment_type="On-site",
        is_remote=False,
    )
    res_ba_onsite = evaluate_job(onsite_ba, filters)
    assert res_ba_onsite.accepted is False
    assert res_ba_onsite.reject_reason == "onsite_location_not_allowed:Buenos Aires, Argentina"

    # 6. Hidden on-site requirement in Buenos Aires (card marked Hybrid / Remote) -> rejected
    hidden_onsite_ba = _make_job(
        source="linkedin",
        title="Senior .NET Developer",
        description="Modalidad: presencial obligatorio en Microcentro.",
        country="Buenos Aires, Argentina",
        location_restrictions=("Buenos Aires", "Argentina"),
        employment_type="Hybrid",
        is_remote=False,
    )
    res_hidden = evaluate_job(hidden_onsite_ba, filters)
    assert res_hidden.accepted is False
    assert (res_hidden.reject_reason or "").startswith("remote_limit:modality:")

    # 7. On-site in Argentina with unspecified city -> rejected (not guaranteed Córdoba)
    onsite_arg_generic = _make_job(
        source="linkedin",
        title="Senior .NET Developer",
        description="Trabajo presencial.",
        country="Argentina",
        location_restrictions=("Argentina",),
        employment_type="On-site",
        is_remote=False,
    )
    assert evaluate_job(onsite_arg_generic, filters).accepted is False

    # 8. Hybrid with explicit day count inside "disponibilidad para ir" -> allowed
    hybrid_days_ba = _make_job(
        source="linkedin",
        title="Senior .NET Developer",
        description="Disponibilidad para ir al menos 2 días presencial en oficina.",
        country="Buenos Aires, Argentina",
        location_restrictions=("Buenos Aires", "Argentina"),
        employment_type="Hybrid",
        is_remote=False,
    )
    assert evaluate_job(hybrid_days_ba, filters).accepted is True

    # 9. Remote-only filters (allow_hybrid=False, onsite_allowed_locations=()) remain strict
    strict = replace(filters, allow_hybrid=False, onsite_allowed_locations=())
    assert evaluate_job(hybrid_ba, strict).accepted is False
    assert evaluate_job(onsite_cba, strict).accepted is False

