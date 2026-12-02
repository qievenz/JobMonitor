from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from typing import Any

from ..models import Job, ParseError
from ..parser import detect_language
from .common import (
    clean_text,
    extract_url_slug,
    format_salary_range,
    format_timestamp,
    normalize_location_restrictions,
    strip_html,
)

_NS = {
    "himalayas": "https://himalayas.app/ns/jobs",
    "content": "http://purl.org/rss/1.0/modules/content/",
}


def _dedupe_skills(items: list[str]) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in items:
        label = clean_text(raw).replace("-", " ")
        label = clean_text(label)
        if label and label.lower() not in seen:
            seen.add(label.lower())
            result.append(label)
    return tuple(result)


def _parse_json(raw_text: str, search_name: str) -> list[Job]:
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"Failed to decode Himalayas JSON: {exc}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ParseError("Himalayas JSON payload missing 'jobs' list.")

    jobs: list[Job] = []
    for item in payload["jobs"]:
        if not isinstance(item, dict):
            continue
        title = clean_text(item.get("title"))
        if not title:
            continue

        guid = clean_text(item.get("guid"))
        app_link = clean_text(item.get("applicationLink"))
        url = guid or app_link
        if not url:
            continue

        company = clean_text(item.get("companyName"))
        company_slug = clean_text(item.get("companySlug"))
        tail = extract_url_slug(url, fallback=title)
        stable_id = f"{company_slug}/{tail}" if company_slug and tail else (tail or url)
        slug = f"himalayas:{stable_id}"

        excerpt = strip_html(item.get("excerpt"))
        desc_body = strip_html(item.get("description"))
        if excerpt and excerpt.lower() not in desc_body.lower():
            description = f"{excerpt} {desc_body}".strip()
        else:
            description = desc_body or excerpt

        raw_cats = item.get("categories") if isinstance(item.get("categories"), list) else []
        raw_seniority = item.get("seniority") if isinstance(item.get("seniority"), list) else []
        skills = _dedupe_skills([str(c) for c in raw_cats] + [str(s) for s in raw_seniority])

        raw_locs = (
            [str(loc) for loc in item.get("locationRestrictions", [])]
            if isinstance(item.get("locationRestrictions"), list)
            else []
        )
        loc_restrictions = normalize_location_restrictions(raw_locs)
        country = ", ".join(loc_restrictions[:3]) if loc_restrictions else "Worldwide"

        salary_period = clean_text(item.get("salaryPeriod"))
        budget = format_salary_range(
            item.get("minSalary"),
            item.get("maxSalary"),
            currency=item.get("currency") or "USD",
            period=salary_period or None,
        )
        employment_type = clean_text(item.get("employmentType"))
        posted_date = format_timestamp(item.get("pubDate"))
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
                is_hourly=salary_period.lower() == "hourly",
                skills=skills,
                description=description,
                posted_date=posted_date,
                country=country,
                language=language,
                author_name=company,
                search_name=search_name,
                source="himalayas",
                company=company,
                employment_type=employment_type,
                location_restrictions=loc_restrictions,
                is_remote=True,
            )
        )
    return jobs


def _parse_rss(raw_text: str, search_name: str) -> list[Job]:
    try:
        root = ET.fromstring(raw_text)
    except ET.ParseError as exc:
        raise ParseError(f"Failed to parse Himalayas RSS XML: {exc}") from exc

    channel = root.find("channel")
    if channel is None:
        raise ParseError("Himalayas RSS XML missing <channel> element.")

    jobs: list[Job] = []
    for item in channel.findall("item"):
        title = clean_text(item.findtext("title"))
        url = clean_text(item.findtext("link") or item.findtext("guid"))
        if not title or not url:
            continue

        company = clean_text(item.findtext("himalayas:companyName", namespaces=_NS))
        tail = extract_url_slug(url, fallback=title)
        slug = f"himalayas:{tail}"

        categories = [clean_text(c.text) for c in item.findall("category") if c.text]
        skills = _dedupe_skills(categories)

        raw_locs = [
            clean_text(el.text)
            for el in item.findall("himalayas:locationRestriction", namespaces=_NS)
            if el.text
        ]
        loc_restrictions = normalize_location_restrictions(raw_locs)
        country = ", ".join(loc_restrictions[:3]) if loc_restrictions else "Worldwide"

        encoded = item.findtext("content:encoded", namespaces=_NS)
        description = strip_html(encoded or item.findtext("description"))
        posted_date = format_timestamp(item.findtext("pubDate"))
        language = detect_language(title, description)

        jobs.append(
            Job(
                slug=slug,
                url=url,
                title=title,
                budget="No especificado",
                bids_count=None,
                bids_raw="",
                has_verified_payment=False,
                is_hourly=False,
                skills=skills,
                description=description,
                posted_date=posted_date,
                country=country,
                language=language,
                author_name=company,
                search_name=search_name,
                source="himalayas",
                company=company,
                employment_type="",
                location_restrictions=loc_restrictions,
                is_remote=True,
            )
        )
    return jobs


def parse_himalayas_payload(raw_text: str, search_name: str = "") -> list[Job]:
    stripped = raw_text.lstrip()
    if stripped.startswith("{"):
        return _parse_json(raw_text, search_name=search_name)
    if stripped.startswith("<"):
        return _parse_rss(raw_text, search_name=search_name)
    raise ParseError("Himalayas response is neither JSON nor RSS XML.")
