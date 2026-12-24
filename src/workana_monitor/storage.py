from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import Job


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobStorage:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        if str(db_path) != ":memory:":
            db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_slug TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    search_name TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'workana',
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    bids_count INTEGER,
                    notified INTEGER NOT NULL DEFAULT 0,
                    filter_status TEXT NOT NULL DEFAULT 'pending'
                )
                """
            )
            columns = {
                str(row["name"])
                for row in self._conn.execute("PRAGMA table_info(jobs)").fetchall()
            }
            if "source" not in columns:
                self._conn.execute(
                    "ALTER TABLE jobs ADD COLUMN source TEXT NOT NULL DEFAULT 'workana'"
                )
            for col_name in (
                "company",
                "budget",
                "location",
                "modality",
                "matched_keywords",
                "posted_date",
                "reject_reason",
            ):
                if col_name not in columns:
                    self._conn.execute(
                        f"ALTER TABLE jobs ADD COLUMN {col_name} TEXT NOT NULL DEFAULT ''"
                    )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS monitor_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS applications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_slug TEXT UNIQUE,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'manual',
                    url TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'to_apply',
                    reason TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    applied_at TEXT NOT NULL DEFAULT '',
                    contacted_at TEXT NOT NULL DEFAULT '',
                    interview_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    budget TEXT NOT NULL DEFAULT '',
                    location TEXT NOT NULL DEFAULT '',
                    modality TEXT NOT NULL DEFAULT '',
                    matched_keywords TEXT NOT NULL DEFAULT '',
                    posted_date TEXT NOT NULL DEFAULT ''
                )
                """
            )
            app_columns = {
                str(row["name"])
                for row in self._conn.execute("PRAGMA table_info(applications)").fetchall()
            }
            for col_name in (
                "budget",
                "location",
                "modality",
                "matched_keywords",
                "posted_date",
            ):
                if col_name not in app_columns:
                    self._conn.execute(
                        f"ALTER TABLE applications ADD COLUMN {col_name} TEXT NOT NULL DEFAULT ''"
                    )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS processed_emails (
                    message_id TEXT PRIMARY KEY,
                    processed_at TEXT NOT NULL,
                    matched_app_id INTEGER,
                    detected_status TEXT NOT NULL DEFAULT ''
                )
                """
            )
        self.sync_jobs_to_applications(include_seeded=False)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> JobStorage:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def get_state(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM monitor_state WHERE key = ?",
                (key,),
            ).fetchone()
            return str(row["value"]) if row else None

    def set_state(self, key: str, value: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO monitor_state (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def delete_state(self, key: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM monitor_state WHERE key = ?",
                (key,),
            )

    def get_web_config(self) -> dict[str, Any] | None:
        raw = self.get_state("web_config_override")
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None

    def save_web_config(self, payload: dict[str, Any]) -> None:
        self.set_state("web_config_override", json.dumps(payload, ensure_ascii=False))

    def clear_web_config(self) -> None:
        self.delete_state("web_config_override")

    def is_initialized(self) -> bool:
        with self._lock:
            if self.get_state("initialized") == "1":
                return True
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM jobs").fetchone()
            return bool(row and row["cnt"] > 0)

    def mark_initialized(self) -> None:
        self.set_state("initialized", "1")

    def is_source_initialized(self, source: str) -> bool:
        with self._lock:
            key = f"source_initialized:{source}"
            if self.get_state(key) == "1":
                return True
            row = self._conn.execute(
                "SELECT 1 FROM jobs WHERE source = ? LIMIT 1",
                (source,),
            ).fetchone()
            return row is not None

    def mark_source_initialized(self, source: str) -> None:
        self.set_state(f"source_initialized:{source}", "1")
        self.set_state("initialized", "1")

    def get_job(self, job_slug: str) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM jobs WHERE job_slug = ?",
                (job_slug,),
            ).fetchone()

    def has_job(self, job_slug: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM jobs WHERE job_slug = ?",
                (job_slug,),
            ).fetchone()
            return row is not None

    def upsert_seen_job(
        self,
        job: Job,
        *,
        notified: bool = False,
        filter_status: str = "pending",
        matched_keywords: tuple[str, ...] = (),
        reject_reason: str | None = None,
    ) -> bool:
        """Insert a new job or update last_seen_at/bids_count and metadata. Returns True if newly inserted."""
        now = _utc_now_iso()
        company = (job.company or job.author_name or "").strip()
        budget = (job.budget or "").strip()
        location = (job.country or "").strip()
        modality = (job.employment_type or "").strip()
        if not modality and job.source in {"himalayas", "remoteok", "weworkremotely", "getonboard", "linkedin"}:
            modality = "Remote" if job.is_remote else ""
        kw_str = ", ".join(k.strip() for k in matched_keywords if k.strip())
        posted = (job.posted_date or "").strip()

        with self._lock:
            existing = self.get_job(job.slug)
            if existing is None:
                with self._conn:
                    self._conn.execute(
                        """
                        INSERT INTO jobs (
                            job_slug, url, title, search_name, source,
                            first_seen_at, last_seen_at, bids_count,
                            notified, filter_status,
                            company, budget, location, modality, matched_keywords, posted_date, reject_reason
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            job.slug,
                            job.url,
                            job.title,
                            job.search_name,
                            job.source,
                            now,
                            now,
                            job.bids_count,
                            1 if notified else 0,
                            filter_status,
                            company,
                            budget,
                            location,
                            modality,
                            kw_str,
                            posted,
                            (reject_reason or "").strip(),
                        ),
                    )
                return True

            with self._conn:
                self._conn.execute(
                    """
                    UPDATE jobs
                    SET last_seen_at = ?,
                        bids_count = COALESCE(?, bids_count),
                        company = CASE WHEN ? != '' THEN ? ELSE company END,
                        budget = CASE WHEN ? != '' THEN ? ELSE budget END,
                        location = CASE WHEN ? != '' THEN ? ELSE location END,
                        modality = CASE WHEN ? != '' THEN ? ELSE modality END,
                        matched_keywords = CASE WHEN ? != '' THEN ? ELSE matched_keywords END,
                        posted_date = CASE WHEN ? != '' THEN ? ELSE posted_date END,
                        reject_reason = CASE WHEN ? IS NOT NULL THEN ? ELSE reject_reason END
                    WHERE job_slug = ?
                    """,
                    (
                        now,
                        job.bids_count,
                        company,
                        company,
                        budget,
                        budget,
                        location,
                        location,
                        modality,
                        modality,
                        kw_str,
                        kw_str,
                        posted,
                        posted,
                        reject_reason,
                        (reject_reason or "").strip(),
                        job.slug,
                    ),
                )
            return False

    def mark_notified(self, job_slug: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                UPDATE jobs
                SET notified = 1, filter_status = 'notified', last_seen_at = ?
                WHERE job_slug = ?
                """,
                (_utc_now_iso(), job_slug),
            )

    def mark_filter_status(
        self,
        job_slug: str,
        status: str,
        *,
        reject_reason: str | None = None,
    ) -> None:
        with self._lock, self._conn:
            if reject_reason is None:
                self._conn.execute(
                    """
                    UPDATE jobs
                    SET filter_status = ?, last_seen_at = ?
                    WHERE job_slug = ?
                    """,
                    (status, _utc_now_iso(), job_slug),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE jobs
                    SET filter_status = ?, reject_reason = ?, last_seen_at = ?
                    WHERE job_slug = ?
                    """,
                    (status, reject_reason.strip(), _utc_now_iso(), job_slug),
                )

    def can_send_block_alert(
        self,
        cooldown_seconds: int,
        now: datetime | None = None,
        *,
        source: str | None = None,
    ) -> bool:
        current = now or datetime.now(timezone.utc)
        key = f"last_block_alert_at:{source}" if source else "last_block_alert_at"
        raw_last = self.get_state(key)
        if not raw_last:
            return True
        try:
            last_dt = datetime.fromisoformat(raw_last)
        except ValueError:
            return True
        return (current - last_dt).total_seconds() >= cooldown_seconds

    def record_block_alert(
        self,
        now: datetime | None = None,
        *,
        source: str | None = None,
    ) -> None:
        current = now or datetime.now(timezone.utc)
        key = f"last_block_alert_at:{source}" if source else "last_block_alert_at"
        self.set_state(key, current.isoformat())

    def count_jobs(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM jobs").fetchone()
            return int(row["cnt"]) if row else 0

    def list_recent_jobs(
        self,
        *,
        limit: int = 50,
        source: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if source:
            clauses.append("source = ?")
            params.append(source)
        if status:
            clauses.append("filter_status = ?")
            params.append(status)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 200)))
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT j.job_slug, j.url, j.title, j.search_name, j.source,
                       j.first_seen_at, j.last_seen_at, j.bids_count,
                       j.notified, j.filter_status,
                       j.company, j.budget, j.location, j.modality,
                       j.matched_keywords, j.posted_date, j.reject_reason,
                       a.id AS app_id, a.status AS app_status,
                       a.reason AS app_reason
                FROM jobs j
                LEFT JOIN applications a ON a.job_slug = j.job_slug
                {where_sql.replace('source =', 'j.source =').replace('filter_status =', 'j.filter_status =')}
                ORDER BY j.first_seen_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [dict(row) for row in rows]

    def ensure_application_from_job(
        self,
        job: Job,
        *,
        matched_keywords: tuple[str, ...] = (),
        status: str = "to_apply",
    ) -> bool:
        """Create an application row for a matched job if not yet tracked. Never overwrites user state."""
        now = _utc_now_iso()
        company = (job.company or job.author_name or "").strip()
        budget = (job.budget or "").strip()
        location = (job.country or "").strip()
        modality = (job.employment_type or "").strip()
        if not modality and job.source in {"himalayas", "remoteok", "weworkremotely", "getonboard", "linkedin"}:
            modality = "Remote" if job.is_remote else ""
        kw_str = ", ".join(k.strip() for k in matched_keywords if k.strip())
        posted = (job.posted_date or "").strip()

        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                INSERT OR IGNORE INTO applications (
                    job_slug, title, company, source, url,
                    status, reason, notes,
                    applied_at, contacted_at, interview_at, updated_at,
                    budget, location, modality, matched_keywords, posted_date
                )
                VALUES (?, ?, ?, ?, ?, ?, '', '', '', '', '', ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.slug,
                    job.title,
                    company,
                    job.source,
                    job.url,
                    status,
                    now,
                    budget,
                    location,
                    modality,
                    kw_str,
                    posted,
                ),
            )
            if cur.rowcount > 0:
                return True
            self._conn.execute(
                """
                UPDATE applications
                SET company = CASE WHEN company = '' THEN ? ELSE company END,
                    budget = CASE WHEN budget = '' THEN ? ELSE budget END,
                    location = CASE WHEN location = '' THEN ? ELSE location END,
                    modality = CASE WHEN modality = '' THEN ? ELSE modality END,
                    matched_keywords = CASE WHEN matched_keywords = '' THEN ? ELSE matched_keywords END,
                    posted_date = CASE WHEN posted_date = '' THEN ? ELSE posted_date END
                WHERE job_slug = ?
                """,
                (company, budget, location, modality, kw_str, posted, job.slug),
            )
            return False

    def sync_jobs_to_applications(self, *, include_seeded: bool = False) -> int:
        """Backfill accepted (and optionally seeded) jobs into applications without overwriting existing rows."""
        statuses = ("notified", "pending", "seeded") if include_seeded else ("notified", "pending")
        placeholders = ", ".join("?" for _ in statuses)
        with self._lock, self._conn:
            cur = self._conn.execute(
                f"""
                INSERT OR IGNORE INTO applications (
                    job_slug, title, company, source, url,
                    status, reason, notes,
                    applied_at, contacted_at, interview_at, updated_at,
                    budget, location, modality, matched_keywords, posted_date
                )
                SELECT
                    j.job_slug, j.title, j.company, j.source, j.url,
                    'to_apply', '', '',
                    '', '', '', j.first_seen_at,
                    j.budget, j.location, j.modality, j.matched_keywords, j.posted_date
                FROM jobs j
                WHERE j.filter_status IN ({placeholders})
                  AND NOT EXISTS (
                      SELECT 1 FROM applications a WHERE a.job_slug = j.job_slug
                  )
                """,
                statuses,
            )
            return int(cur.rowcount or 0)

    def count_untracked_jobs(self, statuses: tuple[str, ...] = ("seeded",)) -> int:
        if not statuses:
            return 0
        placeholders = ", ".join("?" for _ in statuses)
        with self._lock:
            row = self._conn.execute(
                f"""
                SELECT COUNT(*) AS cnt
                FROM jobs j
                WHERE j.filter_status IN ({placeholders})
                  AND NOT EXISTS (
                      SELECT 1 FROM applications a WHERE a.job_slug = j.job_slug
                  )
                """,
                statuses,
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def get_source_stats(self) -> dict[str, dict[str, int]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT source, filter_status, COUNT(*) AS cnt
                FROM jobs
                GROUP BY source, filter_status
                """
            ).fetchall()
        stats: dict[str, dict[str, int]] = {}
        for row in rows:
            src = str(row["source"])
            st = str(row["filter_status"])
            cnt = int(row["cnt"])
            bucket = stats.setdefault(
                src, {"total": 0, "notified": 0, "filtered_out": 0, "seeded": 0, "pending": 0}
            )
            bucket["total"] += cnt
            if st in bucket:
                bucket[st] += cnt
        return stats

    def list_applications(
        self,
        *,
        status: str | None = None,
        source: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if source:
            clauses.append("source = ?")
            params.append(source)
        if query:
            like = f"%{query.strip()}%"
            clauses.append(
                "(title LIKE ? OR company LIKE ? OR reason LIKE ? OR notes LIKE ? OR matched_keywords LIKE ? OR location LIKE ?)"
            )
            params.extend([like, like, like, like, like, like])
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT id, job_slug, title, company, source, url,
                       status, reason, notes,
                       applied_at, contacted_at, interview_at, updated_at,
                       budget, location, modality, matched_keywords, posted_date
                FROM applications
                {where_sql}
                ORDER BY updated_at DESC, id DESC
                """,
                params,
            ).fetchall()
            return [dict(row) for row in rows]

    def get_application_counts(self) -> dict[str, int]:
        counts = {
            "total": 0,
            "to_apply": 0,
            "applied": 0,
            "contacted": 0,
            "interview": 0,
            "offer": 0,
            "skipped": 0,
            "rejected": 0,
        }
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM applications GROUP BY status"
            ).fetchall()
        for row in rows:
            st = str(row["status"])
            cnt = int(row["cnt"])
            counts["total"] += cnt
            if st in counts:
                counts[st] = cnt
        return counts

    def get_application(self, app_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT id, job_slug, title, company, source, url,
                       status, reason, notes,
                       applied_at, contacted_at, interview_at, updated_at,
                       budget, location, modality, matched_keywords, posted_date
                FROM applications
                WHERE id = ?
                """,
                (app_id,),
            ).fetchone()
            return dict(row) if row else None

    def upsert_application(
        self,
        *,
        title: str,
        company: str = "",
        source: str = "manual",
        url: str = "",
        status: str = "to_apply",
        reason: str = "",
        notes: str = "",
        applied_at: str = "",
        contacted_at: str = "",
        interview_at: str = "",
        job_slug: str | None = None,
        budget: str = "",
        location: str = "",
        modality: str = "",
        matched_keywords: str = "",
        posted_date: str = "",
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        slug = (job_slug or "").strip() or None
        with self._lock, self._conn:
            if slug is not None:
                existing = self._conn.execute(
                    "SELECT id FROM applications WHERE job_slug = ?",
                    (slug,),
                ).fetchone()
                if existing is not None:
                    app_id = int(existing["id"])
                    self._conn.execute(
                        """
                        UPDATE applications
                        SET title = ?, company = ?, source = ?, url = ?,
                            status = ?, reason = ?, notes = ?,
                            applied_at = ?, contacted_at = ?, interview_at = ?,
                            budget = CASE WHEN ? != '' THEN ? ELSE budget END,
                            location = CASE WHEN ? != '' THEN ? ELSE location END,
                            modality = CASE WHEN ? != '' THEN ? ELSE modality END,
                            matched_keywords = CASE WHEN ? != '' THEN ? ELSE matched_keywords END,
                            posted_date = CASE WHEN ? != '' THEN ? ELSE posted_date END,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            title.strip(),
                            company.strip(),
                            source.strip() or "manual",
                            url.strip(),
                            status.strip() or "to_apply",
                            reason.strip(),
                            notes.strip(),
                            applied_at.strip(),
                            contacted_at.strip(),
                            interview_at.strip(),
                            budget.strip(),
                            budget.strip(),
                            location.strip(),
                            location.strip(),
                            modality.strip(),
                            modality.strip(),
                            matched_keywords.strip(),
                            matched_keywords.strip(),
                            posted_date.strip(),
                            posted_date.strip(),
                            now,
                            app_id,
                        ),
                    )
                    result = self.get_application(app_id)
                    assert result is not None
                    return result

            cur = self._conn.execute(
                """
                INSERT INTO applications (
                    job_slug, title, company, source, url,
                    status, reason, notes,
                    applied_at, contacted_at, interview_at, updated_at,
                    budget, location, modality, matched_keywords, posted_date
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    slug,
                    title.strip(),
                    company.strip(),
                    source.strip() or "manual",
                    url.strip(),
                    status.strip() or "to_apply",
                    reason.strip(),
                    notes.strip(),
                    applied_at.strip(),
                    contacted_at.strip(),
                    interview_at.strip(),
                    now,
                    budget.strip(),
                    location.strip(),
                    modality.strip(),
                    matched_keywords.strip(),
                    posted_date.strip(),
                ),
            )
            app_id = int(cur.lastrowid)
        result = self.get_application(app_id)
        assert result is not None
        return result

    def update_application(self, app_id: int, fields: dict[str, Any]) -> dict[str, Any] | None:
        allowed = (
            "title",
            "company",
            "source",
            "url",
            "status",
            "reason",
            "notes",
            "applied_at",
            "contacted_at",
            "interview_at",
            "budget",
            "location",
            "modality",
        )
        updates: list[str] = []
        params: list[Any] = []
        for key in allowed:
            if key in fields:
                updates.append(f"{key} = ?")
                params.append(str(fields[key] or "").strip())
        if not updates:
            return self.get_application(app_id)
        updates.append("updated_at = ?")
        params.append(_utc_now_iso())
        params.append(app_id)
        with self._lock, self._conn:
            cur = self._conn.execute(
                f"UPDATE applications SET {', '.join(updates)} WHERE id = ?",
                params,
            )
            if cur.rowcount == 0:
                return None
        return self.get_application(app_id)

    def delete_application(self, app_id: int) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM applications WHERE id = ?", (app_id,))
            return cur.rowcount > 0

    def list_active_applications(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, job_slug, title, company, source, url,
                       status, reason, notes,
                       applied_at, contacted_at, interview_at, updated_at
                FROM applications
                WHERE status IN ('applied', 'contacted', 'interview')
                ORDER BY updated_at DESC, id DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def is_email_processed(self, message_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM processed_emails WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            return row is not None

    def mark_email_processed(
        self,
        message_id: str,
        *,
        matched_app_id: int | None = None,
        detected_status: str = "",
    ) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO processed_emails (
                    message_id, processed_at, matched_app_id, detected_status
                )
                VALUES (?, ?, ?, ?)
                """,
                (message_id, _utc_now_iso(), matched_app_id, detected_status),
            )

    def get_email_status(self) -> dict[str, Any]:
        raw = self.get_state("email_status")
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def save_email_status(self, payload: dict[str, Any]) -> None:
        self.set_state("email_status", json.dumps(payload, ensure_ascii=False))
