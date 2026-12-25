from __future__ import annotations

import logging
import random
import re
from datetime import datetime, time, timedelta, timezone, tzinfo
from typing import TYPE_CHECKING, Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

if TYPE_CHECKING:
    from .config import ScheduleConfig

logger = logging.getLogger(__name__)

SCHEDULE_MODES = ("interval", "daily", "manual")
ALL_WEEKDAYS: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6)  # 0=Lun .. 6=Dom

AVAILABLE_TIMEZONES: tuple[dict[str, str], ...] = (
    {"id": "local", "label": "Hora del sistema (local)"},
    {"id": "America/Argentina/Buenos_Aires", "label": "Argentina (Buenos Aires / Córdoba, UTC-3)"},
    {"id": "America/Montevideo", "label": "Uruguay (Montevideo, UTC-3)"},
    {"id": "America/Sao_Paulo", "label": "Brasil (São Paulo, UTC-3)"},
    {"id": "America/Santiago", "label": "Chile (Santiago)"},
    {"id": "America/Bogota", "label": "Colombia (Bogotá, UTC-5)"},
    {"id": "America/Lima", "label": "Perú (Lima, UTC-5)"},
    {"id": "America/Mexico_City", "label": "México (CDMX)"},
    {"id": "America/New_York", "label": "EE.UU. Este (New York)"},
    {"id": "Europe/Madrid", "label": "España (Madrid)"},
    {"id": "UTC", "label": "UTC"},
)

_HHMM_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
_OFFSET_RE = re.compile(r"^(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d{2}))?$", re.IGNORECASE)

_FIXED_TZ_FALLBACKS: dict[str, int] = {
    "America/Argentina/Buenos_Aires": -3,
    "America/Argentina/Cordoba": -3,
    "America/Buenos_Aires": -3,
    "America/Cordoba": -3,
    "America/Montevideo": -3,
    "America/Sao_Paulo": -3,
    "America/Bogota": -5,
    "America/Lima": -5,
}


def parse_hhmm(value: str) -> tuple[int, int]:
    """Validate and parse an HH:MM time string (24-hour format)."""
    raw = str(value or "").strip()
    match = _HHMM_RE.match(raw)
    if not match:
        raise ValueError(f"Horario inválido {value!r}; usar formato HH:MM (00:00–23:59).")
    hour = int(match.group(1))
    minute = int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Horario fuera de rango {value!r}; usar formato HH:MM (00:00–23:59).")
    return hour, minute


def format_hhmm(hour: int, minute: int) -> str:
    return f"{hour:02d}:{minute:02d}"


def normalize_times(raw: Any) -> tuple[str, ...]:
    if not raw:
        return ()
    if isinstance(raw, str):
        items = [part.strip() for part in re.split(r"[,\n;]+", raw) if part.strip()]
    else:
        items = [str(part).strip() for part in raw if str(part).strip()]
    parsed = sorted({parse_hhmm(item) for item in items})
    return tuple(format_hhmm(h, m) for h, m in parsed)


def normalize_days(raw: Any) -> tuple[int, ...]:
    if raw is None:
        return ALL_WEEKDAYS
    if isinstance(raw, str):
        items = [part.strip() for part in re.split(r"[,\s]+", raw) if part.strip()]
    else:
        items = list(raw)
    days: set[int] = set()
    for item in items:
        try:
            day = int(item)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Día inválido: {item!r} (usar 0=Lun .. 6=Dom).") from exc
        if not (0 <= day <= 6):
            raise ValueError(f"Día fuera de rango: {day} (usar 0=Lun .. 6=Dom).")
        days.add(day)
    return tuple(sorted(days))


def resolve_timezone(tz_name: str) -> tzinfo:
    name = str(tz_name or "").strip()
    if not name or name.lower() == "local":
        return datetime.now().astimezone().tzinfo or timezone.utc
    if name.upper() == "UTC":
        return timezone.utc
    offset_match = _OFFSET_RE.match(name)
    if offset_match:
        sign = 1 if offset_match.group(1) == "+" else -1
        hours = int(offset_match.group(2))
        minutes = int(offset_match.group(3) or 0)
        if hours > 14 or minutes > 59:
            raise ValueError(f"Offset de zona horaria inválido: {tz_name!r}")
        return timezone(timedelta(hours=sign * hours, minutes=sign * minutes))
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name in _FIXED_TZ_FALLBACKS:
            return timezone(timedelta(hours=_FIXED_TZ_FALLBACKS[name]))
        logger.warning("Timezone %r not found on system; falling back to local timezone.", name)
        return datetime.now().astimezone().tzinfo or timezone.utc


def in_time_window(
    current_time: time,
    start: tuple[int, int],
    end: tuple[int, int],
) -> bool:
    start_t = time(start[0], start[1])
    end_t = time(end[0], end[1])
    if start_t == end_t:
        return True
    if start_t < end_t:
        return start_t <= current_time < end_t
    # Overnight window (e.g. 22:00 -> 06:00)
    return current_time >= start_t or current_time < end_t


def compute_next_run(
    schedule: ScheduleConfig,
    *,
    now: datetime | None = None,
    poll_interval_seconds: int = 300,
    poll_jitter_seconds: int = 30,
    backoff_seconds: int = 0,
    rng: Callable[[float, float], float] = random.uniform,
) -> datetime | None:
    """Compute the next scheduled execution datetime, or None if paused/manual."""
    mode = (schedule.mode or "interval").strip().lower()
    if mode == "manual":
        return None

    tz = resolve_timezone(schedule.timezone)
    ref_utc = now if now is not None else datetime.now(timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=timezone.utc)
    local_now = ref_utc.astimezone(tz)

    allowed_days = set(schedule.days or ())

    if mode == "daily":
        if not schedule.times or not allowed_days:
            return None
        parsed_times = sorted({parse_hhmm(t) for t in schedule.times})
        threshold = local_now + timedelta(seconds=1)
        for day_offset in range(0, 8):
            target_date = local_now.date() + timedelta(days=day_offset)
            if target_date.weekday() not in allowed_days:
                continue
            for hour, minute in parsed_times:
                candidate = datetime(
                    target_date.year,
                    target_date.month,
                    target_date.day,
                    hour,
                    minute,
                    0,
                    tzinfo=tz,
                )
                if candidate > threshold:
                    if backoff_seconds > 0:
                        min_dt = local_now + timedelta(seconds=backoff_seconds)
                        if min_dt > candidate:
                            return min_dt
                    return candidate
        return None

    # Default: "interval" mode
    jitter_val = (
        rng(-poll_jitter_seconds, poll_jitter_seconds)
        if poll_jitter_seconds > 0
        else 0.0
    )
    base_delay = max(10.0, float(poll_interval_seconds) + float(jitter_val))
    if backoff_seconds > 0:
        base_delay = max(base_delay, float(backoff_seconds))

    candidate = local_now + timedelta(seconds=base_delay)
    if not allowed_days:
        return None

    if schedule.active_window_enabled:
        start = parse_hhmm(schedule.active_window_start)
        end = parse_hhmm(schedule.active_window_end)
        start_t = time(start[0], start[1])
        end_t = time(end[0], end[1])
        for _ in range(14):
            cand_time = candidate.timetz().replace(tzinfo=None)
            day_ok = candidate.weekday() in allowed_days
            win_ok = in_time_window(cand_time, start, end)
            if day_ok and win_ok:
                return candidate
            if not day_ok:
                next_day = candidate.date() + timedelta(days=1)
                candidate = datetime(
                    next_day.year,
                    next_day.month,
                    next_day.day,
                    start[0],
                    start[1],
                    0,
                    tzinfo=tz,
                )
            elif start_t < end_t:
                if cand_time < start_t:
                    candidate = datetime(
                        candidate.year,
                        candidate.month,
                        candidate.day,
                        start[0],
                        start[1],
                        0,
                        tzinfo=tz,
                    )
                else:
                    next_day = candidate.date() + timedelta(days=1)
                    candidate = datetime(
                        next_day.year,
                        next_day.month,
                        next_day.day,
                        start[0],
                        start[1],
                        0,
                        tzinfo=tz,
                    )
            else:
                # Overnight window: disallowed region is [end, start)
                candidate = datetime(
                    candidate.year,
                    candidate.month,
                    candidate.day,
                    start[0],
                    start[1],
                    0,
                    tzinfo=tz,
                )
        return None

    # No active window, but may restrict weekdays
    if len(allowed_days) < 7:
        for _ in range(8):
            if candidate.weekday() in allowed_days:
                return candidate
            next_day = candidate.date() + timedelta(days=1)
            candidate = datetime(
                next_day.year,
                next_day.month,
                next_day.day,
                0,
                0,
                0,
                tzinfo=tz,
            )
        return None

    return candidate


def format_interval_human(seconds: int) -> str:
    if seconds % 3600 == 0 and seconds >= 3600:
        h = seconds // 3600
        return f"{h}h"
    if seconds % 60 == 0 and seconds >= 60:
        m = seconds // 60
        return f"{m}m"
    return f"{seconds}s"
