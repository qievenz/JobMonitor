from __future__ import annotations

import xml.etree.ElementTree as ET

from ..models import Job, ParseError
from ..parser import detect_language
from .common import (
    clean_text,
    extract_url_slug,
    format_timestamp,
    normalize_location_restrictions,
    strip_html,
)


def _split_company_and_title(raw_title: str) -> tuple[str, str]:
    cleaned = clean_text(raw_title)
    if ": " in cleaned:
        company, title = cleaned.split(": ", 1)
        if company.strip() and title.strip():
            return company.strip(), title.strip()
    return "", cleaned


def parse_weworkremotely_payload(raw_text: str, search_name: str = "") -> list[Job]:
    try:
        root = ET.fromstring(raw_text)
    except ET.ParseError as exc:
        raise ParseError(f"Failed to parse We Work Remotely RSS XML: {exc}") from exc

    channel = root.find("channel")
    if channel is None:
        raise ParseError("We Work Remotely RSS XML missing <channel> element.")

    jobs: list[Job] = []
    for item in channel.findall("item"):
        raw_title = item.findtext("title") or ""
        url = clean_text(item.findtext("link") or item.findtext("guid"))
        if not raw_title.strip() or not url:
            continue

        company, title = _split_company_and_title(raw_title)
        tail = extract_url_slug(url, fallback=title)
        slug = f"weworkremotely:{tail}"

        region = clean_text(item.findtext("region"))
        loc_restrictions = normalize_location_restrictions([region]) if region else ()
        country = ", ".join(loc_restrictions[:3]) if loc_restrictions else "Worldwide"

        raw_skills = clean_text(item.findtext("skills"))
        category = clean_text(item.findtext("category"))
        skills_list: list[str] = []
        seen: set[str] = set()
        for part in raw_skills.split(","):
            s = part.strip()
            if s and s.lower() not in seen:
                seen.add(s.lower())
                skills_list.append(s)
        if category and category.lower() not in seen:
            skills_list.append(category)

        employment_type = clean_text(item.findtext("type"))
        description = strip_html(item.findtext("description"))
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
                skills=tuple(skills_list),
                description=description,
                posted_date=posted_date,
                country=country,
                language=language,
                author_name=company,
                search_name=search_name,
                source="weworkremotely",
                company=company,
                employment_type=employment_type,
                location_restrictions=loc_restrictions,
                is_remote=True,
            )
        )
    return jobs
