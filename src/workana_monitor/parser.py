from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .models import Job, ParseError

WORKANA_BASE_URL = "https://www.workana.com"

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_WHITESPACE_RE = re.compile(r"\s+")
_LESS_THAN_BIDS_RE = re.compile(r"(?:menos\s+de|less\s+than|<)\s*(\d+)", re.IGNORECASE)
_DIGITS_RE = re.compile(r"(\d+)")
_FOOTER_META_RE = re.compile(
    r"(?:\bCategor[ií]a\s*:|\bCategory\s*:|\bCategoria\s*:).*$",
    re.IGNORECASE | re.DOTALL,
)

_CHALLENGE_TITLE_MARKERS = (
    "just a moment",
    "attention required",
    "access denied",
    "checking your browser",
    "verify you are human",
    "ddos-guard",
    "un momento",
)

_CHALLENGE_BODY_MARKERS = (
    "cf-turnstile",
    'id="challenge-form"',
    "id='challenge-form'",
    'id="challenge-running"',
    'id="cf-challenge-running"',
    "cf-browser-verification",
    "window._cf_chl_opt",
    "challenges.cloudflare.com/turnstile",
)

_ES_STOPWORDS = frozenset(
    {
        "para",
        "con",
        "una",
        "uno",
        "del",
        "los",
        "las",
        "que",
        "por",
        "busco",
        "necesito",
        "proyecto",
        "desarrollo",
        "sobre",
        "como",
        "se",
        "el",
        "la",
        "en",
        "de",
        "debe",
        "sistema",
        "herramienta",
    }
)
_EN_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "seeking",
        "looking",
        "need",
        "project",
        "developer",
        "should",
        "will",
        "our",
        "are",
        "from",
        "within",
        "experience",
        "requirements",
        "build",
    }
)
_PT_STOPWORDS = frozenset(
    {
        "para",
        "com",
        "uma",
        "dos",
        "das",
        "preciso",
        "buscando",
        "projeto",
        "desenvolvimento",
        "voce",
        "você",
        "nao",
        "não",
        "como",
        "pelo",
        "pela",
        "nosso",
        "nossa",
    }
)


def _clean_text(value: str) -> str:
    cleaned = _ZERO_WIDTH_RE.sub("", html.unescape(value or ""))
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def detect_challenge_page(html_text: str) -> str | None:
    """Detect Cloudflare/Turnstile or anti-bot challenge pages without false positives.

    Workana normal 200 OK pages include a passive Cloudflare beacon script
    (`/cdn-cgi/challenge-platform/scripts/jsd/main.js`) alongside the `<search>`
    Vue component. Only flag a page as a challenge when `<search>` results are
    absent and explicit challenge markers are present.
    """
    if ":results-initials=" in html_text:
        return None

    lowered = html_text.lower()
    title_match = re.search(r"<title[^>]*>(.*?)</title>", lowered, re.DOTALL)
    if title_match:
        title_text = _WHITESPACE_RE.sub(" ", title_match.group(1)).strip()
        for marker in _CHALLENGE_TITLE_MARKERS:
            if marker in title_text:
                return f"challenge title matched: {title_text!r}"

    for marker in _CHALLENGE_BODY_MARKERS:
        if marker in lowered:
            return f"challenge marker matched: {marker}"

    return None


def parse_bids_count(raw: str | int | None) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, int):
        return raw

    text = _clean_text(str(raw))
    if not text:
        return None

    less_match = _LESS_THAN_BIDS_RE.search(text)
    if less_match:
        return max(0, int(less_match.group(1)) - 1)

    digit_match = _DIGITS_RE.search(text)
    if digit_match:
        return int(digit_match.group(1))
    return None


def _parse_title_and_url(raw_title: str, slug: str) -> tuple[str, str]:
    fallback_url = f"{WORKANA_BASE_URL}/job/{slug}" if slug else WORKANA_BASE_URL
    if not raw_title:
        return (slug, fallback_url)

    snippet = BeautifulSoup(raw_title, "html.parser")
    anchor = snippet.find("a")
    href = anchor.get("href") if anchor else None
    url = urljoin(WORKANA_BASE_URL, str(href)) if href and href != "#" else fallback_url

    span = snippet.find("span", attrs={"title": True})
    if span and span.get("title"):
        title = _clean_text(str(span["title"]))
    elif anchor:
        title = _clean_text(anchor.get_text(" ", strip=True))
    else:
        title = _clean_text(snippet.get_text(" ", strip=True))

    return (title or slug, url)


def _parse_description(raw_description: str) -> str:
    if not raw_description:
        return ""
    snippet = BeautifulSoup(raw_description, "html.parser")
    for br in snippet.find_all("br"):
        br.replace_with("\n")
    text = snippet.get_text(" ", strip=True)
    text = _ZERO_WIDTH_RE.sub("", html.unescape(text))
    trimmed = _FOOTER_META_RE.sub("", text).strip()
    return _WHITESPACE_RE.sub(" ", trimmed or text).strip()


def _parse_country(raw_country: str) -> str:
    if not raw_country:
        return ""
    snippet = BeautifulSoup(raw_country, "html.parser")
    country_span = snippet.find(class_="country-name")
    if country_span:
        return _clean_text(country_span.get_text(" ", strip=True))
    img = snippet.find("img", attrs={"title": True})
    if img and img.get("title"):
        return _clean_text(str(img["title"]))
    return _clean_text(snippet.get_text(" ", strip=True))


def _parse_skills(raw_skills: Any) -> tuple[str, ...]:
    if not isinstance(raw_skills, list):
        return ()
    skills: list[str] = []
    seen: set[str] = set()
    for entry in raw_skills:
        if isinstance(entry, dict):
            label = _clean_text(str(entry.get("anchorText") or entry.get("name") or ""))
        else:
            label = _clean_text(str(entry))
        if label and label.lower() not in seen:
            seen.add(label.lower())
            skills.append(label)
    return tuple(skills)


def detect_language(title: str, description: str, explicit_lang: str | None = None) -> str:
    if explicit_lang:
        code = _clean_text(explicit_lang).upper()
        if code:
            return code

    words = re.findall(r"[a-zA-ZáéíóúñãõçÁÉÍÓÚÑÃÕÇ]+", f"{title} {description}".lower())
    if not words:
        return ""

    es_score = sum(1 for w in words if w in _ES_STOPWORDS)
    en_score = sum(1 for w in words if w in _EN_STOPWORDS)
    pt_score = sum(1 for w in words if w in _PT_STOPWORDS)

    scores = sorted(
        (("ES", es_score), ("EN", en_score), ("PT", pt_score)),
        key=lambda item: item[1],
        reverse=True,
    )
    best_lang, best_score = scores[0]
    second_score = scores[1][1]
    if best_score >= 2 and best_score > second_score:
        return best_lang
    return ""


def _parse_client_rating(raw_rating: Any) -> float | None:
    value: Any = raw_rating.get("value") if isinstance(raw_rating, dict) else raw_rating
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        parsed = float(value)
        return parsed if parsed > 0 else None
    text = _clean_text(str(value)).replace(",", ".")
    if not text:
        return None
    try:
        parsed = float(text)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _parse_vue_results(payload: dict[str, Any], search_name: str) -> list[Job]:
    raw_results = payload.get("results")
    if not isinstance(raw_results, list):
        raise ParseError("Workana :results-initials JSON missing 'results' list.")

    jobs: list[Job] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        slug = _clean_text(str(item.get("slug") or ""))
        title, url = _parse_title_and_url(str(item.get("title") or ""), slug)
        if not slug:
            slug_match = re.search(r"/job/([^/?#]+)", url)
            slug = slug_match.group(1) if slug_match else title.lower().replace(" ", "-")
        if not slug:
            continue

        raw_bids = _clean_text(str(item.get("totalBids") or ""))
        bids_count = parse_bids_count(raw_bids)
        budget = _clean_text(str(item.get("budget") or "No especificado"))
        description = _parse_description(str(item.get("description") or ""))
        skills = _parse_skills(item.get("skills"))
        country = _parse_country(str(item.get("country") or ""))
        posted_date = _clean_text(
            str(item.get("postedDate") or item.get("publishedDate") or "")
        )
        language = detect_language(
            title,
            description,
            explicit_lang=item.get("language") if isinstance(item.get("language"), str) else None,
        )

        jobs.append(
            Job(
                slug=slug,
                url=url,
                title=title,
                budget=budget,
                bids_count=bids_count,
                bids_raw=raw_bids,
                has_verified_payment=bool(item.get("hasVerifiedPaymentMethod", False)),
                is_hourly=bool(item.get("isHourly", False)),
                skills=skills,
                description=description,
                posted_date=posted_date,
                country=country,
                language=language,
                author_name=_clean_text(str(item.get("authorName") or "")),
                client_rating=_parse_client_rating(item.get("rating")),
                is_urgent=bool(item.get("isUrgent", False)),
                is_featured=bool(item.get("isSearchFeatured", False)),
                search_name=search_name,
            )
        )
    return jobs


def _parse_ssr_fallback(soup: BeautifulSoup, search_name: str) -> list[Job] | None:
    cards = soup.select(".project-item, article.project")
    if not cards:
        return None

    jobs: list[Job] = []
    for card in cards:
        anchor = card.select_one("h2 a[href*='/job/'], .project-title a[href*='/job/'], a[href*='/job/']")
        if not anchor or not anchor.get("href"):
            continue
        href = str(anchor["href"])
        url = urljoin(WORKANA_BASE_URL, href)
        slug_match = re.search(r"/job/([^/?#]+)", url)
        slug = slug_match.group(1) if slug_match else ""
        if not slug:
            continue

        span = anchor.find("span", attrs={"title": True})
        title = _clean_text(
            str(span["title"]) if span and span.get("title") else anchor.get_text(" ", strip=True)
        )
        budget_el = card.select_one(".values, .budget")
        bids_el = card.select_one(".bids")
        desc_el = card.select_one(".project-details, .html-desc")
        country_el = card.select_one(".country-name")
        date_el = card.select_one(".date")
        skills = tuple(
            _clean_text(el.get_text(" ", strip=True))
            for el in card.select(".skills .skill, .skills a")
            if _clean_text(el.get_text(" ", strip=True))
        )

        bids_raw = _clean_text(bids_el.get_text(" ", strip=True)) if bids_el else ""
        description = _parse_description(str(desc_el)) if desc_el else ""
        verified = bool(card.select_one(".payment-verified, .verified-payment"))

        jobs.append(
            Job(
                slug=slug,
                url=url,
                title=title,
                budget=_clean_text(budget_el.get_text(" ", strip=True)) if budget_el else "No especificado",
                bids_count=parse_bids_count(bids_raw),
                bids_raw=bids_raw,
                has_verified_payment=verified,
                is_hourly=False,
                skills=skills,
                description=description,
                posted_date=_clean_text(date_el.get_text(" ", strip=True)) if date_el else "",
                country=_clean_text(country_el.get_text(" ", strip=True)) if country_el else "",
                language=detect_language(title, description),
                search_name=search_name,
            )
        )
    return jobs


def parse_workana_jobs_html(html_text: str, search_name: str = "") -> list[Job]:
    """Deterministically parse Workana public search HTML into Job objects."""
    soup = BeautifulSoup(html_text, "html.parser")
    search_tag = soup.find("search")
    if search_tag is not None:
        raw_initials = search_tag.get(":results-initials") or search_tag.get("results-initials")
        if raw_initials:
            try:
                payload = json.loads(html.unescape(str(raw_initials)))
            except json.JSONDecodeError as exc:
                raise ParseError(f"Failed to decode Workana :results-initials JSON: {exc}") from exc
            if not isinstance(payload, dict):
                raise ParseError("Workana :results-initials payload is not a JSON object.")
            return _parse_vue_results(payload, search_name=search_name)

    fallback_jobs = _parse_ssr_fallback(soup, search_name=search_name)
    if fallback_jobs is not None:
        return fallback_jobs

    raise ParseError(
        "Could not find Workana <search :results-initials> component or SSR project cards."
    )
