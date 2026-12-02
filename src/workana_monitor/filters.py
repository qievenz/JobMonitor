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


def evaluate_job(job: Job, filters: FilterConfig) -> FilterResult:
    if (
        filters.require_verified_payment
        and job.source == "workana"
        and not job.has_verified_payment
    ):
        return FilterResult(accepted=False, reject_reason="unverified_payment")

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
