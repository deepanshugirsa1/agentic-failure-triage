"""Read API over the telemetry warehouse."""

from __future__ import annotations

import logging
import os
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from src.telemetry.classify import apply_classification
from src.telemetry.db import Database
from src.telemetry.records import NormalizedEvent, NormalizedRun
from src.telemetry.service import ingest_many
from src.telemetry.taxonomy import OUTCOMES

logger = logging.getLogger("telemetry.api")


class EventIn(BaseModel):
    event_sequence: int = Field(ge=0)
    event_type: str
    tool_name: str | None = None
    tool_status: str | None = None
    error_category: str | None = None
    timestamp: str | None = None
    observation: str | None = None


class RunIn(BaseModel):
    model_config = {"protected_namespaces": ()}
    source: str
    dataset_version: str
    original_trajectory_id: str
    task_outcome: str
    source_outcome_label: str
    events: list[EventIn] = Field(default_factory=list)
    task_id: str | None = None
    repository: str | None = None
    repo_license: str | None = None
    agent_framework: str | None = None
    model_name: str | None = None
    task_source: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost: float | None = None

    def to_run(self) -> NormalizedRun:
        if self.task_outcome not in OUTCOMES:
            raise ValueError(f"task_outcome must be one of {OUTCOMES}")
        run = NormalizedRun(
            source=self.source,
            dataset_version=self.dataset_version,
            original_trajectory_id=self.original_trajectory_id,
            task_outcome=self.task_outcome,
            source_outcome_label=self.source_outcome_label,
            task_id=self.task_id,
            repository=self.repository,
            repo_license=self.repo_license,
            agent_framework=self.agent_framework,
            model_name=self.model_name,
            task_source=self.task_source,
            started_at=self.started_at,
            completed_at=self.completed_at,
            duration_ms=self.duration_ms,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            estimated_cost=self.estimated_cost,
            events=[NormalizedEvent(**event.model_dump()) for event in self.events],
        )
        return apply_classification(run)


def create_app(database_url: str | None = None) -> FastAPI:
    url = database_url or os.environ.get(
        "DATABASE_URL", "sqlite:///data/warehouse/agent_telemetry.db"
    )
    db = Database(url)
    db.connect()
    app = FastAPI(title="Agent execution telemetry", version="1.0.0")
    app.state.db = db

    @app.get("/health")
    def health() -> dict[str, Any]:
        try:
            row = db.fetchone("SELECT COUNT(*) AS runs FROM agent_runs")
        except Exception as exc:
            logger.exception("health check failed")
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"status": "ok", "engine": db.kind, "runs": int(row["runs"]) if row else 0}

    @app.post("/v1/runs")
    def submit_run(body: RunIn) -> dict[str, Any]:
        try:
            run = body.to_run()
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        summary = ingest_many(db, [run], run.source, run.dataset_version)
        return {"run_id": run.run_id, **summary}

    @app.post("/v1/runs/batch")
    def submit_batch(body: list[RunIn]) -> dict[str, Any]:
        records: list[NormalizedRun | Any] = []
        for item in body:
            try:
                records.append(item.to_run())
            except ValueError as exc:
                from src.telemetry.records import QuarantineItem

                records.append(
                    QuarantineItem(
                        item.source, str(exc), item.original_trajectory_id, item.dataset_version
                    )
                )
        if not records:
            raise HTTPException(status_code=422, detail="batch is empty")
        return ingest_many(
            db, records, records[0].source if hasattr(records[0], "source") else "mixed", "batch"
        )

    @app.get("/v1/runs")
    def list_runs(
        source: str | None = None,
        agent_framework: str | None = None,
        model_name: str | None = None,
        task_outcome: str | None = None,
        repository: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        clauses = []
        params: list[Any] = []
        for column, value in (
            ("source", source),
            ("agent_framework", agent_framework),
            ("model_name", model_name),
            ("task_outcome", task_outcome),
            ("repository", repository),
        ):
            if value:
                clauses.append(f"{column} = ?")
                params.append(value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = db.fetchone(f"SELECT COUNT(*) AS n FROM agent_runs {where}", tuple(params))
        rows = db.fetchall(
            f"""
            SELECT run_id, source, dataset_version, original_trajectory_id, task_id, repository,
                   agent_framework, model_name, task_outcome, failure_category, failure_evidence,
                   event_count, tool_call_count, duration_ms, input_tokens, output_tokens, estimated_cost
            FROM agent_runs {where}
            ORDER BY ingested_at, run_id
            LIMIT ? OFFSET ?
            """,
            tuple([*params, limit, offset]),
        )
        return {
            "total": int(total["n"] or 0) if total else 0,
            "limit": limit,
            "offset": offset,
            "runs": rows,
        }

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        row = db.fetchone("SELECT * FROM agent_runs WHERE run_id = ?", (run_id,))
        if row is None:
            raise HTTPException(status_code=404, detail="run not found")
        return row

    @app.get("/v1/runs/{run_id}/events")
    def get_events(run_id: str) -> dict[str, Any]:
        if db.fetchone("SELECT run_id FROM agent_runs WHERE run_id = ?", (run_id,)) is None:
            raise HTTPException(status_code=404, detail="run not found")
        events = db.fetchall(
            """
            SELECT event_sequence, event_type, tool_name, tool_status, error_category, timestamp, observation
            FROM agent_events WHERE run_id = ? ORDER BY event_sequence
            """,
            (run_id,),
        )
        return {"run_id": run_id, "events": events}

    return app


app = create_app()
