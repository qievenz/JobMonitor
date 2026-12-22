from __future__ import annotations

import re

from .config import FilterConfig
from .models import FilterResult, Job


def _build_boundary_pattern(keyword: str) -> re.Pattern[str]:
    escaped = re.escape(keyword)
    left = r"(?<![a-z0-9])" if keyword[0].isalnum() else ""
    right = r"(?![a-z0-9])" if keyword[-1].isalnum() else r"(?![a-z0-9#+])"
    return re.compile(f"{left}{escaped}{right}", re.IGNORECASE)


def _matches_keyword(keyword: str, haystack: str, *, allow_substring: bool) -> bool:
    kw = keyword.strip()
    if not kw:
        return False
    if allow_substring and len(kw) >= 4 and kw[0].isalnum() and kw[-1].isalnum():
        return kw.lower() in haystack.lower()
    return _build_boundary_pattern(kw).search(haystack) is not None


def _matches_location_rule(pattern: str, location: str) -> bool:
    pat = pattern.strip()
    loc = location.strip()
    if not pat or not loc:
        return False
    return _matches_keyword(pat, loc, allow_substring=False)


_NUMBER_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _parse_number_token(token: str) -> float | None:
    if "." in token and "," in token:
        if token.rfind(".") > token.rfind(","):
            normalized = token.replace(",", "")
        else:
            normalized = token.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", token):
        normalized = token.replace(".", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+", token):
        normalized = token.replace(",", "")
    else:
        normalized = token.replace(",", ".")
    try:
        return float(normalized)
    except ValueError:
        return None


def parse_budget_usd_range(budget: str) -> tuple[float | None, float | None]:
    text = (budget or "").strip()
    if not text or not re.search(r"(?:usd|us\$|\$)", text, re.IGNORECASE):
        return (None, None)
    numbers = [
        value
        for tok in _NUMBER_TOKEN_RE.findall(text)
        if (value := _parse_number_token(tok)) is not None
    ]
    if not numbers:
        return (None, None)
    lower = text.lower()
    if len(numbers) == 1:
        val = numbers[0]
        if any(marker in lower for marker in ("menos de", "less than", "hasta", "up to")):
            return (0.0, val)
        if any(marker in lower for marker in ("más de", "mas de", "more than", "over", "+")):
            return (val, None)
        return (val, val)
    return (numbers[0], numbers[-1])


def evaluate_job(job: Job, filters: FilterConfig) -> FilterResult:
    if (
        filters.require_verified_payment
        and job.source == "workana"
        and not job.has_verified_payment
    ):
        return FilterResult(accepted=False, reject_reason="unverified_payment")

    if (
        filters.min_client_rating is not None
        and job.source == "workana"
        and job.client_rating is not None
        and job.client_rating < filters.min_client_rating
    ):
        return FilterResult(
            accepted=False,
            reject_reason=f"client_rating_below_min:{job.client_rating:.2f}<{filters.min_client_rating:.2f}",
        )

    if (
        filters.min_budget_usd is not None
        and job.source == "workana"
        and not job.is_hourly
    ):
        _, max_usd = parse_budget_usd_range(job.budget)
        if max_usd is not None and max_usd < filters.min_budget_usd:
            return FilterResult(
                accepted=False,
                reject_reason=f"budget_below_min:{int(max_usd)}<{filters.min_budget_usd}",
            )

    if filters.require_remote and not job.is_remote:
        return FilterResult(accepted=False, reject_reason="not_remote")

    if (
        filters.max_bids is not None
        and job.bids_count is not None
        and job.bids_count > filters.max_bids
    ):
        return FilterResult(
            accepted=False,
            reject_reason=f"max_bids:{job.bids_count}>{filters.max_bids}",
        )

    if job.location_restrictions:
        restrictions = tuple(r.strip() for r in job.location_restrictions if r.strip())
        if restrictions:
            if filters.allowed_locations:
                is_allowed = any(
                    _matches_location_rule(allowed, loc)
                    for loc in restrictions
                    for allowed in filters.allowed_locations
                )
                if not is_allowed:
                    preview = ", ".join(restrictions[:3])
                    return FilterResult(
                        accepted=False,
                        reject_reason=f"location_restricted:{preview}",
                    )
            elif filters.exclude_locations:
                all_excluded = all(
                    any(
                        _matches_location_rule(excl, loc)
                        for excl in filters.exclude_locations
                    )
                    for loc in restrictions
                )
                if all_excluded:
                    preview = ", ".join(restrictions[:3])
                    return FilterResult(
                        accepted=False,
                        reject_reason=f"exclude_location:{preview}",
                    )

    haystack = " | ".join(
        part
        for part in (job.title, job.description, " ".join(job.skills))
        if part
    )

    for kw in filters.exclude_keywords:
        if _matches_keyword(kw, haystack, allow_substring=True):
            return FilterResult(
                accepted=False,
                reject_reason=f"exclude_keyword:{kw}",
            )

    matched_includes: list[str] = []
    seen_lower: set[str] = set()
    for kw in filters.include_keywords:
        if kw.lower() in seen_lower:
            continue
        if _matches_keyword(kw, haystack, allow_substring=False):
            seen_lower.add(kw.lower())
            matched_includes.append(kw)

    if filters.require_include_match and not matched_includes:
        return FilterResult(accepted=False, reject_reason="no_include_keyword_match")

    return FilterResult(
        accepted=True,
        matched_include_keywords=tuple(matched_includes),
    )
