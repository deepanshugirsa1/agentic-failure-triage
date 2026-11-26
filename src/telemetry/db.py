"""SQLite storage, with a Postgres path when DATABASE_URL points there.

SQLite allows one writer at a time. The connection sets a busy timeout and WAL
mode so readers are not blocked for the whole write. That limit is why the
load test is reported against this engine rather than described as production
concurrency.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any

from src.telemetry.records import NormalizedEvent, NormalizedRun, QuarantineItem

DDL = """
CREATE TABLE IF NOT EXISTS agent_runs (
    run_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    original_trajectory_id TEXT NOT NULL,
    task_id TEXT,
    repository TEXT,
    repo_license TEXT,
    agent_framework TEXT,
    model_name TEXT,
    task_source TEXT,
    task_outcome TEXT NOT NULL,
    source_outcome_label TEXT NOT NULL,
    failure_category TEXT,
    failure_evidence TEXT,
    failure_evidence_note TEXT,
    event_count INTEGER NOT NULL,
    tool_call_count INTEGER NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    duration_ms INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    estimated_cost REAL,
    cluster_id INTEGER,
    ingested_at TEXT NOT NULL,
    UNIQUE (source, dataset_version, original_trajectory_id)
);
CREATE TABLE IF NOT EXISTS agent_events (
    event_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    event_sequence INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    tool_name TEXT,
    tool_status TEXT,
    error_category TEXT,
    timestamp TEXT,
    observation TEXT,
    UNIQUE (run_id, event_sequence),
    FOREIGN KEY (run_id) REFERENCES agent_runs(run_id)
);
CREATE TABLE IF NOT EXISTS quarantine (
    quarantine_id TEXT PRIMARY KEY,
    source TEXT,
    dataset_version TEXT,
    error TEXT NOT NULL,
    excerpt TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ingest_batches (
    batch_id TEXT PRIMARY KEY,
    source TEXT,
    dataset_version TEXT,
    scanned INTEGER NOT NULL,
    inserted INTEGER NOT NULL,
    duplicates INTEGER NOT NULL,
    quarantined INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS failure_clusters (
    cluster_id INTEGER PRIMARY KEY,
    size INTEGER NOT NULL,
    top_terms TEXT NOT NULL,
    representative_run_id TEXT,
    summary TEXT NOT NULL
);
"""


def resolve_sqlite_path(url: str) -> Path:
    raw = url.removeprefix("sqlite:///")
    path = Path(raw)
    if not path.is_absolute():
        root = Path(__file__).resolve().parents[2]
        path = root / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


class Database:
    def __init__(self, url: str = "sqlite:///data/warehouse/agent_telemetry.db") -> None:
        self.url = url
        self.kind = "postgres" if url.startswith("postgres") else "sqlite"
        self._sqlite: sqlite3.Connection | None = None
        self._pg: Any = None
        # One connection is shared by request threads. SQLite cursors are not safe to interleave.
        self._lock = threading.RLock()

    def connect(self) -> None:
        if self.kind == "sqlite":
            path = resolve_sqlite_path(self.url)
            conn = sqlite3.connect(path, check_same_thread=False, timeout=5)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=5000")
            self._sqlite = conn
        else:
            import psycopg

            self._pg = psycopg.connect(self.url)
        self._executescript(DDL)
        self.commit()

    def close(self) -> None:
        if self._sqlite is not None:
            self._sqlite.close()
        if self._pg is not None:
            self._pg.close()

    def _sql(self, statement: str) -> str:
        if self.kind == "postgres":
            return statement.replace("?", "%s")
        return statement

    def _executescript(self, script: str) -> None:
        statements = [part.strip() for part in script.split(";") if part.strip()]
        for statement in statements:
            self.execute(statement)

    def execute(self, statement: str, params: tuple = ()) -> Any:
        statement = self._sql(statement)
        with self._lock:
            if self._sqlite is not None:
                return self._sqlite.execute(statement, params)
            cursor = self._pg.cursor()
            cursor.execute(statement, params)
            return cursor

    def commit(self) -> None:
        with self._lock:
            if self._sqlite is not None:
                self._sqlite.commit()
            elif self._pg is not None:
                self._pg.commit()

    def rollback(self) -> None:
        with self._lock:
            if self._sqlite is not None:
                self._sqlite.rollback()
            elif self._pg is not None:
                self._pg.rollback()

    def fetchone(self, statement: str, params: tuple = ()) -> dict | None:
        with self._lock:
            cursor = self.execute(statement, params)
            row = cursor.fetchone()
            if row is None:
                return None
            if isinstance(row, sqlite3.Row):
                return dict(row)
            columns = [item[0] for item in cursor.description]
            return dict(zip(columns, row))

    def fetchall(self, statement: str, params: tuple = ()) -> list[dict]:
        with self._lock:
            cursor = self.execute(statement, params)
            rows = cursor.fetchall()
            if not rows:
                return []
            if isinstance(rows[0], sqlite3.Row):
                return [dict(row) for row in rows]
            columns = [item[0] for item in cursor.description]
            return [dict(zip(columns, row)) for row in rows]


def insert_run(db: Database, run: NormalizedRun, ingested_at: str) -> str:
    """Insert a run and its events. Return ``inserted`` or ``duplicate``."""
    existing = db.fetchone("SELECT run_id FROM agent_runs WHERE run_id = ?", (run.run_id,))
    if existing:
        return "duplicate"
    tool_calls = sum(
        1 for event in run.events if event.event_type in {"tool_call", "action"} and event.tool_name
    )
    try:
        db.execute(
            """
            INSERT INTO agent_runs (
                run_id, source, dataset_version, original_trajectory_id, task_id,
                repository, repo_license, agent_framework, model_name, task_source,
                task_outcome, source_outcome_label, failure_category, failure_evidence,
                failure_evidence_note, event_count, tool_call_count, started_at,
                completed_at, duration_ms, input_tokens, output_tokens, estimated_cost,
                cluster_id, ingested_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                run.run_id,
                run.source,
                run.dataset_version,
                run.original_trajectory_id,
                run.task_id,
                run.repository,
                run.repo_license,
                run.agent_framework,
                run.model_name,
                run.task_source,
                run.task_outcome,
                run.source_outcome_label,
                run.failure_category,
                run.failure_evidence,
                run.failure_evidence_note,
                len(run.events),
                tool_calls,
                run.started_at,
                run.completed_at,
                run.duration_ms,
                run.input_tokens,
                run.output_tokens,
                run.estimated_cost,
                None,
                ingested_at,
            ),
        )
        for event in run.events:
            _insert_event(db, run.run_id, event)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return "inserted"


def _insert_event(db: Database, run_id: str, event: NormalizedEvent) -> None:
    db.execute(
        """
        INSERT INTO agent_events (
            event_id, run_id, event_sequence, event_type, tool_name, tool_status,
            error_category, timestamp, observation
        ) VALUES (?,?,?,?,?,?,?,?,?)
        """,
        (
            f"{run_id}:{event.event_sequence}",
            run_id,
            event.event_sequence,
            event.event_type,
            event.tool_name,
            event.tool_status,
            event.error_category,
            event.timestamp,
            event.observation,
        ),
    )


def quarantine(db: Database, item: QuarantineItem, created_at: str) -> None:
    import uuid

    db.execute(
        """
        INSERT INTO quarantine (quarantine_id, source, dataset_version, error, excerpt, created_at)
        VALUES (?,?,?,?,?,?)
        """,
        (
            uuid.uuid4().hex,
            item.source,
            item.dataset_version,
            item.error,
            item.excerpt[:2000],
            created_at,
        ),
    )
    db.commit()
