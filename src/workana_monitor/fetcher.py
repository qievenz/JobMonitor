from __future__ import annotations

import logging

import httpx

from .models import FetchBlockedError, FetchNetworkError
from .parser import detect_challenge_page

logger = logging.getLogger(__name__)

_BLOCK_STATUS_CODES = frozenset({403, 429})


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

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> WorkanaFetcher:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def fetch_html(self, url: str) -> str:
        try:
            response = self._client.get(url)
        except httpx.HTTPError as exc:
            raise FetchNetworkError(url=url, reason=str(exc)) from exc

        status = response.status_code
        cf_mitigated = response.headers.get("cf-mitigated", "").lower()

        if status in _BLOCK_STATUS_CODES:
            raise FetchBlockedError(
                url=url,
                status_code=status,
                reason=f"HTTP {status} received from Workana/CDN",
            )

        if cf_mitigated == "challenge":
            raise FetchBlockedError(
                url=url,
                status_code=status,
                reason="Cloudflare challenge header (cf-mitigated: challenge)",
            )

        body = response.text
        challenge_reason = detect_challenge_page(body)
        if challenge_reason is not None:
            raise FetchBlockedError(
                url=url,
                status_code=status,
                reason=challenge_reason,
            )

        if status >= 400:
            raise FetchNetworkError(
                url=url,
                status_code=status,
                reason=f"Unexpected HTTP {status}",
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
