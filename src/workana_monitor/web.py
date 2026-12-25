from __future__ import annotations

import json
import logging
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from .config import DEFAULT_OLLAMA_PROFILE, MonitorConfig, OllamaConfig, apply_web_config, export_web_config
from .llm_filter import OllamaJobFilter, list_ollama_models
from .models import Job
from .monitor import RunOptions
from .scheduler import AVAILABLE_TIMEZONES
from .sources import SOURCE_DISPLAY_NAMES, SUPPORTED_SOURCES, normalize_source_name
from .sources.linkedin import build_linkedin_search_url
from .storage import JobStorage
from .web_ui import WEB_UI_HTML

logger = logging.getLogger(__name__)

_SOURCE_ORDER = (
    "linkedin",
    "getonboard",
    "workana",
    "himalayas",
    "remoteok",
    "weworkremotely",
)

VALID_APPLICATION_STATUSES = frozenset(
    {
        "to_apply",
        "applied",
        "contacted",
        "interview",
        "offer",
        "skipped",
        "rejected",
    }
)


class ConfigWebServer:
    """Lightweight stdlib HTTP server exposing the per-source configuration UI and JSON API."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        base_config: MonitorConfig,
        storage: JobStorage,
        get_current_config: Callable[[], MonitorConfig],
        on_config_updated: Callable[[MonitorConfig], None],
        on_trigger_cycle: Callable[[], None] | None = None,
        on_trigger_cycle_with_options: Callable[[RunOptions], None] | None = None,
        on_cancel_cycle: Callable[[], bool] | None = None,
        get_status: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self._host = host
        self._port = port
        self._base_config = base_config
        self._storage = storage
        self._get_current_config = get_current_config
        self._on_config_updated = on_config_updated
        self._on_trigger_cycle = on_trigger_cycle
        self._on_trigger_cycle_with_options = on_trigger_cycle_with_options
        self._on_cancel_cycle = on_cancel_cycle
        self._get_status = get_status or (lambda: {"running": False, "phase": "idle"})
        self._lock = threading.RLock()
        self._server = ThreadingHTTPServer((host, port), self._build_handler())
        self._server.daemon_threads = True
        self._thread: threading.Thread | None = None

    @property
    def server_port(self) -> int:
        return int(self._server.server_address[1])

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="jobmonitor-web",
            daemon=True,
        )
        self._thread.start()
        logger.info("Web UI listening on http://%s:%d", self._host, self.server_port)

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def _ordered_sources(self) -> list[dict[str, str]]:
        seen: set[str] = set()
        ordered: list[dict[str, str]] = []
        for src in _SOURCE_ORDER:
            if src in SUPPORTED_SOURCES:
                seen.add(src)
                ordered.append(
                    {"id": src, "display_name": SOURCE_DISPLAY_NAMES.get(src, src.title())}
                )
        for src in sorted(SUPPORTED_SOURCES):
            if src not in seen:
                ordered.append(
                    {"id": src, "display_name": SOURCE_DISPLAY_NAMES.get(src, src.title())}
                )
        return ordered

    def _build_handler(self) -> type[BaseHTTPRequestHandler]:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                logger.debug("WebUI %s - " + format, self.address_string(), *args)

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _send_html(self, html_text: str) -> None:
                body = html_text.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _read_json_body(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0:
                    return {}
                if length > 1_000_000:
                    raise ValueError("Request body too large.")
                raw = self.rfile.read(length).decode("utf-8")
                parsed = json.loads(raw)
                if not isinstance(parsed, dict):
                    raise ValueError("Expected JSON object.")
                return parsed

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path

                if path in {"/", "/index.html"}:
                    self._send_html(WEB_UI_HTML)
                    return

                if path == "/api/health":
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return

                if path == "/api/status":
                    self._send_json(HTTPStatus.OK, {"status": owner._get_status()})
                    return

                if path == "/api/config":
                    with owner._lock:
                        cfg = owner._get_current_config()
                        email_state = owner._storage.get_email_status()
                        payload = {
                            "sources": owner._ordered_sources(),
                            "timezones": list(AVAILABLE_TIMEZONES),
                            "config": export_web_config(cfg),
                            "has_override": owner._storage.get_web_config() is not None,
                            "stats": owner._storage.get_source_stats(),
                            "default_ollama_profile": DEFAULT_OLLAMA_PROFILE,
                            "email_status": {
                                "enabled": cfg.email.enabled,
                                "host": cfg.email.host,
                                "mailbox": cfg.email.mailbox,
                                "last_check_at": email_state.get("last_check_at", ""),
                                "checked": email_state.get("checked", 0),
                                "matched": email_state.get("matched", 0),
                                "updated": email_state.get("updated", 0),
                                "last_error": email_state.get("last_error", ""),
                            },
                        }
                    self._send_json(HTTPStatus.OK, payload)
                    return

                if path == "/api/jobs":
                    qs = parse_qs(parsed.query)
                    source = (qs.get("source") or [""])[0].strip() or None
                    status = (qs.get("status") or [""])[0].strip() or None
                    try:
                        limit = int((qs.get("limit") or ["50"])[0])
                    except ValueError:
                        limit = 50
                    jobs = owner._storage.list_recent_jobs(
                        limit=limit,
                        source=source,
                        status=status,
                    )
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "jobs": jobs,
                            "stats": owner._storage.get_source_stats(),
                        },
                    )
                    return

                if path == "/api/applications":
                    qs = parse_qs(parsed.query)
                    status = (qs.get("status") or [""])[0].strip() or None
                    source = (qs.get("source") or [""])[0].strip() or None
                    query = (qs.get("q") or [""])[0].strip() or None
                    apps = owner._storage.list_applications(
                        status=status,
                        source=source,
                        query=query,
                    )
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "applications": apps,
                            "counts": owner._storage.get_application_counts(),
                            "untracked_seeded": owner._storage.count_untracked_jobs(("seeded",)),
                        },
                    )
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

            def _parse_app_id(self, path: str) -> int | None:
                prefix = "/api/applications/"
                if not path.startswith(prefix):
                    return None
                raw_id = path[len(prefix):].strip("/")
                if not raw_id.isdigit():
                    return None
                return int(raw_id)

            def do_PUT(self) -> None:
                parsed = urlparse(self.path)
                app_id = self._parse_app_id(parsed.path)
                if app_id is not None:
                    try:
                        body = self._read_json_body()
                        if "status" in body and str(body["status"]).strip() not in VALID_APPLICATION_STATUSES:
                            raise ValueError(f"Estado inválido: {body['status']!r}")
                        updated = owner._storage.update_application(app_id, body)
                    except (ValueError, json.JSONDecodeError) as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                        return
                    if updated is None:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Application not found"})
                        return
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "application": updated,
                            "counts": owner._storage.get_application_counts(),
                        },
                    )
                    return

                if parsed.path != "/api/config":
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                    return
                try:
                    body = self._read_json_body()
                    with owner._lock:
                        new_cfg = apply_web_config(owner._base_config, body)
                        exported = export_web_config(new_cfg)
                        owner._storage.save_web_config(exported)
                        owner._on_config_updated(new_cfg)
                except (ValueError, KeyError, json.JSONDecodeError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                self._send_json(HTTPStatus.OK, {"ok": True, "config": exported})

            def do_DELETE(self) -> None:
                parsed = urlparse(self.path)
                app_id = self._parse_app_id(parsed.path)
                if app_id is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                    return
                deleted = owner._storage.delete_application(app_id)
                if not deleted:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Application not found"})
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "counts": owner._storage.get_application_counts()},
                )

            def do_POST(self) -> None:
                parsed = urlparse(self.path)

                if parsed.path == "/api/applications/import-jobs":
                    try:
                        body = self._read_json_body()
                        include_seeded = bool(body.get("include_seeded", True))
                        imported = owner._storage.sync_jobs_to_applications(
                            include_seeded=include_seeded
                        )
                    except (ValueError, json.JSONDecodeError) as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                        return
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "imported": imported,
                            "counts": owner._storage.get_application_counts(),
                            "untracked_seeded": owner._storage.count_untracked_jobs(("seeded",)),
                        },
                    )
                    return

                if parsed.path == "/api/applications":
                    try:
                        body = self._read_json_body()
                        title = str(body.get("title") or "").strip()
                        if not title:
                            raise ValueError("El título es obligatorio.")
                        status = str(body.get("status") or "to_apply").strip()
                        if status not in VALID_APPLICATION_STATUSES:
                            raise ValueError(f"Estado inválido: {status!r}")
                        created = owner._storage.upsert_application(
                            job_slug=body.get("job_slug"),
                            title=title,
                            company=str(body.get("company") or ""),
                            source=str(body.get("source") or "manual"),
                            url=str(body.get("url") or ""),
                            status=status,
                            reason=str(body.get("reason") or ""),
                            notes=str(body.get("notes") or ""),
                            applied_at=str(body.get("applied_at") or ""),
                            contacted_at=str(body.get("contacted_at") or ""),
                            interview_at=str(body.get("interview_at") or ""),
                            budget=str(body.get("budget") or ""),
                            location=str(body.get("location") or ""),
                            modality=str(body.get("modality") or ""),
                            matched_keywords=str(body.get("matched_keywords") or ""),
                            posted_date=str(body.get("posted_date") or ""),
                        )
                    except (ValueError, json.JSONDecodeError) as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                        return
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "application": created,
                            "counts": owner._storage.get_application_counts(),
                            "untracked_seeded": owner._storage.count_untracked_jobs(("seeded",)),
                        },
                    )
                    return

                if parsed.path == "/api/config/reset":
                    with owner._lock:
                        owner._storage.clear_web_config()
                        owner._on_config_updated(owner._base_config)
                        exported = export_web_config(owner._base_config)
                    self._send_json(HTTPStatus.OK, {"ok": True, "config": exported})
                    return

                if parsed.path == "/api/linkedin-url":
                    try:
                        body = self._read_json_body()
                        url = build_linkedin_search_url(
                            keywords=str(body.get("keywords") or ""),
                            location=str(body.get("location") or ""),
                            modality=str(body.get("modality") or "remote"),
                            time_range=str(body.get("time_range") or "r86400"),
                            start=int(body.get("start") or 0),
                        )
                    except (ValueError, json.JSONDecodeError) as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                        return
                    self._send_json(HTTPStatus.OK, {"url": url})
                    return

                if parsed.path == "/api/ollama/models":
                    try:
                        body = self._read_json_body()
                        url = str(body.get("url") or "").strip()
                        models = list_ollama_models(url)
                    except ValueError as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                        return
                    except Exception as exc:
                        self._send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": f"No se pudo conectar a Ollama: {exc}"})
                        return
                    self._send_json(HTTPStatus.OK, {"ok": True, "models": models})
                    return

                if parsed.path == "/api/ollama/test":
                    try:
                        body = self._read_json_body()
                        raw_ol = body.get("ollama") or {}
                        raw_job = body.get("job") or {}
                        url = str(raw_ol.get("url") or "").strip()
                        model = str(raw_ol.get("model") or "qwen3.5:4b").strip()
                        if not url:
                            raise ValueError("La URL de Ollama es obligatoria.")
                        test_cfg = OllamaConfig(
                            enabled=True,
                            url=url,
                            model=model,
                            timeout_seconds=max(10.0, float(raw_ol.get("timeout_seconds") or 90.0)),
                            min_score=max(0, min(100, int(raw_ol.get("min_score") if raw_ol.get("min_score") not in (None, "") else 50))),
                            fail_open=False,
                            max_description_chars=max(500, min(12000, int(raw_ol.get("max_description_chars") or 3500))),
                            num_ctx=max(1024, min(32768, int(raw_ol.get("num_ctx") or 4096))),
                            profile=str(raw_ol.get("profile") or DEFAULT_OLLAMA_PROFILE).strip(),
                        )
                        sample_job = Job(
                            slug="ui-test",
                            url="https://example.com/ui-test",
                            title=str(raw_job.get("title") or "").strip() or "Oferta de prueba",
                            budget=str(raw_job.get("budget") or "No especificado").strip(),
                            bids_count=None,
                            bids_raw="",
                            has_verified_payment=False,
                            is_hourly=False,
                            skills=(),
                            description=str(raw_job.get("description") or "").strip(),
                            posted_date="",
                            country=str(raw_job.get("location") or "").strip(),
                            language="",
                            source="linkedin",
                            is_remote=True,
                        )
                    except (ValueError, TypeError, json.JSONDecodeError) as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                        return

                    t0 = time.monotonic()
                    with OllamaJobFilter(test_cfg) as flt:
                        verdict = flt.evaluate(sample_job)
                    elapsed = round(time.monotonic() - t0, 2)
                    if verdict is None:
                        self._send_json(
                            HTTPStatus.BAD_GATEWAY,
                            {
                                "ok": False,
                                "elapsed_seconds": elapsed,
                                "error": "Ollama no devolvió un veredicto válido (revisá URL, modelo o timeout).",
                            },
                        )
                        return
                    passes = verdict.accepted and verdict.score >= test_cfg.min_score
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "elapsed_seconds": elapsed,
                            "passes": passes,
                            "verdict": {
                                "decision": verdict.decision,
                                "score": verdict.score,
                                "reasons": list(verdict.reasons),
                            },
                        },
                    )
                    return

                if parsed.path == "/api/run-now":
                    current_status = owner._get_status()
                    if current_status.get("running"):
                        self._send_json(
                            HTTPStatus.CONFLICT,
                            {
                                "ok": False,
                                "running": True,
                                "error": "Ya hay una ejecución en curso.",
                                "status": current_status,
                            },
                        )
                        return
                    try:
                        body = self._read_json_body()
                        raw_sources = body.get("sources")
                        selected_sources: tuple[str, ...] | None = None
                        if isinstance(raw_sources, list) and raw_sources:
                            cleaned: list[str] = []
                            for raw_s in raw_sources:
                                norm_s = normalize_source_name(str(raw_s))
                                if norm_s not in SUPPORTED_SOURCES:
                                    raise ValueError(f"Fuente inválida: {raw_s!r}")
                                if norm_s not in cleaned:
                                    cleaned.append(norm_s)
                            selected_sources = tuple(cleaned)
                        run_opts = RunOptions(
                            sources=selected_sources,
                            dry_run=bool(body.get("dry_run", False)),
                            skip_llm=bool(body.get("skip_llm", False)),
                            skip_email=bool(body.get("skip_email", False)),
                        )
                    except (ValueError, TypeError, json.JSONDecodeError) as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                        return
                    if owner._on_trigger_cycle_with_options is not None:
                        owner._on_trigger_cycle_with_options(run_opts)
                    elif owner._on_trigger_cycle is not None:
                        owner._on_trigger_cycle()
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "running": True,
                            "options": {
                                "sources": list(run_opts.sources) if run_opts.sources else [],
                                "dry_run": run_opts.dry_run,
                                "skip_llm": run_opts.skip_llm,
                                "skip_email": run_opts.skip_email,
                            },
                            "status": owner._get_status(),
                        },
                    )
                    return

                if parsed.path == "/api/run-cancel":
                    cancelled = (
                        bool(owner._on_cancel_cycle())
                        if owner._on_cancel_cycle is not None
                        else False
                    )
                    if not cancelled:
                        self._send_json(
                            HTTPStatus.CONFLICT,
                            {
                                "ok": False,
                                "error": "No hay ninguna ejecución activa para cancelar.",
                            },
                        )
                        return
                    self._send_json(
                        HTTPStatus.OK,
                        {"ok": True, "cancelling": True, "status": owner._get_status()},
                    )
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        return Handler
