"""Batch ingestion. Each record is its own transaction, so a bad row does not roll back earlier rows."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone

from src.telemetry.db import Database, insert_run, quarantine
from src.telemetry.records import NormalizedRun, QuarantineItem
from src.telemetry.taxonomy import OUTCOMES

logger = logging.getLogger("telemetry.ingest")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate(run: NormalizedRun) -> None:
    if not run.source or not run.dataset_version or not run.original_trajectory_id:
        raise ValueError("source, dataset_version, and original_trajectory_id are required")
    if run.task_outcome not in OUTCOMES:
        raise ValueError(f"task_outcome must be one of {OUTCOMES}")
    sequences = [event.event_sequence for event in run.events]
    if sequences != list(range(len(sequences))):
        raise ValueError("event_sequence must be contiguous from zero")


def ingest_many(
    db: Database, records: list[NormalizedRun | QuarantineItem], source: str, dataset_version: str
) -> dict:
    started = _now()
    batch_id = uuid.uuid4().hex
    inserted = duplicates = quarantined = 0
    for record in records:
        if isinstance(record, QuarantineItem):
            quarantine(db, record, _now())
            quarantined += 1
            logger.warning("quarantined %s: %s", record.source, record.error)
            continue
        try:
            _validate(record)
            result = _insert_with_retry(db, record)
        except Exception as exc:
            db.rollback()
            quarantine(
                db,
                QuarantineItem(
                    record.source, str(exc), record.original_trajectory_id, record.dataset_version
                ),
                _now(),
            )
            quarantined += 1
            logger.warning("quarantined %s after %s", record.run_id, exc)
            continue
        if result == "inserted":
            inserted += 1
        else:
            duplicates += 1
    finished = _now()
    summary = {
        "batch_id": batch_id,
        "source": source,
        "dataset_version": dataset_version,
        "scanned": len(records),
        "inserted": inserted,
        "duplicates": duplicates,
        "quarantined": quarantined,
        "started_at": started,
        "finished_at": finished,
    }
    db.execute(
        """
        INSERT INTO ingest_batches (
            batch_id, source, dataset_version, scanned, inserted, duplicates,
            quarantined, started_at, finished_at
        ) VALUES (?,?,?,?,?,?,?,?,?)
        """,
        (
            batch_id,
            source,
            dataset_version,
            len(records),
            inserted,
            duplicates,
            quarantined,
            started,
            finished,
        ),
    )
    db.commit()
    logger.info(
        "batch %s inserted=%s duplicates=%s quarantined=%s",
        batch_id,
        inserted,
        duplicates,
        quarantined,
    )
    return summary


def _insert_with_retry(db: Database, run: NormalizedRun, attempts: int = 4) -> str:
    for attempt in range(attempts):
        try:
            return insert_run(db, run, _now())
        except Exception as exc:
            message = str(exc).lower()
            transient = "locked" in message or "busy" in message or "deadlock" in message
            if not transient or attempt == attempts - 1:
                raise
            time.sleep(0.05 * (2**attempt))
    raise RuntimeError("retry loop exited without a result")
