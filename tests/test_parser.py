from __future__ import annotations

from pathlib import Path

import pytest

from workana_monitor.models import ParseError
from workana_monitor.parser import (
    detect_challenge_page,
    parse_bids_count,
    parse_workana_jobs_html,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_real_workana_skills_fixture() -> None:
    html_text = (FIXTURES / "workana_skills_real.html").read_text(encoding="utf-8")
    jobs = parse_workana_jobs_html(html_text, search_name="Skills Core")

    assert len(jobs) == 8

    first = jobs[0]
    assert first.slug == "develop-an-ai-personal-assistant-for-barracuda-yacht-design-office"
    assert first.title == "Develop an Ai Personal Assistant for Barracuda Yacht Design Office"
    assert (
        first.url
        == "https://www.workana.com/job/develop-an-ai-personal-assistant-for-barracuda-yacht-design-office"
    )
    assert first.budget == "USD 1.000 - 3.000"
    assert first.bids_count == 124
    assert first.has_verified_payment is True
    assert first.client_rating == 4.5
    assert first.is_hourly is False
    assert "Python" in first.skills
    assert "API" in first.skills
    assert first.country == "España"
    assert first.language == "EN"
    assert first.search_name == "Skills Core"
    assert "Categoría:" not in first.description
    assert "Barracuda Yacht Design" in first.description

    low_bid_job = next(
        j for j in jobs if j.slug == "desarrollo-de-sistema-de-prediccion-de-1xbet-con-inteligencia-artificial"
    )
    assert low_bid_job.bids_count == 4
    assert low_bid_job.budget == "USD 50 - 100"
    assert low_bid_job.has_verified_payment is False
    assert low_bid_job.client_rating is None
    assert "Python" in low_bid_job.skills
    assert low_bid_job.language == "ES"


def test_parse_real_workana_category_fixture_strips_zero_width_and_extracts_full_title() -> None:
    html_text = (FIXTURES / "workana_category_real.html").read_text(encoding="utf-8")
    jobs = parse_workana_jobs_html(html_text, search_name="IT")

    assert len(jobs) == 9

    solidity = next(
        j
        for j in jobs
        if j.slug == "develop-a-solidity-smart-contract-for-crypto-flash-loans-and-atomic-trades"
    )
    # Full untruncated title from <span title="..."> rather than truncated anchor text
    assert (
        solidity.title
        == "Develop a Solidity Smart Contract for Crypto Flash Loans and Atomic Trades"
    )
    assert not solidity.title.endswith("...")
    assert solidity.bids_count == 68
    assert solidity.country == "Argentina"

    pwa = next(
        j
        for j in jobs
        if j.slug == "maquetacion-web-one-page-minimalista-tipo-app-pwa-para-radio-online-html-css-js"
    )
    assert "\u200b" not in pwa.title
    assert pwa.title.startswith("Maquetación Web One Page")


def test_parse_real_workana_empty_fixture_returns_empty_list() -> None:
    html_text = (FIXTURES / "workana_empty_real.html").read_text(encoding="utf-8")
    jobs = parse_workana_jobs_html(html_text, search_name="Empty")
    assert jobs == []


def test_detect_challenge_page_no_false_positive_on_real_workana_html() -> None:
    # Real Workana 200 OK HTML includes a passive Cloudflare beacon script
    html_text = (FIXTURES / "workana_category_real.html").read_text(encoding="utf-8")
    assert "challenge-platform/scripts/jsd" in html_text
    assert detect_challenge_page(html_text) is None


def test_detect_challenge_page_catches_cloudflare_turnstile() -> None:
    challenge_html = """
    <!DOCTYPE html>
    <html>
      <head><title>Just a moment...</title></head>
      <body>
        <div class="cf-turnstile" data-sitekey="abc"></div>
      </body>
    </html>
    """
    reason = detect_challenge_page(challenge_html)
    assert reason is not None
    assert "just a moment" in reason.lower()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Propuestas: 0", 0),
        ("Propuestas: 4", 4),
        ("Propuestas: 124", 124),
        ("Bids: 12", 12),
        ("Propostas: 7", 7),
        ("Menos de 5", 4),
        ("Less than 5", 4),
        ("", None),
        (None, None),
    ],
)
def test_parse_bids_count_variants(raw: str | None, expected: int | None) -> None:
    assert parse_bids_count(raw) == expected


def test_parse_raises_on_unrelated_html() -> None:
    with pytest.raises(ParseError):
        parse_workana_jobs_html("<html><body><h1>Maintenance</h1></body></html>")


def test_parse_ssr_fallback_cards() -> None:
    ssr_html = """
    <html><body>
      <article class="project-item">
        <h2><a href="/job/backend-dotnet-api"><span title="Backend .NET 8 API">Backend...</span></a></h2>
        <span class="values">USD 500 - 1.000</span>
        <span class="bids">Propuestas: 3</span>
        <div class="project-details">Desarrollo de microservicios en C# y PostgreSQL.</div>
        <div class="skills"><a>C#</a><a>.NET</a><a>PostgreSQL</a></div>
        <span class="payment-verified">Verificado</span>
        <span class="country-name">Uruguay</span>
      </article>
    </body></html>
    """
    jobs = parse_workana_jobs_html(ssr_html, search_name="SSR")
    assert len(jobs) == 1
    assert jobs[0].slug == "backend-dotnet-api"
    assert jobs[0].title == "Backend .NET 8 API"
    assert jobs[0].bids_count == 3
    assert jobs[0].has_verified_payment is True
    assert jobs[0].skills == ("C#", ".NET", "PostgreSQL")
