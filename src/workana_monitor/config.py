from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .sources import SUPPORTED_SOURCES, infer_source_from_url, normalize_source_name


@dataclass(frozen=True, slots=True)
class FilterConfig:
    max_bids: int | None = 10
    include_keywords: tuple[str, ...] = ()
    exclude_keywords: tuple[str, ...] = ()
    require_verified_payment: bool = False
    require_include_match: bool = False
    require_remote: bool = False
    allowed_locations: tuple[str, ...] = ()
    exclude_locations: tuple[str, ...] = ()
    min_budget_usd: int | None = None
    min_client_rating: float | None = None


@dataclass(frozen=True, slots=True)
class SearchConfig:
    name: str
    url: str
    enabled: bool = True
    filters: FilterConfig | None = None
    source: str = ""

    def __post_init__(self) -> None:
        resolved = (
            normalize_source_name(self.source)
            if self.source
            else infer_source_from_url(self.url)
        )
        if resolved not in SUPPORTED_SOURCES:
            raise ValueError(
                f"Unsupported source {self.source!r} for search {self.name!r}. "
                f"Supported: {', '.join(sorted(SUPPORTED_SOURCES))}"
            )
        object.__setattr__(self, "source", resolved)


@dataclass(frozen=True, slots=True)
class TelegramConfig:
    bot_token: str
    chat_id: str
    timeout_seconds: float = 15.0
    max_retries: int = 4
    retry_base_seconds: float = 2.0


@dataclass(frozen=True, slots=True)
class MonitorConfig:
    searches: tuple[SearchConfig, ...]
    filters: FilterConfig
    telegram: TelegramConfig
    db_path: Path = Path("/data/monitor.db")
    poll_interval_seconds: int = 300
    poll_jitter_seconds: int = 30
    request_timeout_seconds: float = 20.0
    inter_search_delay_seconds: float = 2.5
    seed_on_first_run: bool = True
    notify_on_startup_seed: bool = True
    block_alert_cooldown_seconds: int = 3600
    backoff_base_seconds: int = 60
    backoff_max_seconds: int = 3600
    description_max_chars: int = 280
    user_agent: str = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
    accept_language: str = "es-ES,es;q=0.9,en;q=0.8"
    log_level: str = "INFO"

    def effective_filters(self, search: SearchConfig) -> FilterConfig:
        return search.filters if search.filters is not None else self.filters


def _to_str_tuple(raw: Any) -> tuple[str, ...]:
    if not raw:
        return ()
    if isinstance(raw, str):
        return tuple(item.strip() for item in raw.split(",") if item.strip())
    return tuple(str(item).strip() for item in raw if str(item).strip())


def _parse_filter_config(raw: dict[str, Any] | None, base: FilterConfig | None = None) -> FilterConfig:
    data = raw or {}
    default = base or FilterConfig()

    max_bids_raw = data.get("max_bids", default.max_bids)
    max_bids = int(max_bids_raw) if max_bids_raw is not None else None

    include_keywords = (
        _to_str_tuple(data["include_keywords"])
        if "include_keywords" in data
        else default.include_keywords
    )
    exclude_keywords = (
        _to_str_tuple(data["exclude_keywords"])
        if "exclude_keywords" in data
        else default.exclude_keywords
    )
    require_verified = bool(
        data.get("require_verified_payment", default.require_verified_payment)
    )
    require_include = bool(
        data.get("require_include_match", default.require_include_match)
    )
    require_remote = bool(
        data.get("require_remote", default.require_remote)
    )
    allowed_locations = (
        _to_str_tuple(data["allowed_locations"])
        if "allowed_locations" in data
        else default.allowed_locations
    )
    exclude_locations = (
        _to_str_tuple(data["exclude_locations"])
        if "exclude_locations" in data
        else default.exclude_locations
    )
    min_budget_raw = data.get("min_budget_usd", default.min_budget_usd)
    min_budget_usd = int(min_budget_raw) if min_budget_raw is not None else None
    min_rating_raw = data.get("min_client_rating", default.min_client_rating)
    min_client_rating = float(min_rating_raw) if min_rating_raw is not None else None
    return FilterConfig(
        max_bids=max_bids,
        include_keywords=include_keywords,
        exclude_keywords=exclude_keywords,
        require_verified_payment=require_verified,
        require_include_match=require_include,
        require_remote=require_remote,
        allowed_locations=allowed_locations,
        exclude_locations=exclude_locations,
        min_budget_usd=min_budget_usd,
        min_client_rating=min_client_rating,
    )


def _parse_searches(raw_searches: Any, global_filters: FilterConfig) -> tuple[SearchConfig, ...]:
    env_urls = os.getenv("WORKANA_SEARCH_URLS", "").strip()
    if env_urls:
        urls = [u.strip() for u in env_urls.replace("\n", ",").split(",") if u.strip()]
        return tuple(
            SearchConfig(name=f"Search #{idx}", url=url, enabled=True)
            for idx, url in enumerate(urls, start=1)
        )

    searches: list[SearchConfig] = []
    for idx, entry in enumerate(raw_searches or [], start=1):
        if isinstance(entry, str):
            searches.append(SearchConfig(name=f"Search #{idx}", url=entry.strip()))
        elif isinstance(entry, dict):
            url = str(entry.get("url", "")).strip()
            if not url:
                continue
            name = str(entry.get("name") or f"Search #{idx}").strip()
            enabled = bool(entry.get("enabled", True))
            source = str(entry.get("source") or "").strip()
            override_filters = (
                _parse_filter_config(entry["filters"], base=global_filters)
                if "filters" in entry and entry["filters"] is not None
                else None
            )
            searches.append(
                SearchConfig(
                    name=name,
                    url=url,
                    enabled=enabled,
                    filters=override_filters,
                    source=source,
                )
            )
    return tuple(searches)


def load_config(config_path: str | Path | None = None) -> MonitorConfig:
    resolved_path = Path(
        config_path or os.getenv("CONFIG_PATH", "config.yaml")
    )
    if not resolved_path.exists():
        raise FileNotFoundError(f"Config file not found: {resolved_path}")

    raw_data = yaml.safe_load(resolved_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw_data, dict):
        raise ValueError(f"Invalid YAML root in {resolved_path}; expected mapping.")

    global_filters = _parse_filter_config(raw_data.get("filters"))
    searches = _parse_searches(raw_data.get("searches"), global_filters)
    active_searches = tuple(s for s in searches if s.enabled)
    if not active_searches:
        raise ValueError("No enabled Workana search URLs configured.")

    tg_raw = raw_data.get("telegram") or {}
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN") or str(tg_raw.get("bot_token", "")).strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID") or str(tg_raw.get("chat_id", "")).strip()
    telegram_cfg = TelegramConfig(
        bot_token=bot_token,
        chat_id=chat_id,
        timeout_seconds=float(tg_raw.get("timeout_seconds", 15.0)),
        max_retries=int(tg_raw.get("max_retries", 4)),
        retry_base_seconds=float(tg_raw.get("retry_base_seconds", 2.0)),
    )

    monitor_raw = raw_data.get("monitor") or {}
    db_path_str = os.getenv("DB_PATH") or str(
        monitor_raw.get("db_path", "/data/monitor.db")
    )
    poll_interval = int(
        os.getenv("POLL_INTERVAL_SECONDS")
        or monitor_raw.get("poll_interval_seconds", 300)
    )
    poll_jitter = int(monitor_raw.get("poll_jitter_seconds", 30))
    if poll_interval < 30:
        raise ValueError("poll_interval_seconds must be at least 30 seconds.")
    if poll_jitter < 0:
        raise ValueError("poll_jitter_seconds cannot be negative.")

    return MonitorConfig(
        searches=active_searches,
        filters=global_filters,
        telegram=telegram_cfg,
        db_path=Path(db_path_str),
        poll_interval_seconds=poll_interval,
        poll_jitter_seconds=poll_jitter,
        request_timeout_seconds=float(monitor_raw.get("request_timeout_seconds", 20.0)),
        inter_search_delay_seconds=float(monitor_raw.get("inter_search_delay_seconds", 2.5)),
        seed_on_first_run=bool(monitor_raw.get("seed_on_first_run", True)),
        notify_on_startup_seed=bool(monitor_raw.get("notify_on_startup_seed", True)),
        block_alert_cooldown_seconds=int(
            monitor_raw.get("block_alert_cooldown_seconds", 3600)
        ),
        backoff_base_seconds=int(monitor_raw.get("backoff_base_seconds", 60)),
        backoff_max_seconds=int(monitor_raw.get("backoff_max_seconds", 3600)),
        description_max_chars=int(monitor_raw.get("description_max_chars", 280)),
        user_agent=str(
            monitor_raw.get(
                "user_agent",
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            )
        ),
        accept_language=str(
            monitor_raw.get("accept_language", "es-ES,es;q=0.9,en;q=0.8")
        ),
        log_level=os.getenv("LOG_LEVEL") or str(monitor_raw.get("log_level", "INFO")),
    )
