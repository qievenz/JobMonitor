from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Job:
    slug: str
    url: str
    title: str
    budget: str
    bids_count: int | None
    bids_raw: str
    has_verified_payment: bool
    is_hourly: bool
    skills: tuple[str, ...]
    description: str
    posted_date: str
    country: str
    language: str
    author_name: str = ""
    client_rating: float | None = None
    is_urgent: bool = False
    is_featured: bool = False
    search_name: str = ""
    source: str = "workana"
    company: str = ""
    employment_type: str = ""
    location_restrictions: tuple[str, ...] = ()
    is_remote: bool = True


@dataclass(frozen=True, slots=True)
class FilterResult:
    accepted: bool
    matched_include_keywords: tuple[str, ...] = ()
    reject_reason: str | None = None


class MonitorError(Exception):
    """Base exception for monitor failures."""


class FetchBlockedError(MonitorError):
    """Raised when a job source responds with a block, rate limit, or anti-bot challenge."""

    def __init__(
        self,
        url: str,
        reason: str,
        status_code: int | None = None,
        source: str = "",
    ) -> None:
        super().__init__(f"Blocked fetching {url} (status={status_code}): {reason}")
        self.url = url
        self.reason = reason
        self.status_code = status_code
        self.source = source


class FetchNetworkError(MonitorError):
    """Raised on transient HTTP/network failures (timeouts, DNS, 5xx)."""

    def __init__(
        self,
        url: str,
        reason: str,
        status_code: int | None = None,
        source: str = "",
    ) -> None:
        super().__init__(f"Network error fetching {url} (status={status_code}): {reason}")
        self.url = url
        self.reason = reason
        self.status_code = status_code
        self.source = source


class ParseError(MonitorError):
    """Raised when the response payload does not match expected source structures."""
