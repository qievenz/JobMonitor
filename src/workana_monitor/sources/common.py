from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

from bs4 import BeautifulSoup

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_WHITESPACE_RE = re.compile(r"\s+")
_LOCATION_SPLIT_RE = re.compile(r"[,;/|]+")

_TRUE_WORLDWIDE_ALIASES = frozenset(
    {
        "worldwide",
        "anywhere",
        "anywhere in the world",
        "global",
        "todo el mundo",
        "cualquier lugar",
        "all",
        "everywhere",
    }
)

_REMOTE_ONLY_TOKENS = frozenset(
    {
        "remote",
        "remoto",
        "100% remote",
        "100% remoto",
        "home office",
        "teletrabajo",
        "fully remote",
    }
)


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    cleaned = _ZERO_WIDTH_RE.sub("", html.unescape(str(value)))
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def strip_html(raw_html: str | None) -> str:
    if not raw_html:
        return ""
    unescaped = html.unescape(str(raw_html))
    if "<" not in unescaped and ">" not in unescaped:
        return clean_text(unescaped)
    soup = BeautifulSoup(unescaped, "html.parser")
    for br in soup.find_all(["br", "p", "li"]):
        br.append(" ")
    return clean_text(soup.get_text(" ", strip=True))


def format_timestamp(value: int | float | str | None) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, (int, float)):
        try:
            dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
            return dt.strftime("%Y-%m-%d %H:%M UTC")
        except (OSError, OverflowError, ValueError):
            return str(value)

    text = clean_text(str(value))
    if not text:
        return ""
    try:
        iso_dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if iso_dt.tzinfo is not None:
            iso_dt = iso_dt.astimezone(timezone.utc)
        return iso_dt.strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        pass

    try:
        rfc_dt = parsedate_to_datetime(text)
        if rfc_dt.tzinfo is not None:
            rfc_dt = rfc_dt.astimezone(timezone.utc)
        return rfc_dt.strftime("%Y-%m-%d %H:%M UTC")
    except (TypeError, ValueError):
        return text


def format_salary_range(
    min_sal: int | float | None,
    max_sal: int | float | None,
    *,
    currency: str | None = "USD",
    period: str | None = None,
) -> str:
    lo = int(min_sal) if isinstance(min_sal, (int, float)) and min_sal > 0 else None
    hi = int(max_sal) if isinstance(max_sal, (int, float)) and max_sal > 0 else None
    if lo is None and hi is None:
        return "No especificado"

    cur = clean_text(currency or "USD").upper() or "USD"
    if lo is not None and hi is not None and lo != hi:
        amount = f"{cur} {lo:,} - {hi:,}"
    else:
        val = lo if lo is not None else hi
        amount = f"{cur} {val:,}"

    period_clean = clean_text(period or "")
    if period_clean:
        return f"{amount} / {period_clean}"
    return amount


def normalize_location_restrictions(values: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in values:
        for part in _LOCATION_SPLIT_RE.split(clean_text(raw)):
            item = part.strip()
            if not item:
                continue
            low = item.lower()
            if low in _TRUE_WORLDWIDE_ALIASES:
                return ()
            if low in _REMOTE_ONLY_TOKENS:
                continue
            if low not in seen:
                seen.add(low)
                normalized.append(item)
    return tuple(normalized)


def extract_url_slug(url: str, fallback: str = "") -> str:
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    if path:
        segments = [seg for seg in path.split("/") if seg]
        if segments:
            return segments[-1]
    return re.sub(r"[^a-z0-9]+", "-", fallback.lower()).strip("-")
