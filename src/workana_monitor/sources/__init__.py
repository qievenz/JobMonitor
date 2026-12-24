from __future__ import annotations

from typing import Callable
from urllib.parse import urlparse

from ..models import Job, ParseError
from ..parser import parse_workana_jobs_html
from .getonboard import parse_getonboard_payload
from .himalayas import parse_himalayas_payload
from .linkedin import parse_linkedin_payload
from .remoteok import parse_remoteok_payload
from .weworkremotely import parse_weworkremotely_payload

SourceParser = Callable[[str, str], list[Job]]

SOURCE_DISPLAY_NAMES: dict[str, str] = {
    "workana": "Workana",
    "himalayas": "Himalayas",
    "remoteok": "Remote OK",
    "weworkremotely": "We Work Remotely",
    "getonboard": "Get on Board",
    "linkedin": "LinkedIn",
}

SOURCE_ACCEPT_HEADERS: dict[str, str] = {
    "workana": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "himalayas": "application/json, application/rss+xml, application/xml;q=0.9, */*;q=0.8",
    "remoteok": "application/json, */*;q=0.8",
    "weworkremotely": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    "getonboard": "application/json, */*;q=0.8",
    "linkedin": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_SOURCE_PARSERS: dict[str, SourceParser] = {
    "workana": parse_workana_jobs_html,
    "himalayas": parse_himalayas_payload,
    "remoteok": parse_remoteok_payload,
    "weworkremotely": parse_weworkremotely_payload,
    "getonboard": parse_getonboard_payload,
    "linkedin": parse_linkedin_payload,
}

SUPPORTED_SOURCES: frozenset[str] = frozenset(_SOURCE_PARSERS.keys())

_HOST_SOURCE_MAP: tuple[tuple[str, str], ...] = (
    ("workana.com", "workana"),
    ("himalayas.app", "himalayas"),
    ("remoteok.com", "remoteok"),
    ("remoteok.io", "remoteok"),
    ("weworkremotely.com", "weworkremotely"),
    ("getonbrd.com", "getonboard"),
    ("linkedin.com", "linkedin"),
)


def normalize_source_name(source: str | None) -> str:
    cleaned = (source or "").strip().lower().replace(" ", "").replace("-", "").replace("_", "")
    aliases = {
        "workana": "workana",
        "himalayas": "himalayas",
        "remoteok": "remoteok",
        "weworkremotely": "weworkremotely",
        "wwr": "weworkremotely",
        "getonboard": "getonboard",
        "getonbrd": "getonboard",
        "linkedin": "linkedin",
    }
    return aliases.get(cleaned, cleaned)


def infer_source_from_url(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for suffix, source in _HOST_SOURCE_MAP:
        if host == suffix or host.endswith(f".{suffix}"):
            return source
    return "workana"


def display_source_name(source: str) -> str:
    return SOURCE_DISPLAY_NAMES.get(source, source.title() if source else "Job Monitor")


def accept_header_for_source(source: str) -> str:
    return SOURCE_ACCEPT_HEADERS.get(
        source,
        "application/json, application/rss+xml, text/html;q=0.9, */*;q=0.8",
    )


def parse_source_payload(
    source: str,
    payload: str,
    *,
    search_name: str = "",
    search_url: str = "",
) -> list[Job]:
    if source == "linkedin":
        return parse_linkedin_payload(payload, search_name, search_url=search_url)
    parser = _SOURCE_PARSERS.get(source)
    if parser is None:
        raise ParseError(f"Unsupported job source: {source!r}")
    return parser(payload, search_name)
