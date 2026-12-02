from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from workana_monitor.models import Job
from workana_monitor.storage import JobStorage


def _job(slug: str, bids: int = 2) -> Job:
    return Job(
        slug=slug,
        url=f"https://www.workana.com/job/{slug}",
        title=f"Title {slug}",
        budget="USD 250 - 500",
        bids_count=bids,
        bids_raw=f"Propuestas: {bids}",
        has_verified_payment=True,
        is_hourly=False,
        skills=("Python",),
        description="Desc",
        posted_date="Hace 5 minutos",
        country="Argentina",
        language="ES",
        search_name="Test",
    )


def test_storage_persistence_and_deduplication(tmp_path: Path) -> None:
    db_file = tmp_path / "data" / "monitor.db"
    with JobStorage(db_file) as store:
        assert store.is_initialized() is False
        inserted = store.upsert_seen_job(_job("job-1", bids=2), filter_status="pending")
        assert inserted is True
        assert store.count_jobs() == 1

        inserted_again = store.upsert_seen_job(_job("job-1", bids=5))
        assert inserted_again is False
        row = store.get_job("job-1")
        assert row is not None
        assert row["bids_count"] == 5
        assert row["notified"] == 0

        store.mark_notified("job-1")
        store.mark_initialized()

    # Re-open SQLite file to verify real disk persistence
    with JobStorage(db_file) as store:
        assert store.is_initialized() is True
        row = store.get_job("job-1")
        assert row is not None
        assert row["notified"] == 1
        assert row["filter_status"] == "notified"


def test_block_alert_cooldown_persisted(tmp_path: Path) -> None:
    db_file = tmp_path / "monitor.db"
    t0 = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)

    with JobStorage(db_file) as store:
        assert store.can_send_block_alert(3600, now=t0) is True
        store.record_block_alert(now=t0)
        assert store.can_send_block_alert(3600, now=t0 + timedelta(minutes=30)) is False
        assert store.can_send_block_alert(3600, now=t0 + timedelta(minutes=61)) is True
