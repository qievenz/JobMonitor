from __future__ import annotations

import email
import imaplib
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from email.message import Message
from email.utils import parseaddr
from typing import Any

from bs4 import BeautifulSoup

from .config import EmailConfig
from .storage import JobStorage
from .telegram import TelegramNotifier, format_email_status_message

logger = logging.getLogger(__name__)

_AUTO_RECEIPT_PATTERNS = (
    "application received",
    "we received your application",
    "we have received your application",
    "thank you for applying",
    "thanks for applying",
    "your application has been submitted",
    "your application was sent",
    "recibimos tu postulacion",
    "recibimos tu solicitud",
    "confirmamos la recepcion",
    "tu postulacion fue enviada",
    "tu postulacion ha sido enviada",
    "gracias por postularte",
    "gracias por aplicar",
    "gracias por tu postulacion",
)

_STRONG_INTERVIEW_PATTERNS = (
    "calendly.com",
    "cal.com/",
    "meet.google.com",
    "zoom.us/j/",
    "teams.microsoft.com/l/meetup",
    "schedule a call",
    "book a call",
    "book a time",
    "agendar una llamada",
    "agendar reunion",
    "agendar una entrevista",
    "coordinar una entrevista",
    "invitacion a entrevista",
)

_INTERVIEW_PATTERNS = (
    "interview",
    "entrevista",
    "screening call",
    "technical interview",
    "hr interview",
    "entrevista tecnica",
    "charla tecnica",
)

_REJECTION_PATTERNS = (
    "unfortunately",
    "not moving forward",
    "not be moving forward",
    "will not be proceeding",
    "decided to pursue other",
    "other candidates whose",
    "regret to inform",
    "position has been filled",
    "role has been filled",
    "no longer considering",
    "lamentamos informarte",
    "lamentablemente",
    "no avanzaremos",
    "no podremos avanzar",
    "no continuar con tu proceso",
    "no continuaremos",
    "no fuiste seleccionado",
    "avanzar con otros candidatos",
    "otro perfil",
    "otra candidatura",
    "puesto ha sido cubierto",
    "vacante ha sido cubierta",
    "posicion ha sido cerrada",
)

_CONTACT_PATTERNS = (
    "next steps",
    "proximos pasos",
    "interested in your profile",
    "nos interesa tu perfil",
    "nos gustaria conversar",
    "me gustaria conversar",
    "tu experiencia",
    "disponibilidad para",
    "quick call",
    "short call",
    "llamada breve",
    "following up on your application",
    "sobre tu postulacion",
    "respecto a tu postulacion",
    "about your application",
    "te contacto por",
    "mensaje nuevo de",
    "sent you a message",
    "new message from",
)

_SOURCE_DOMAINS: dict[str, tuple[str, ...]] = {
    "linkedin": ("linkedin.com",),
    "getonboard": ("getonbrd.com",),
    "workana": ("workana.com",),
    "himalayas": ("himalayas.app",),
    "remoteok": ("remoteok.com", "remoteok.io"),
    "weworkremotely": ("weworkremotely.com",),
}

_KNOWN_ATS_DOMAINS = (
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "myworkdayjobs.com",
    "workday.com",
    "breezy.hr",
    "recruitee.com",
    "smartrecruiters.com",
    "teamtailor.com",
    "bumeran.com",
    "zonajobs.com",
    "computrabajo.com",
    "hire.withgoogle.com",
    "icims.com",
    "jobvite.com",
)

_TITLE_STOPWORDS = frozenset(
    {
        "senior",
        "ssr",
        "sr",
        "jr",
        "junior",
        "mid",
        "semi",
        "lead",
        "staff",
        "principal",
        "developer",
        "engineer",
        "ingeniero",
        "desarrollador",
        "programador",
        "backend",
        "back",
        "frontend",
        "front",
        "fullstack",
        "full",
        "stack",
        "remote",
        "remoto",
        "hybrid",
        "hibrido",
        "software",
        "the",
        "and",
        "for",
        "with",
        "para",
        "con",
        "del",
        "las",
        "los",
        "en",
        "de",
        "la",
        "el",
        "of",
        "in",
        "to",
        "at",
        "on",
        "by",
        "or",
        "as",
        "is",
        "it",
    }
)

_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "applied": frozenset({"contacted", "interview", "rejected"}),
    "contacted": frozenset({"interview", "rejected"}),
    "interview": frozenset({"rejected"}),
}


@dataclass(frozen=True, slots=True)
class EmailRecord:
    message_id: str
    sender: str
    sender_email: str
    subject: str
    body: str


@dataclass(slots=True)
class EmailCheckStats:
    checked: int = 0
    matched: int = 0
    updated: int = 0
    errors: int = 0


def _normalize_text(text: str) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip().lower()


def decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts: list[str] = []
    for chunk, charset in decode_header(value):
        if isinstance(chunk, bytes):
            encoding = charset or "utf-8"
            try:
                parts.append(chunk.decode(encoding, errors="replace"))
            except LookupError:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return " ".join("".join(parts).split())


def extract_text_body(msg: Message, *, max_chars: int = 4000) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            content_type = (part.get_content_type() or "").lower()
            disposition = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in disposition:
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            try:
                decoded = payload.decode(charset, errors="replace")
            except LookupError:
                decoded = payload.decode("utf-8", errors="replace")
            if content_type == "text/plain":
                plain_parts.append(decoded)
            elif content_type == "text/html":
                html_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            try:
                decoded = payload.decode(charset, errors="replace")
            except LookupError:
                decoded = payload.decode("utf-8", errors="replace")
            if (msg.get_content_type() or "").lower() == "text/html":
                html_parts.append(decoded)
            else:
                plain_parts.append(decoded)

    if plain_parts:
        text = " ".join(plain_parts)
    elif html_parts:
        soup = BeautifulSoup(" ".join(html_parts), "html.parser")
        text = soup.get_text(" ", strip=True)
    else:
        text = ""

    return re.sub(r"\s+", " ", text).strip()[:max_chars]


def classify_email_intent(subject: str, body: str) -> str | None:
    norm_subject = _normalize_text(subject)
    norm_body = _normalize_text(body)
    combined = f"{norm_subject} {norm_body}"

    if any(pat in combined for pat in _STRONG_INTERVIEW_PATTERNS):
        return "interview"

    if any(pat in combined for pat in _REJECTION_PATTERNS):
        return "rejected"

    if any(pat in combined for pat in _AUTO_RECEIPT_PATTERNS):
        return None

    if any(pat in combined for pat in _INTERVIEW_PATTERNS):
        return "interview"

    if norm_subject.startswith("re:") or any(pat in combined for pat in _CONTACT_PATTERNS):
        return "contacted"

    return None


def _contains_phrase(phrase: str, haystack: str) -> bool:
    escaped = re.escape(phrase)
    return re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", haystack) is not None


def _distinctive_title_tokens(title: str) -> set[str]:
    norm = _normalize_text(title)
    tokens = re.findall(r"[a-z0-9#.+]+", norm)
    return {
        tok
        for tok in tokens
        if (len(tok) >= 3 or tok in {"c#", "go", "js", "ts", "qa", "bi", "ml", "ai"})
        and tok not in _TITLE_STOPWORDS
    }


def _sender_domain(sender_email: str) -> str:
    if "@" not in sender_email:
        return ""
    return sender_email.rsplit("@", 1)[1].strip().lower()


def _domain_matches(domain: str, suffixes: tuple[str, ...]) -> bool:
    return any(domain == s or domain.endswith(f".{s}") for s in suffixes)


def match_application(
    record: EmailRecord,
    applications: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not applications:
        return None

    norm_subject = _normalize_text(record.subject)
    norm_sender = _normalize_text(f"{record.sender} {record.sender_email}")
    norm_body = _normalize_text(record.body)
    domain = _sender_domain(record.sender_email)
    is_ats_sender = _domain_matches(domain, _KNOWN_ATS_DOMAINS)

    scored: list[tuple[int, dict[str, Any]]] = []
    for app in applications:
        score = 0
        company_norm = _normalize_text(str(app.get("company") or ""))
        company_matched = False
        if len(company_norm) >= 3:
            if _contains_phrase(company_norm, norm_sender) or _contains_phrase(company_norm, norm_subject):
                score += 6
                company_matched = True
            elif _contains_phrase(company_norm, norm_body):
                score += 4
                company_matched = True

        title_tokens = _distinctive_title_tokens(str(app.get("title") or ""))
        matched_title_tokens = sum(
            1 for tok in title_tokens if _contains_phrase(tok, norm_subject) or _contains_phrase(tok, norm_body)
        )
        score += min(matched_title_tokens * 2, 4)

        source_key = str(app.get("source") or "").lower()
        source_domains = _SOURCE_DOMAINS.get(source_key, ())
        source_matched = bool(source_domains and _domain_matches(domain, source_domains))
        if source_matched:
            score += 2
        elif is_ats_sender:
            score += 1

        # Require strong evidence: either company matched, or >=2 distinctive title tokens with platform/ATS sender
        strong_match = company_matched or (matched_title_tokens >= 2 and (source_matched or is_ats_sender))
        if strong_match and score >= 5:
            scored.append((score, app))

    if not scored:
        return None

    scored.sort(key=lambda item: item[0], reverse=True)
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None
    return scored[0][1]


def can_transition(current_status: str, detected_status: str) -> bool:
    return detected_status in _ALLOWED_TRANSITIONS.get(current_status, frozenset())


class EmailTracker:
    """Read-only Gmail IMAP watcher that advances application status on replies."""

    def __init__(
        self,
        config: EmailConfig,
        storage: JobStorage,
        notifier: TelegramNotifier | None = None,
    ) -> None:
        self._config = config
        self._storage = storage
        self._notifier = notifier

    def check_once(self) -> EmailCheckStats:
        stats = EmailCheckStats()
        if not self._config.enabled:
            return stats

        active_apps = self._storage.list_active_applications()
        if not active_apps:
            return stats

        since_date = (
            datetime.now(timezone.utc) - timedelta(days=self._config.lookback_days)
        ).strftime("%d-%b-%Y")

        imap: imaplib.IMAP4_SSL | None = None
        last_error = ""
        try:
            imap = imaplib.IMAP4_SSL(self._config.host, self._config.port, timeout=20)
            imap.login(self._config.user, self._config.password)
            imap.select(self._config.mailbox, readonly=True)

            status, data = imap.search(None, "SINCE", since_date)
            if status != "OK" or not data or not data[0]:
                return stats

            msg_ids = data[0].split()[-50:]
            for raw_num in msg_ids:
                try:
                    fetch_status, msg_data = imap.fetch(raw_num, "(RFC822)")
                    if fetch_status != "OK" or not msg_data:
                        continue
                    raw_bytes = None
                    for item in msg_data:
                        if isinstance(item, tuple) and len(item) >= 2:
                            raw_bytes = item[1]
                            break
                    if not raw_bytes:
                        continue

                    parsed = email.message_from_bytes(raw_bytes)
                    message_id = decode_mime_header(parsed.get("Message-ID")).strip()
                    if not message_id:
                        subject_tmp = decode_mime_header(parsed.get("Subject"))
                        date_tmp = decode_mime_header(parsed.get("Date"))
                        message_id = f"synthetic:{subject_tmp}:{date_tmp}"

                    if self._storage.is_email_processed(message_id):
                        continue

                    stats.checked += 1
                    sender_raw = decode_mime_header(parsed.get("From"))
                    _, sender_addr = parseaddr(sender_raw)
                    subject = decode_mime_header(parsed.get("Subject"))
                    body = extract_text_body(parsed)

                    record = EmailRecord(
                        message_id=message_id,
                        sender=sender_raw,
                        sender_email=sender_addr.lower(),
                        subject=subject,
                        body=body,
                    )

                    intent = classify_email_intent(record.subject, record.body)
                    if intent is None:
                        self._storage.mark_email_processed(message_id, detected_status="")
                        continue

                    matched_app = match_application(record, active_apps)
                    if matched_app is None:
                        self._storage.mark_email_processed(message_id, detected_status=intent)
                        continue

                    stats.matched += 1
                    app_id = int(matched_app["id"])
                    current_status = str(matched_app["status"])

                    if not can_transition(current_status, intent):
                        self._storage.mark_email_processed(
                            message_id,
                            matched_app_id=app_id,
                            detected_status=intent,
                        )
                        continue

                    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                    updates: dict[str, Any] = {"status": intent}
                    if intent == "contacted" and not matched_app.get("contacted_at"):
                        updates["contacted_at"] = today
                    elif intent == "interview" and not matched_app.get("interview_at"):
                        updates["interview_at"] = today

                    self._storage.update_application(app_id, updates)
                    matched_app["status"] = intent
                    self._storage.mark_email_processed(
                        message_id,
                        matched_app_id=app_id,
                        detected_status=intent,
                    )
                    stats.updated += 1
                    logger.info(
                        "Email updated application id=%d (%r): %s -> %s",
                        app_id,
                        matched_app.get("title"),
                        current_status,
                        intent,
                    )

                    if self._config.notify_telegram and self._notifier is not None:
                        alert = format_email_status_message(
                            title=str(matched_app.get("title") or ""),
                            company=str(matched_app.get("company") or ""),
                            source=str(matched_app.get("source") or ""),
                            url=str(matched_app.get("url") or ""),
                            new_status=intent,
                            subject=record.subject,
                            sender=record.sender,
                        )
                        self._notifier.send_html(alert)
                except Exception as exc:
                    stats.errors += 1
                    logger.warning("Error processing email item: %s", exc)
        except Exception as exc:
            stats.errors += 1
            last_error = str(exc)
            logger.error("Gmail IMAP check failed: %s", exc)
        finally:
            if imap is not None:
                try:
                    imap.logout()
                except Exception:
                    pass
            self._storage.save_email_status(
                {
                    "last_check_at": datetime.now(timezone.utc).isoformat(),
                    "checked": stats.checked,
                    "matched": stats.matched,
                    "updated": stats.updated,
                    "errors": stats.errors,
                    "last_error": last_error,
                }
            )

        return stats
