from __future__ import annotations

import re
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup

from ..models import Job
from ..parser import detect_language
from .common import (
    clean_text,
    extract_url_slug,
    format_timestamp,
    normalize_location_restrictions,
)

LINKEDIN_GUEST_SEARCH_BASE = (
    "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
)

_URN_ID_RE = re.compile(r"urn:li:jobPosting:(\d+)", re.IGNORECASE)
_VIEW_ID_RE = re.compile(r"(?:/jobs/view/(?:[^/?#]*-)?|currentJobId=)(\d{5,})")

_MODALITY_TO_FWT: dict[str, str] = {
    "onsite": "1",
    "on-site": "1",
    "presencial": "1",
    "remote": "2",
    "remoto": "2",
    "hybrid": "3",
    "hibrido": "3",
    "híbrido": "3",
    "remote_hybrid": "2,3",
}

_FWT_LABELS: dict[str, tuple[str, bool]] = {
    "1": ("On-site", False),
    "2": ("Remote", True),
    "3": ("Hybrid", False),
    "2,3": ("Remote / Hybrid", True),
    "3,2": ("Remote / Hybrid", True),
}


def build_linkedin_search_url(
    *,
    keywords: str = "",
    location: str = "",
    modality: str = "remote",
    time_range: str = "r86400",
    start: int = 0,
) -> str:
    params: dict[str, str] = {}
    if keywords.strip():
        params["keywords"] = keywords.strip()
    if location.strip():
        params["location"] = location.strip()
    f_wt = _MODALITY_TO_FWT.get(modality.strip().lower(), "")
    if f_wt:
        params["f_WT"] = f_wt
    if time_range.strip():
        params["f_TPR"] = time_range.strip()
    params["start"] = str(max(0, int(start)))
    return f"{LINKEDIN_GUEST_SEARCH_BASE}?{urlencode(params)}"


def _canonical_linkedin_url(raw_url: str) -> str:
    cleaned = clean_text(raw_url)
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if not parsed.scheme:
        cleaned = f"https://www.linkedin.com{cleaned}"
        parsed = urlparse(cleaned)
    return urlunparse(parsed._replace(query="", fragment=""))


def _extract_job_id(card: object, url: str) -> str:
    urn = card.get("data-entity-urn") if hasattr(card, "get") else None
    if urn:
        match = _URN_ID_RE.search(str(urn))
        if match:
            return match.group(1)
    if url:
        match = _VIEW_ID_RE.search(url)
        if match:
            return match.group(1)
    return ""


def _infer_modality(
    title: str,
    location: str,
    search_url: str,
) -> tuple[str, bool]:
    combined = f"{title} {location}".lower()
    if re.search(r"\b(?:remote|remoto|teletrabajo)\b", combined):
        return ("Remote", True)
    if re.search(r"\b(?:hybrid|h[íi]brido)\b", combined):
        return ("Hybrid", False)
    if re.search(r"\b(?:on-?site|presencial)\b", combined):
        return ("On-site", False)

    if search_url:
        qs = parse_qs(urlparse(search_url).query)
        f_wt_vals = qs.get("f_WT")
        if f_wt_vals:
            raw_fwt = ",".join(
                sorted(
                    {
                        part.strip()
                        for val in f_wt_vals
                        for part in val.split(",")
                        if part.strip()
                    }
                )
            )
            if raw_fwt in _FWT_LABELS:
                return _FWT_LABELS[raw_fwt]

    return ("", False)


def parse_linkedin_payload(
    raw_text: str,
    search_name: str = "",
    *,
    search_url: str = "",
) -> list[Job]:
    if not raw_text or not raw_text.strip():
        return []

    soup = BeautifulSoup(raw_text, "html.parser")
    cards = soup.select("div.base-card, div.job-search-card, li > div[data-entity-urn]")
    if not cards:
        cards = soup.select("li")

    jobs: list[Job] = []
    seen_slugs: set[str] = set()

    for card in cards:
        title_el = card.select_one(
            "h3.base-search-card__title, .job-search-card__title, h3"
        )
        title = clean_text(title_el.get_text(" ", strip=True)) if title_el else ""
        if not title:
            continue

        link_el = card.select_one(
            "a.base-card__full-link, a.base-search-card__full-link, a[href*='/jobs/view/']"
        )
        raw_href = str(link_el.get("href") or "") if link_el else ""
        url = _canonical_linkedin_url(raw_href)
        if not url:
            continue

        job_id = _extract_job_id(card, raw_href or url)
        slug_suffix = job_id or extract_url_slug(url, fallback=title)
        slug = f"linkedin:{slug_suffix}"
        if slug in seen_slugs:
            continue
        seen_slugs.add(slug)

        company_el = card.select_one(
            "h4.base-search-card__subtitle, .base-search-card__subtitle a, h4"
        )
        company = clean_text(company_el.get_text(" ", strip=True)) if company_el else ""

        loc_el = card.select_one("span.job-search-card__location")
        location = clean_text(loc_el.get_text(" ", strip=True)) if loc_el else ""

        salary_el = card.select_one("span.job-search-card__salary-info")
        budget = (
            clean_text(salary_el.get_text(" ", strip=True))
            if salary_el
            else "No especificado"
        )

        time_el = card.select_one(
            "time.job-search-card__listdate, time.job-search-card__listdate--new, time"
        )
        posted_raw = ""
        if time_el is not None:
            posted_raw = clean_text(str(time_el.get("datetime") or "")) or clean_text(
                time_el.get_text(" ", strip=True)
            )
        posted_date = format_timestamp(posted_raw) if posted_raw else ""

        benefits_el = card.select_one(
            ".result-benefits__text, .job-posting-benefits__text"
        )
        benefits_text = (
            clean_text(benefits_el.get_text(" ", strip=True)) if benefits_el else ""
        )

        employment_type, is_remote = _infer_modality(title, location, search_url)

        loc_restrictions = (
            normalize_location_restrictions([location]) if location else ()
        )
        country = location or ("Remote" if is_remote else "")

        desc_parts = [part for part in (company, location, benefits_text) if part]
        description = " · ".join(desc_parts)

        language = detect_language(title, description)

        jobs.append(
            Job(
                slug=slug,
                url=url,
                title=title,
                budget=budget,
                bids_count=None,
                bids_raw="",
                has_verified_payment=False,
                is_hourly=False,
                skills=(),
                description=description,
                posted_date=posted_date,
                country=country,
                language=language,
                author_name=company,
                search_name=search_name,
                source="linkedin",
                company=company,
                employment_type=employment_type,
                location_restrictions=loc_restrictions,
                is_remote=is_remote,
            )
        )

    return jobs
