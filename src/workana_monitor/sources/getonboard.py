from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from ..models import Job, ParseError
from ..parser import detect_language
from .common import (
    clean_text,
    format_salary_range,
    format_timestamp,
    normalize_location_restrictions,
    strip_html,
)

GETONBOARD_JOB_BASE = "https://www.getonbrd.com/jobs/"

_GETONBOARD_REQUIRED_EXPANDS = (
    "company",
    "tags",
    "location_tenants",
    "location_regions",
    "location_cities",
)


def ensure_getonboard_expand_params(url: str) -> str:
    """Ensure Get on Board API v0 URLs expand location relationships so remote_local limits are visible."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if "getonbrd.com" not in host or "/api/v0/" not in parsed.path:
        return url

    pairs = parse_qsl(parsed.query, keep_blank_values=True)
    expand_items: list[str] = []
    seen: set[str] = set()
    new_pairs: list[tuple[str, str]] = []

    for key, val in pairs:
        if key == "expand":
            raw_list: list[Any]
            try:
                loaded = json.loads(val)
                raw_list = loaded if isinstance(loaded, list) else []
            except json.JSONDecodeError:
                raw_list = [part.strip() for part in val.strip("[]").split(",") if part.strip()]
            for item in raw_list:
                name = str(item).strip().strip('"\'')
                if name and name not in seen:
                    seen.add(name)
                    expand_items.append(name)
        else:
            new_pairs.append((key, val))

    for required in _GETONBOARD_REQUIRED_EXPANDS:
        if required not in seen:
            seen.add(required)
            expand_items.append(required)

    new_pairs.append(("expand", json.dumps(expand_items, separators=(",", ":"))))
    return urlunparse(parsed._replace(query=urlencode(new_pairs)))


def _extract_location_rel_names(attrs: dict[str, Any], rel_key: str) -> list[str]:
    rel = attrs.get(rel_key)
    if not isinstance(rel, dict) or not isinstance(rel.get("data"), list):
        return []
    names: list[str] = []
    for entry in rel["data"]:
        if not isinstance(entry, dict):
            continue
        entry_attrs = entry.get("attributes")
        if isinstance(entry_attrs, dict) and entry_attrs.get("name"):
            name = clean_text(entry_attrs["name"])
            if name:
                names.append(name)
    return names

_MODALITY_LABELS = {
    "fully_remote": "Fully Remote",
    "remote_local": "Remote (Local)",
    "hybrid": "Hybrid",
    "temporarily_remote": "Temporarily Remote",
    "no_remote": "Presencial",
}


def _extract_company_name(attrs: dict[str, Any]) -> str:
    company_rel = attrs.get("company")
    if not isinstance(company_rel, dict):
        return ""
    data = company_rel.get("data")
    if not isinstance(data, dict):
        return ""
    comp_attrs = data.get("attributes")
    if isinstance(comp_attrs, dict) and comp_attrs.get("name"):
        return clean_text(comp_attrs["name"])
    return ""


def _extract_tags(attrs: dict[str, Any]) -> tuple[str, ...]:
    skills: list[str] = []
    seen: set[str] = set()
    tags_rel = attrs.get("tags")
    if isinstance(tags_rel, dict) and isinstance(tags_rel.get("data"), list):
        for entry in tags_rel["data"]:
            if not isinstance(entry, dict):
                continue
            tag_attrs = entry.get("attributes")
            if isinstance(tag_attrs, dict) and tag_attrs.get("name"):
                name = clean_text(tag_attrs["name"])
                if name and name.lower() not in seen:
                    seen.add(name.lower())
                    skills.append(name)

    category = clean_text(attrs.get("category_name"))
    if category and category.lower() not in seen:
        skills.append(category)
    return tuple(skills)


def parse_getonboard_payload(raw_text: str, search_name: str = "") -> list[Job]:
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"Failed to decode Get on Board JSON: {exc}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ParseError("Get on Board JSON payload missing 'data' list.")

    jobs: list[Job] = []
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        item_id = clean_text(str(item.get("id") or ""))
        attrs = item.get("attributes")
        if not item_id or not isinstance(attrs, dict):
            continue

        title = clean_text(attrs.get("title"))
        if not title:
            continue

        links = item.get("links") if isinstance(item.get("links"), dict) else {}
        url = clean_text(links.get("public_url")) or f"{GETONBOARD_JOB_BASE}{item_id}"
        slug = f"getonboard:{item_id}"
        company = _extract_company_name(attrs)
        skills = _extract_tags(attrs)

        desc_parts = [
            strip_html(attrs.get(field))
            for field in ("projects", "description", "functions", "desirable", "benefits")
        ]
        description = " ".join(part for part in desc_parts if part)

        is_remote = bool(attrs.get("remote", False))
        raw_modality = clean_text(attrs.get("remote_modality")).lower()
        employment_type = _MODALITY_LABELS.get(raw_modality, raw_modality.replace("_", " ").title())

        raw_zone = clean_text(attrs.get("remote_zone"))
        raw_countries = (
            [clean_text(c) for c in attrs.get("countries", []) if clean_text(c)]
            if isinstance(attrs.get("countries"), list)
            else []
        )
        specific_countries = [
            c for c in raw_countries if c.lower() not in {"remote", "remoto"}
        ]

        region_names = _extract_location_rel_names(attrs, "location_regions")
        tenant_names = _extract_location_rel_names(attrs, "location_tenants")
        city_names = _extract_location_rel_names(attrs, "location_cities")
        expanded_locations = region_names + tenant_names + city_names

        zone_restrictions = (
            normalize_location_restrictions([raw_zone]) if raw_zone else ()
        )
        if zone_restrictions:
            if raw_modality == "remote_local" and expanded_locations:
                loc_restrictions = normalize_location_restrictions(
                    list(zone_restrictions) + expanded_locations
                )
            else:
                loc_restrictions = zone_restrictions
        elif expanded_locations:
            loc_restrictions = normalize_location_restrictions(expanded_locations)
        elif specific_countries and (raw_modality != "fully_remote" or not is_remote):
            loc_restrictions = normalize_location_restrictions(specific_countries)
        elif raw_modality == "remote_local":
            loc_restrictions = ("Local Remote (restricted)",)
        else:
            loc_restrictions = ()

        if loc_restrictions:
            country = ", ".join(loc_restrictions[:3])
        elif is_remote:
            country = "Remote"
        elif specific_countries:
            country = ", ".join(specific_countries[:3])
        else:
            country = ""

        budget = format_salary_range(
            attrs.get("min_salary"),
            attrs.get("max_salary"),
            currency="USD",
            period="mes",
        )
        posted_date = format_timestamp(attrs.get("published_at"))

        raw_lang = clean_text(attrs.get("lang")).lower()
        explicit_lang = raw_lang if raw_lang in {"es", "en", "pt"} else None
        language = detect_language(title, description, explicit_lang=explicit_lang)

        apps_count = attrs.get("applications_count")
        bids_raw = f"{apps_count} postulaciones" if isinstance(apps_count, int) else ""

        jobs.append(
            Job(
                slug=slug,
                url=url,
                title=title,
                budget=budget,
                bids_count=None,
                bids_raw=bids_raw,
                has_verified_payment=False,
                is_hourly=False,
                skills=skills,
                description=description,
                posted_date=posted_date,
                country=country,
                language=language,
                author_name=company,
                search_name=search_name,
                source="getonboard",
                company=company,
                employment_type=employment_type,
                location_restrictions=loc_restrictions,
                is_remote=is_remote,
            )
        )
    return jobs
