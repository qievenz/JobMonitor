from __future__ import annotations

import json

from ..models import Job, ParseError
from ..parser import detect_language
from .common import (
    clean_text,
    format_salary_range,
    format_timestamp,
    normalize_location_restrictions,
    strip_html,
)

REMOTEOK_BASE_URL = "https://remoteok.com/remote-jobs/"


def parse_remoteok_payload(raw_text: str, search_name: str = "") -> list[Job]:
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"Failed to decode Remote OK JSON: {exc}") from exc

    if not isinstance(payload, list):
        raise ParseError("Remote OK API payload is not a JSON list.")

    jobs: list[Job] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        # Index 0 is Remote OK's API legal/metadata notice (lacks position & id)
        position = clean_text(item.get("position"))
        job_id = clean_text(str(item.get("id") or ""))
        raw_slug = clean_text(item.get("slug"))
        if not position or (not job_id and not raw_slug):
            continue

        slug = f"remoteok:{job_id or raw_slug}"
        url = clean_text(item.get("url")) or f"{REMOTEOK_BASE_URL}{raw_slug or job_id}"
        company = clean_text(item.get("company"))
        description = strip_html(item.get("description"))

        raw_tags = item.get("tags") if isinstance(item.get("tags"), list) else []
        skills_list: list[str] = []
        seen: set[str] = set()
        for tag in raw_tags:
            label = clean_text(str(tag))
            if label and label.lower() not in seen:
                seen.add(label.lower())
                skills_list.append(label)
        skills = tuple(skills_list)

        lower_tags = {s.lower() for s in skills}
        if "contract" in lower_tags or "freelance" in lower_tags:
            employment_type = "Contract / Freelance"
        else:
            employment_type = ""

        raw_location = clean_text(item.get("location"))
        loc_restrictions = (
            normalize_location_restrictions([raw_location]) if raw_location else ()
        )
        country = ", ".join(loc_restrictions[:3]) if loc_restrictions else "Worldwide"

        budget = format_salary_range(
            item.get("salary_min"),
            item.get("salary_max"),
            currency="USD",
            period="año",
        )
        posted_date = format_timestamp(item.get("date") or item.get("epoch"))
        language = detect_language(position, description)

        jobs.append(
            Job(
                slug=slug,
                url=url,
                title=position,
                budget=budget,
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
                source="remoteok",
                company=company,
                employment_type=employment_type,
                location_restrictions=loc_restrictions,
                is_remote=True,
            )
        )
    return jobs
