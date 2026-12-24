from __future__ import annotations

import html
import logging
import time
from typing import Callable

import httpx

from .config import TelegramConfig
from .models import Job
from .sources import display_source_name

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"


def truncate_text(text: str, max_chars: int = 280) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    if max_chars <= 3:
        return cleaned[:max_chars]
    cutoff = cleaned[: max_chars - 1].rsplit(" ", 1)[0]
    if len(cutoff) < max_chars // 2:
        cutoff = cleaned[: max_chars - 1]
    return f"{cutoff.rstrip('.,;: ')}…"


def format_job_message(
    job: Job,
    *,
    matched_keywords: tuple[str, ...] = (),
    description_max_chars: int = 280,
    llm_score: int | None = None,
    llm_summary: str = "",
) -> str:
    safe_title = html.escape(job.title, quote=True)
    safe_url = html.escape(job.url, quote=True)
    safe_budget = html.escape(job.budget or "No especificado", quote=True)
    source_name = html.escape(display_source_name(job.source), quote=True)
    is_workana = job.source == "workana"

    if is_workana:
        header = (
            "🔥 <b>Match fuerte en Workana</b>"
            if matched_keywords
            else "🆕 <b>Nuevo proyecto en Workana</b>"
        )
    else:
        header = (
            f"🔥 <b>Match fuerte en {source_name}</b>"
            if matched_keywords
            else f"🆕 <b>Nueva oferta en {source_name}</b>"
        )
    if job.is_urgent:
        header += " ⚡ <i>Urgente</i>"

    lines: list[str] = [
        header,
        f'<b><a href="{safe_url}">{safe_title}</a></b>',
        "",
    ]

    if is_workana:
        budget_suffix = " (Por hora)" if job.is_hourly else ""
        lines.append(f"💰 <b>Presupuesto:</b> {safe_budget}{budget_suffix}")

        if job.bids_count is not None:
            bids_label = str(job.bids_count)
        elif job.bids_raw:
            bids_label = html.escape(job.bids_raw, quote=True)
        else:
            bids_label = "No informado"
        lines.append(f"📨 <b>Propuestas:</b> {bids_label}")

        status_parts: list[str] = [
            "✅ Pago verificado" if job.has_verified_payment else "⚠️ Pago no verificado"
        ]
        if job.client_rating is not None:
            status_parts.append(f"⭐ {job.client_rating:.2f}")
        if job.language:
            status_parts.append(f"🌐 {html.escape(job.language, quote=True)}")
        if job.country:
            status_parts.append(f"📍 {html.escape(job.country, quote=True)}")
        lines.append(" | ".join(status_parts))
    else:
        if job.company:
            lines.append(f"🏢 <b>Empresa:</b> {html.escape(job.company, quote=True)}")
        if job.budget and job.budget != "No especificado":
            budget_suffix = " (Por hora)" if job.is_hourly else ""
            lines.append(f"💰 <b>Salario:</b> {safe_budget}{budget_suffix}")
        if job.employment_type:
            lines.append(
                f"💼 <b>Modalidad:</b> {html.escape(job.employment_type, quote=True)}"
            )
        if job.bids_raw:
            lines.append(
                f"📨 <b>Actividad:</b> {html.escape(job.bids_raw, quote=True)}"
            )

        status_parts = []
        location_label = (
            ", ".join(job.location_restrictions[:3])
            if job.location_restrictions
            else (job.country or ("Worldwide" if job.is_remote else ""))
        )
        if location_label:
            status_parts.append(f"📍 {html.escape(location_label, quote=True)}")
        if job.language:
            status_parts.append(f"🌐 {html.escape(job.language, quote=True)}")
        if status_parts:
            lines.append(" | ".join(status_parts))

    if job.skills:
        skills_text = html.escape(", ".join(job.skills[:12]), quote=True)
        lines.append(f"🛠 <b>Skills:</b> {skills_text}")

    if matched_keywords:
        kw_text = html.escape(", ".join(matched_keywords), quote=True)
        lines.append(f"⭐ <b>Coincidencias:</b> {kw_text}")

    if llm_score is not None:
        reason_suffix = f" — {html.escape(llm_summary, quote=True)}" if llm_summary else ""
        lines.append(f"🤖 <b>Fit IA:</b> {llm_score}/100{reason_suffix}")

    if job.description:
        summary = html.escape(
            truncate_text(job.description, max_chars=description_max_chars),
            quote=True,
        )
        lines.append("")
        lines.append(f"📝 {summary}")

    footer_parts: list[str] = []
    if not is_workana:
        footer_parts.append(f"Fuente: {source_name}")
    if job.search_name:
        footer_parts.append(f"Búsqueda: {html.escape(job.search_name, quote=True)}")
    if job.posted_date:
        footer_parts.append(html.escape(job.posted_date, quote=True))
    if footer_parts:
        lines.append("")
        lines.append(f"<i>{' · '.join(footer_parts)}</i>")
    if is_workana:
        lines.append(
            "<i>Verificar antes de ofertar: proyectos publicados vs pagos del cliente y fit exacto con tu stack real.</i>"
        )

    return "\n".join(lines)


def format_seed_message(
    indexed_count: int,
    searches_count: int,
    sources: tuple[str, ...] = (),
) -> str:
    if not sources or sources == ("workana",):
        return (
            "🟢 <b>Workana Monitor iniciado</b>\n"
            f"Se indexaron <b>{indexed_count}</b> proyectos base "
            f"de <b>{searches_count}</b> búsqueda(s) sin enviar alertas masivas.\n"
            "A partir de ahora recibirás alertas instantáneas solo de proyectos nuevos."
        )

    source_labels = html.escape(
        ", ".join(display_source_name(src) for src in sources),
        quote=True,
    )
    return (
        "🟢 <b>Job Monitor iniciado</b>\n"
        f"Fuentes inicializadas: <b>{source_labels}</b>\n"
        f"Se indexaron <b>{indexed_count}</b> ofertas base "
        f"de <b>{searches_count}</b> búsqueda(s) sin enviar alertas masivas.\n"
        "A partir de ahora recibirás alertas instantáneas solo de ofertas nuevas."
    )


def format_email_status_message(
    *,
    title: str,
    company: str,
    source: str,
    url: str,
    new_status: str,
    subject: str,
    sender: str,
) -> str:
    status_labels = {
        "contacted": ("📩", "Contacto"),
        "interview": ("📅", "Entrevista"),
        "rejected": ("❌", "Rechazado"),
    }
    icon, label = status_labels.get(new_status, ("🔔", new_status))
    safe_title = html.escape(title, quote=True)
    safe_url = html.escape(url, quote=True) if url else ""
    title_line = f'<b><a href="{safe_url}">{safe_title}</a></b>' if safe_url else f"<b>{safe_title}</b>"
    lines = [
        f"{icon} <b>Actualización automática: {html.escape(label, quote=True)}</b>",
        title_line,
    ]
    meta_parts: list[str] = []
    if company:
        meta_parts.append(html.escape(company, quote=True))
    if source:
        meta_parts.append(html.escape(display_source_name(source), quote=True))
    if meta_parts:
        lines.append(" · ".join(meta_parts))
    lines.append("")
    if sender:
        lines.append(f"👤 <b>De:</b> {html.escape(truncate_text(sender, 120), quote=True)}")
    if subject:
        lines.append(f"✉️ <b>Asunto:</b> {html.escape(truncate_text(subject, 160), quote=True)}")
    return "\n".join(lines)


def format_block_alert_message(
    *,
    url: str,
    status_code: int | None,
    reason: str,
    backoff_seconds: int,
    source: str = "",
) -> str:
    safe_url = html.escape(url, quote=True)
    safe_reason = html.escape(reason, quote=True)
    status_str = str(status_code) if status_code is not None else "N/A"
    title_source = (
        f"{html.escape(display_source_name(source), quote=True)} — "
        if source and source != "workana"
        else ""
    )
    header_prefix = "Job Monitor" if title_source else "Workana Monitor"
    return (
        f"⚠️ <b>{header_prefix}: {title_source}acceso bloqueado / limitado</b>\n"
        f"• <b>Estado HTTP:</b> {status_str}\n"
        f"• <b>Motivo:</b> {safe_reason}\n"
        f"• <b>URL:</b> <code>{safe_url}</code>\n"
        f"• <b>Acción:</b> Backoff exponencial activo (próximo reintento en ~{backoff_seconds}s).\n"
        "<i>Esta alerta tiene cooldown para evitar spam.</i>"
    )


class TelegramNotifier:
    def __init__(
        self,
        config: TelegramConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config
        self._sleep = sleep_fn
        self._client = httpx.Client(
            base_url=TELEGRAM_API_BASE,
            timeout=httpx.Timeout(config.timeout_seconds),
            transport=transport,
        )

    @property
    def is_configured(self) -> bool:
        return bool(self._config.bot_token and self._config.chat_id)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> TelegramNotifier:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def send_html(self, text: str) -> bool:
        if not self.is_configured:
            logger.error(
                "Telegram credentials missing (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)."
            )
            return False

        endpoint = f"/bot{self._config.bot_token}/sendMessage"
        payload = {
            "chat_id": self._config.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }

        max_attempts = max(1, self._config.max_retries)
        for attempt in range(1, max_attempts + 1):
            try:
                response = self._client.post(endpoint, json=payload)
            except httpx.HTTPError as exc:
                delay = self._config.retry_base_seconds * (2 ** (attempt - 1))
                logger.warning(
                    "Telegram network error (attempt %d/%d): %s",
                    attempt,
                    max_attempts,
                    exc,
                )
                if attempt < max_attempts:
                    self._sleep(delay)
                continue

            if response.status_code == 200:
                try:
                    data = response.json()
                    if data.get("ok", True):
                        return True
                    logger.error("Telegram API returned ok=false: %s", data)
                    return False
                except ValueError:
                    return True

            if response.status_code == 429:
                retry_after = self._extract_retry_after(response)
                delay = retry_after if retry_after is not None else (
                    self._config.retry_base_seconds * (2 ** (attempt - 1))
                )
                logger.warning(
                    "Telegram rate limited (429), waiting %.1fs (attempt %d/%d)",
                    delay,
                    attempt,
                    max_attempts,
                )
                if attempt < max_attempts:
                    self._sleep(delay)
                continue

            if 500 <= response.status_code < 600:
                delay = self._config.retry_base_seconds * (2 ** (attempt - 1))
                logger.warning(
                    "Telegram server error HTTP %d (attempt %d/%d): %s",
                    response.status_code,
                    attempt,
                    max_attempts,
                    response.text[:200],
                )
                if attempt < max_attempts:
                    self._sleep(delay)
                continue

            logger.error(
                "Telegram rejected message with HTTP %d: %s",
                response.status_code,
                response.text[:300],
            )
            return False

        logger.error("Failed to send Telegram message after %d attempts.", max_attempts)
        return False

    @staticmethod
    def _extract_retry_after(response: httpx.Response) -> float | None:
        try:
            data = response.json()
            retry_after = data.get("parameters", {}).get("retry_after")
            return float(retry_after) if retry_after is not None else None
        except (ValueError, TypeError, AttributeError):
            return None
