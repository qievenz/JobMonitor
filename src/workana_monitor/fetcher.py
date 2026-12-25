from __future__ import annotations

import logging

import httpx

from .models import FetchBlockedError, FetchNetworkError
from .parser import detect_challenge_page

logger = logging.getLogger(__name__)

_BLOCK_STATUS_CODES = frozenset({403, 429, 999})


class WorkanaFetcher:
    """Public read-only HTTP client for Workana job search pages."""

    def __init__(
        self,
        *,
        user_agent: str,
        accept_language: str = "es-ES,es;q=0.9,en;q=0.8",
        timeout_seconds: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=True,
            headers={
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": accept_language,
                "Cache-Control": "no-cache",
            },
            transport=transport,
        )

    def set_timeout(self, timeout_seconds: float) -> None:
        self._client.timeout = httpx.Timeout(max(1.0, float(timeout_seconds)))

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> WorkanaFetcher:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def fetch_html(self, url: str) -> str:
        return self.fetch(url, source="workana")

    def fetch(
        self,
        url: str,
        *,
        accept: str | None = None,
        source: str = "",
    ) -> str:
        headers = {"Accept": accept} if accept else None
        try:
            response = self._client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise FetchNetworkError(url=url, reason=str(exc), source=source) from exc

        status = response.status_code
        cf_mitigated = response.headers.get("cf-mitigated", "").lower()
        source_label = source or "remote source"

        if status in _BLOCK_STATUS_CODES:
            raise FetchBlockedError(
                url=url,
                status_code=status,
                reason=f"HTTP {status} received from {source_label}/CDN",
                source=source,
            )

        final_url = str(response.url)
        if source == "linkedin" and any(
            marker in final_url.lower() for marker in ("/authwall", "/login", "/checkpoint")
        ):
            raise FetchBlockedError(
                url=url,
                status_code=status,
                reason=f"LinkedIn authwall redirect ({final_url})",
                source=source,
            )

        if cf_mitigated == "challenge":
            raise FetchBlockedError(
                url=url,
                status_code=status,
                reason="Cloudflare challenge header (cf-mitigated: challenge)",
                source=source,
            )

        body = response.text
        content_type = response.headers.get("content-type", "").lower()
        body_prefix = body.lstrip()[:32].lower()
        looks_like_html = (
            "html" in content_type
            or body_prefix.startswith(("<!doctype html", "<html"))
        )
        if looks_like_html:
            challenge_reason = detect_challenge_page(body)
            if challenge_reason is not None:
                raise FetchBlockedError(
                    url=url,
                    status_code=status,
                    reason=challenge_reason,
                    source=source,
                )

        if status >= 400:
            raise FetchNetworkError(
                url=url,
                status_code=status,
                reason=f"Unexpected HTTP {status}",
                source=source,
            )

        return body


def compute_backoff_seconds(
    consecutive_blocks: int,
    *,
    base_seconds: int = 60,
    max_seconds: int = 3600,
) -> int:
    if consecutive_blocks <= 0:
        return 0
    delay = base_seconds * (2 ** (consecutive_blocks - 1))
    return min(int(delay), max_seconds)
