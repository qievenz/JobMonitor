from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from .scheduler import ALL_WEEKDAYS, SCHEDULE_MODES, normalize_days, normalize_times, parse_hhmm
from .sources import SUPPORTED_SOURCES, infer_source_from_url, normalize_source_name


@dataclass(frozen=True, slots=True)
class FilterConfig:
    max_bids: int | None = 10
    core_keywords: tuple[str, ...] = ()
    include_keywords: tuple[str, ...] = ()
    exclude_keywords: tuple[str, ...] = ()
    exclude_title_keywords: tuple[str, ...] = ()
    require_verified_payment: bool = False
    require_include_match: bool = False
    require_remote: bool = False
    allow_hybrid: bool = False
    onsite_allowed_locations: tuple[str, ...] = ()
    check_remote_limits: bool = True
    max_years_experience: int | None = None
    exclude_on_call: bool = False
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


DEFAULT_OLLAMA_PROFILE = (
    "Perfil: Iván Velázquez — Senior Software Engineer (Córdoba, Argentina, autorizado a trabajar en Argentina). "
    "Experiencia real: 10+ años en IT y backend financiero (Banco Galicia/Accenture 2014–2020, InvertirOnline 2020–2025, QiMark SaaS 2025–actualidad); "
    "9 años en C#/.NET en producción; 2 años en PostgreSQL en producción. "
    "Stack core: C#, .NET (.NET Core, .NET 8, ASP.NET MVC/Web API), Apache Kafka, Redis, SQL Server, PostgreSQL, "
    "Polly (resiliencia), Clean Architecture, SOLID, TDD, Dapper, Docker/Linux, AWS (EC2), GCP, Azure, GitHub Actions, Jenkins. "
    "Secundario/complementario: Python, Node.js/Nest.js, React, TypeScript, Angular, MongoDB, Playwright/Selenium, ESP32/ESPHome/Home Assistant. "
    "NO usado en producción: Datadog. "
    "Educación: Ing. en Sistemas (UTN, en curso, 60% aprobado — sin título universitario completo). "
    "Idiomas: Español (nativo), Inglés (B2 oral / C1 escrito). "
    "Modalidad buscada: remoto (Argentina, LATAM o Worldwide), híbrido en Argentina o presencial únicamente en Córdoba, Argentina. Referencia local: ~ARS 6M brutos/mes. "
    "Descartar: restricciones geográficas fuera de Argentina/LATAM/Worldwide, presencial obligatorio fuera de Córdoba (ej. Buenos Aires u otras provincias/países), "
    "guardias 24x7/on-call obligatorias, roles ajenos al stack core (ej. DBA puro, Java/PHP/Ruby/SAP), "
    "título universitario completo estrictamente excluyente, o beneficios/requisitos fiscales locales en otro país."
)


@dataclass(frozen=True, slots=True)
class EmailConfig:
    enabled: bool = False
    host: str = "imap.gmail.com"
    port: int = 993
    user: str = ""
    password: str = ""
    mailbox: str = "INBOX"
    lookback_days: int = 7
    notify_telegram: bool = True


@dataclass(frozen=True, slots=True)
class OllamaConfig:
    enabled: bool = False
    url: str = ""
    model: str = "qwen3.5:4b"
    timeout_seconds: float = 90.0
    min_score: int = 50
    fail_open: bool = True
    max_description_chars: int = 3500
    num_ctx: int = 4096
    profile: str = DEFAULT_OLLAMA_PROFILE


@dataclass(frozen=True, slots=True)
class ScheduleConfig:
    mode: str = "interval"  # "interval" | "daily" | "manual"
    times: tuple[str, ...] = ("09:00", "13:00", "18:00")
    days: tuple[int, ...] = ALL_WEEKDAYS
    timezone: str = "local"
    run_on_startup: bool = True
    active_window_enabled: bool = False
    active_window_start: str = "08:00"
    active_window_end: str = "22:00"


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
    all_searches: tuple[SearchConfig, ...] = ()
    source_filters: dict[str, FilterConfig] = field(default_factory=dict)
    web_enabled: bool = True
    web_host: str = "0.0.0.0"
    web_port: int = 8080
    email: EmailConfig = field(default_factory=EmailConfig)
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    schedule: ScheduleConfig = field(default_factory=ScheduleConfig)

    def effective_filters(self, search: SearchConfig) -> FilterConfig:
        if search.filters is not None:
            return search.filters
        if search.source in self.source_filters:
            return self.source_filters[search.source]
        return self.filters

    def configured_searches(self) -> tuple[SearchConfig, ...]:
        return self.all_searches if self.all_searches else self.searches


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

    core_keywords = (
        _to_str_tuple(data["core_keywords"])
        if "core_keywords" in data
        else default.core_keywords
    )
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
    exclude_title_keywords = (
        _to_str_tuple(data["exclude_title_keywords"])
        if "exclude_title_keywords" in data
        else default.exclude_title_keywords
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
    allow_hybrid = bool(
        data.get("allow_hybrid", default.allow_hybrid)
    )
    onsite_allowed_locations = (
        _to_str_tuple(data["onsite_allowed_locations"])
        if "onsite_allowed_locations" in data
        else default.onsite_allowed_locations
    )
    check_remote_limits = bool(
        data.get("check_remote_limits", default.check_remote_limits)
    )
    max_years_raw = data.get("max_years_experience", default.max_years_experience)
    max_years_experience = int(max_years_raw) if max_years_raw not in (None, "") else None
    exclude_on_call = bool(
        data.get("exclude_on_call", default.exclude_on_call)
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
        core_keywords=core_keywords,
        include_keywords=include_keywords,
        exclude_keywords=exclude_keywords,
        exclude_title_keywords=exclude_title_keywords,
        require_verified_payment=require_verified,
        require_include_match=require_include,
        require_remote=require_remote,
        allow_hybrid=allow_hybrid,
        onsite_allowed_locations=onsite_allowed_locations,
        check_remote_limits=check_remote_limits,
        max_years_experience=max_years_experience,
        exclude_on_call=exclude_on_call,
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
    raw_source_filters = raw_data.get("source_filters") or {}
    source_filters: dict[str, FilterConfig] = {}
    if isinstance(raw_source_filters, dict):
        for raw_src, raw_fc in raw_source_filters.items():
            norm_src = normalize_source_name(str(raw_src))
            if norm_src in SUPPORTED_SOURCES and isinstance(raw_fc, dict):
                source_filters[norm_src] = _parse_filter_config(raw_fc, base=global_filters)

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

    web_raw = raw_data.get("web") or {}
    web_enabled_env = os.getenv("WEB_ENABLED", "").strip().lower()
    if web_enabled_env in {"0", "false", "no", "off"}:
        web_enabled = False
    elif web_enabled_env in {"1", "true", "yes", "on"}:
        web_enabled = True
    else:
        web_enabled = bool(web_raw.get("enabled", True))
    web_host = os.getenv("WEB_HOST") or str(web_raw.get("host", "0.0.0.0"))
    web_port = int(os.getenv("WEB_PORT") or web_raw.get("port", 8080))

    email_raw = raw_data.get("email") or {}
    imap_user = os.getenv("IMAP_USER", "").strip()
    imap_password = os.getenv("IMAP_PASSWORD", "").strip()
    email_enabled_env = os.getenv("EMAIL_ENABLED", "").strip().lower()
    if email_enabled_env in {"0", "false", "no", "off"}:
        email_enabled = False
    elif email_enabled_env in {"1", "true", "yes", "on"}:
        email_enabled = bool(imap_user and imap_password)
    else:
        email_enabled = bool(
            email_raw.get("enabled", bool(imap_user and imap_password))
            and imap_user
            and imap_password
        )
    notify_tg_env = os.getenv("EMAIL_NOTIFY_TELEGRAM", "").strip().lower()
    if notify_tg_env in {"0", "false", "no", "off"}:
        email_notify_tg = False
    elif notify_tg_env in {"1", "true", "yes", "on"}:
        email_notify_tg = True
    else:
        email_notify_tg = bool(email_raw.get("notify_telegram", True))

    email_cfg = EmailConfig(
        enabled=email_enabled,
        host=os.getenv("IMAP_HOST") or str(email_raw.get("host", "imap.gmail.com")),
        port=int(os.getenv("IMAP_PORT") or email_raw.get("port", 993)),
        user=imap_user,
        password=imap_password,
        mailbox=os.getenv("IMAP_MAILBOX") or str(email_raw.get("mailbox", "INBOX")),
        lookback_days=max(
            1,
            int(os.getenv("EMAIL_LOOKBACK_DAYS") or email_raw.get("lookback_days", 7)),
        ),
        notify_telegram=email_notify_tg,
    )

    ollama_raw = raw_data.get("ollama") or {}
    ollama_url = (os.getenv("OLLAMA_URL") or str(ollama_raw.get("url", ""))).strip()
    ollama_enabled_env = os.getenv("OLLAMA_ENABLED", "").strip().lower()
    if ollama_enabled_env in {"0", "false", "no", "off"}:
        ollama_enabled = False
    elif ollama_enabled_env in {"1", "true", "yes", "on"}:
        ollama_enabled = bool(ollama_url)
    else:
        ollama_enabled = bool(ollama_raw.get("enabled", bool(ollama_url)) and ollama_url)
    ollama_fail_open_env = os.getenv("OLLAMA_FAIL_OPEN", "").strip().lower()
    if ollama_fail_open_env in {"0", "false", "no", "off"}:
        ollama_fail_open = False
    elif ollama_fail_open_env in {"1", "true", "yes", "on"}:
        ollama_fail_open = True
    else:
        ollama_fail_open = bool(ollama_raw.get("fail_open", True))

    ollama_cfg = OllamaConfig(
        enabled=ollama_enabled,
        url=ollama_url,
        model=(os.getenv("OLLAMA_MODEL") or str(ollama_raw.get("model", "qwen3.5:4b"))).strip(),
        timeout_seconds=float(
            os.getenv("OLLAMA_TIMEOUT_SECONDS") or ollama_raw.get("timeout_seconds", 90.0)
        ),
        min_score=int(os.getenv("OLLAMA_MIN_SCORE") or ollama_raw.get("min_score", 50)),
        fail_open=ollama_fail_open,
        max_description_chars=int(ollama_raw.get("max_description_chars", 3500)),
        num_ctx=int(ollama_raw.get("num_ctx", 4096)),
        profile=str(ollama_raw.get("profile") or DEFAULT_OLLAMA_PROFILE).strip(),
    )

    schedule_raw = raw_data.get("schedule") or monitor_raw.get("schedule") or {}
    schedule_cfg = _parse_schedule_config(schedule_raw, ScheduleConfig()) if isinstance(schedule_raw, dict) else ScheduleConfig()

    return MonitorConfig(
        searches=active_searches,
        all_searches=searches,
        filters=global_filters,
        source_filters=source_filters,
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
        web_enabled=web_enabled,
        web_host=web_host,
        web_port=web_port,
        email=email_cfg,
        ollama=ollama_cfg,
        schedule=schedule_cfg,
    )


def filter_config_to_dict(fc: FilterConfig) -> dict[str, Any]:
    return {
        "max_bids": fc.max_bids,
        "core_keywords": list(fc.core_keywords),
        "include_keywords": list(fc.include_keywords),
        "exclude_keywords": list(fc.exclude_keywords),
        "exclude_title_keywords": list(fc.exclude_title_keywords),
        "require_verified_payment": fc.require_verified_payment,
        "require_include_match": fc.require_include_match,
        "require_remote": fc.require_remote,
        "allow_hybrid": fc.allow_hybrid,
        "onsite_allowed_locations": list(fc.onsite_allowed_locations),
        "check_remote_limits": fc.check_remote_limits,
        "max_years_experience": fc.max_years_experience,
        "exclude_on_call": fc.exclude_on_call,
        "allowed_locations": list(fc.allowed_locations),
        "exclude_locations": list(fc.exclude_locations),
        "min_budget_usd": fc.min_budget_usd,
        "min_client_rating": fc.min_client_rating,
    }


def search_config_to_dict(sc: SearchConfig) -> dict[str, Any]:
    return {
        "name": sc.name,
        "source": sc.source,
        "url": sc.url,
        "enabled": sc.enabled,
        "filters": filter_config_to_dict(sc.filters) if sc.filters is not None else None,
    }


def ollama_config_to_dict(oc: OllamaConfig) -> dict[str, Any]:
    return {
        "enabled": oc.enabled,
        "url": oc.url,
        "model": oc.model,
        "timeout_seconds": oc.timeout_seconds,
        "min_score": oc.min_score,
        "fail_open": oc.fail_open,
        "max_description_chars": oc.max_description_chars,
        "num_ctx": oc.num_ctx,
        "profile": oc.profile,
    }


def schedule_config_to_dict(sc: ScheduleConfig) -> dict[str, Any]:
    return {
        "mode": sc.mode,
        "times": list(sc.times),
        "days": list(sc.days),
        "timezone": sc.timezone,
        "run_on_startup": sc.run_on_startup,
        "active_window_enabled": sc.active_window_enabled,
        "active_window_start": sc.active_window_start,
        "active_window_end": sc.active_window_end,
    }


def _parse_schedule_config(raw: dict[str, Any], base: ScheduleConfig) -> ScheduleConfig:
    mode = str(raw.get("mode", base.mode) or "interval").strip().lower()
    if mode not in SCHEDULE_MODES:
        raise ValueError(
            f"Modo de programación inválido {mode!r}. Permitidos: {', '.join(SCHEDULE_MODES)}."
        )
    times = normalize_times(raw["times"]) if "times" in raw else base.times
    days = normalize_days(raw["days"]) if "days" in raw else base.days
    tz_name = str(raw.get("timezone", base.timezone) or "local").strip() or "local"
    run_on_startup = bool(raw.get("run_on_startup", base.run_on_startup))
    active_window_enabled = bool(raw.get("active_window_enabled", base.active_window_enabled))
    win_start_raw = str(raw.get("active_window_start", base.active_window_start) or "08:00").strip()
    win_end_raw = str(raw.get("active_window_end", base.active_window_end) or "22:00").strip()
    sh, sm = parse_hhmm(win_start_raw)
    eh, em = parse_hhmm(win_end_raw)
    win_start = f"{sh:02d}:{sm:02d}"
    win_end = f"{eh:02d}:{em:02d}"
    if mode == "daily" and not times:
        raise ValueError("En modo 'Horario específico' debes configurar al menos un horario (HH:MM).")
    if mode == "daily" and not days:
        raise ValueError("En modo 'Horario específico' debes seleccionar al menos un día.")
    if mode == "interval" and not days:
        raise ValueError("Debes seleccionar al menos un día activo.")
    return ScheduleConfig(
        mode=mode,
        times=times,
        days=days,
        timezone=tz_name,
        run_on_startup=run_on_startup,
        active_window_enabled=active_window_enabled,
        active_window_start=win_start,
        active_window_end=win_end,
    )


def execution_config_to_dict(config: MonitorConfig) -> dict[str, Any]:
    return {
        "poll_interval_seconds": config.poll_interval_seconds,
        "poll_jitter_seconds": config.poll_jitter_seconds,
        "inter_search_delay_seconds": config.inter_search_delay_seconds,
        "request_timeout_seconds": config.request_timeout_seconds,
        "seed_on_first_run": config.seed_on_first_run,
        "notify_on_startup_seed": config.notify_on_startup_seed,
        "backoff_base_seconds": config.backoff_base_seconds,
        "backoff_max_seconds": config.backoff_max_seconds,
        "block_alert_cooldown_seconds": config.block_alert_cooldown_seconds,
        "description_max_chars": config.description_max_chars,
    }


def export_web_config(config: MonitorConfig) -> dict[str, Any]:
    all_searches = config.configured_searches()
    effective_source_filters: dict[str, FilterConfig] = {}
    for src in sorted(SUPPORTED_SOURCES):
        if src in config.source_filters:
            effective_source_filters[src] = config.source_filters[src]
        else:
            first_match = next(
                (s for s in all_searches if s.source == src and s.filters is not None),
                None,
            )
            effective_source_filters[src] = (
                first_match.filters
                if first_match is not None and first_match.filters is not None
                else config.filters
            )

    serialized_searches: list[dict[str, Any]] = []
    for s in all_searches:
        item = search_config_to_dict(s)
        if s.filters is not None and s.filters == effective_source_filters.get(s.source):
            item["filters"] = None
        serialized_searches.append(item)

    return {
        "poll_interval_seconds": config.poll_interval_seconds,
        "execution": execution_config_to_dict(config),
        "schedule": schedule_config_to_dict(config.schedule),
        "global_filters": filter_config_to_dict(config.filters),
        "source_filters": {
            src: filter_config_to_dict(fc)
            for src, fc in effective_source_filters.items()
        },
        "ollama": ollama_config_to_dict(config.ollama),
        "searches": serialized_searches,
    }


def _parse_optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _parse_optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _parse_web_filter_dict(raw: dict[str, Any], base: FilterConfig) -> FilterConfig:
    cleaned = dict(raw)
    if "max_bids" in cleaned:
        cleaned["max_bids"] = _parse_optional_int(cleaned["max_bids"])
    if "min_budget_usd" in cleaned:
        cleaned["min_budget_usd"] = _parse_optional_int(cleaned["min_budget_usd"])
    if "min_client_rating" in cleaned:
        cleaned["min_client_rating"] = _parse_optional_float(cleaned["min_client_rating"])
    if "max_years_experience" in cleaned:
        cleaned["max_years_experience"] = _parse_optional_int(cleaned["max_years_experience"])
    return _parse_filter_config(cleaned, base=base)


def apply_web_config(base: MonitorConfig, data: dict[str, Any]) -> MonitorConfig:
    if not isinstance(data, dict):
        raise ValueError("Web config payload must be a JSON object.")

    global_filters = (
        _parse_web_filter_dict(data["global_filters"], base.filters)
        if isinstance(data.get("global_filters"), dict)
        else base.filters
    )

    source_filters = dict(base.source_filters)
    if isinstance(data.get("source_filters"), dict):
        source_filters = {}
        for raw_src, raw_fc in data["source_filters"].items():
            norm_src = normalize_source_name(str(raw_src))
            if norm_src in SUPPORTED_SOURCES and isinstance(raw_fc, dict):
                source_filters[norm_src] = _parse_web_filter_dict(raw_fc, global_filters)

    all_searches_list: list[SearchConfig] = []
    if isinstance(data.get("searches"), list):
        for idx, entry in enumerate(data["searches"], start=1):
            if not isinstance(entry, dict):
                continue
            url = str(entry.get("url") or "").strip()
            if not url:
                continue
            name = str(entry.get("name") or f"Search #{idx}").strip()
            source = str(entry.get("source") or "").strip()
            enabled = bool(entry.get("enabled", True))
            raw_filters = entry.get("filters")
            if isinstance(raw_filters, dict):
                src_key = normalize_source_name(source) if source else infer_source_from_url(url)
                filter_base = source_filters.get(src_key, global_filters)
                override_filters: FilterConfig | None = _parse_web_filter_dict(raw_filters, filter_base)
            else:
                override_filters = None
            all_searches_list.append(
                SearchConfig(
                    name=name,
                    url=url,
                    enabled=enabled,
                    filters=override_filters,
                    source=source,
                )
            )
    else:
        all_searches_list = list(base.configured_searches())

    all_searches = tuple(all_searches_list)
    active_searches = tuple(s for s in all_searches if s.enabled)

    poll_interval = base.poll_interval_seconds
    if "poll_interval_seconds" in data and data["poll_interval_seconds"] not in (None, ""):
        poll_interval = int(data["poll_interval_seconds"])
        if poll_interval < 30:
            raise ValueError("poll_interval_seconds must be at least 30 seconds.")

    poll_jitter = base.poll_jitter_seconds
    inter_search_delay = base.inter_search_delay_seconds
    request_timeout = base.request_timeout_seconds
    seed_on_first_run = base.seed_on_first_run
    notify_on_startup_seed = base.notify_on_startup_seed
    backoff_base = base.backoff_base_seconds
    backoff_max = base.backoff_max_seconds
    block_alert_cooldown = base.block_alert_cooldown_seconds
    description_max_chars = base.description_max_chars

    if isinstance(data.get("execution"), dict):
        raw_ex = data["execution"]
        if "poll_interval_seconds" in raw_ex and raw_ex["poll_interval_seconds"] not in (None, ""):
            poll_interval = int(raw_ex["poll_interval_seconds"])
            if poll_interval < 30:
                raise ValueError("poll_interval_seconds must be at least 30 seconds.")
        if "poll_jitter_seconds" in raw_ex and raw_ex["poll_jitter_seconds"] not in (None, ""):
            poll_jitter = int(raw_ex["poll_jitter_seconds"])
            if poll_jitter < 0 or poll_jitter > 3600:
                raise ValueError("poll_jitter_seconds debe estar entre 0 y 3600.")
        if "inter_search_delay_seconds" in raw_ex and raw_ex["inter_search_delay_seconds"] not in (None, ""):
            inter_search_delay = float(raw_ex["inter_search_delay_seconds"])
            if inter_search_delay < 0 or inter_search_delay > 60:
                raise ValueError("inter_search_delay_seconds debe estar entre 0 y 60.")
        if "request_timeout_seconds" in raw_ex and raw_ex["request_timeout_seconds"] not in (None, ""):
            request_timeout = float(raw_ex["request_timeout_seconds"])
            if request_timeout < 1 or request_timeout > 120:
                raise ValueError("request_timeout_seconds debe estar entre 1 y 120.")
        if "seed_on_first_run" in raw_ex:
            seed_on_first_run = bool(raw_ex["seed_on_first_run"])
        if "notify_on_startup_seed" in raw_ex:
            notify_on_startup_seed = bool(raw_ex["notify_on_startup_seed"])
        if "backoff_base_seconds" in raw_ex and raw_ex["backoff_base_seconds"] not in (None, ""):
            backoff_base = int(raw_ex["backoff_base_seconds"])
            if backoff_base < 10 or backoff_base > 3600:
                raise ValueError("backoff_base_seconds debe estar entre 10 y 3600.")
        if "backoff_max_seconds" in raw_ex and raw_ex["backoff_max_seconds"] not in (None, ""):
            backoff_max = int(raw_ex["backoff_max_seconds"])
            if backoff_max < 30 or backoff_max > 86400:
                raise ValueError("backoff_max_seconds debe estar entre 30 y 86400.")
        if backoff_max < backoff_base:
            backoff_max = backoff_base
        if "block_alert_cooldown_seconds" in raw_ex and raw_ex["block_alert_cooldown_seconds"] not in (None, ""):
            block_alert_cooldown = int(raw_ex["block_alert_cooldown_seconds"])
            if block_alert_cooldown < 0 or block_alert_cooldown > 86400:
                raise ValueError("block_alert_cooldown_seconds debe estar entre 0 y 86400.")
        if "description_max_chars" in raw_ex and raw_ex["description_max_chars"] not in (None, ""):
            description_max_chars = int(raw_ex["description_max_chars"])
            if description_max_chars < 50 or description_max_chars > 2000:
                raise ValueError("description_max_chars debe estar entre 50 y 2000.")

    schedule_cfg = (
        _parse_schedule_config(data["schedule"], base.schedule)
        if isinstance(data.get("schedule"), dict)
        else base.schedule
    )

    ollama_cfg = base.ollama
    if isinstance(data.get("ollama"), dict):
        raw_ol = data["ollama"]
        url = str(raw_ol.get("url", base.ollama.url)).strip()
        model = str(raw_ol.get("model", base.ollama.model)).strip() or "qwen3.5:4b"
        enabled = bool(raw_ol.get("enabled", base.ollama.enabled)) and bool(url)
        timeout_raw = raw_ol.get("timeout_seconds", base.ollama.timeout_seconds)
        timeout_seconds = max(10.0, float(timeout_raw)) if timeout_raw not in (None, "") else base.ollama.timeout_seconds
        min_score_raw = raw_ol.get("min_score", base.ollama.min_score)
        min_score = max(0, min(100, int(min_score_raw))) if min_score_raw not in (None, "") else base.ollama.min_score
        fail_open = bool(raw_ol.get("fail_open", base.ollama.fail_open))
        max_desc_raw = raw_ol.get("max_description_chars", base.ollama.max_description_chars)
        max_desc = max(500, min(12000, int(max_desc_raw))) if max_desc_raw not in (None, "") else base.ollama.max_description_chars
        num_ctx_raw = raw_ol.get("num_ctx", base.ollama.num_ctx)
        num_ctx = max(1024, min(32768, int(num_ctx_raw))) if num_ctx_raw not in (None, "") else base.ollama.num_ctx
        profile = str(raw_ol.get("profile", base.ollama.profile)).strip() or DEFAULT_OLLAMA_PROFILE
        ollama_cfg = OllamaConfig(
            enabled=enabled,
            url=url,
            model=model,
            timeout_seconds=timeout_seconds,
            min_score=min_score,
            fail_open=fail_open,
            max_description_chars=max_desc,
            num_ctx=num_ctx,
            profile=profile,
        )

    return replace(
        base,
        searches=active_searches,
        all_searches=all_searches,
        filters=global_filters,
        source_filters=source_filters,
        poll_interval_seconds=poll_interval,
        poll_jitter_seconds=poll_jitter,
        inter_search_delay_seconds=inter_search_delay,
        request_timeout_seconds=request_timeout,
        seed_on_first_run=seed_on_first_run,
        notify_on_startup_seed=notify_on_startup_seed,
        backoff_base_seconds=backoff_base,
        backoff_max_seconds=backoff_max,
        block_alert_cooldown_seconds=block_alert_cooldown,
        description_max_chars=description_max_chars,
        ollama=ollama_cfg,
        schedule=schedule_cfg,
    )
