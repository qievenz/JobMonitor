from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Job


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobStorage:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        if str(db_path) != ":memory:":
            db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path))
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
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS monitor_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> JobStorage:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def get_state(self, key: str) -> str | None:
        row = self._conn.execute(
            "SELECT value FROM monitor_state WHERE key = ?",
            (key,),
        ).fetchone()
        return str(row["value"]) if row else None

    def set_state(self, key: str, value: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO monitor_state (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def is_initialized(self) -> bool:
        if self.get_state("initialized") == "1":
            return True
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM jobs").fetchone()
        return bool(row and row["cnt"] > 0)

    def mark_initialized(self) -> None:
        self.set_state("initialized", "1")

    def is_source_initialized(self, source: str) -> bool:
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
        return self._conn.execute(
            "SELECT * FROM jobs WHERE job_slug = ?",
            (job_slug,),
        ).fetchone()

    def has_job(self, job_slug: str) -> bool:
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
    ) -> bool:
        """Insert a new job or update last_seen_at/bids_count. Returns True if newly inserted."""
        now = _utc_now_iso()
        existing = self.get_job(job.slug)
        if existing is None:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO jobs (
                        job_slug, url, title, search_name, source,
                        first_seen_at, last_seen_at, bids_count,
                        notified, filter_status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    ),
                )
            return True

        with self._conn:
            self._conn.execute(
                """
                UPDATE jobs
                SET last_seen_at = ?, bids_count = COALESCE(?, bids_count)
                WHERE job_slug = ?
                """,
                (now, job.bids_count, job.slug),
            )
        return False

    def mark_notified(self, job_slug: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                UPDATE jobs
                SET notified = 1, filter_status = 'notified', last_seen_at = ?
                WHERE job_slug = ?
                """,
                (_utc_now_iso(), job_slug),
            )

    def mark_filter_status(self, job_slug: str, status: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                UPDATE jobs
                SET filter_status = ?, last_seen_at = ?
                WHERE job_slug = ?
                """,
                (status, _utc_now_iso(), job_slug),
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
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM jobs").fetchone()
        return int(row["cnt"]) if row else 0
