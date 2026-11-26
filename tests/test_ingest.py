"""Normalization, classification, idempotent writes, and quarantine."""

from __future__ import annotations

import json
from pathlib import Path

from src.telemetry.db import Database
from src.telemetry.normalize import normalize_local, normalize_nebius, normalize_nvidia
from src.telemetry.records import NormalizedEvent, NormalizedRun
from src.telemetry.service import ingest_many
from src.telemetry.taxonomy import TIMEOUT, UNSUCCESSFUL

FIXTURES = Path(__file__).parent / "fixtures"


def _db(tmp_path: Path) -> Database:
    db = Database(f"sqlite:///{tmp_path / 't.db'}")
    db.connect()
    return db


def test_nebius_excerpt_keeps_source_outcome_and_does_not_invent_tokens():
    row = json.loads((FIXTURES / "nebius_excerpt.json").read_text(encoding="utf-8"))
    run = normalize_nebius(row, "fixture")
    assert run.source == "nebius"
    assert run.repository == "AnalogJ/lexicon"
    assert run.model_name == "swe-agent-llama-70b"
    assert run.task_outcome == "unsuccessful"
    assert run.failure_category == TIMEOUT
    assert run.failure_evidence == "direct"
    assert run.input_tokens is None
    assert run.output_tokens is None
    assert run.estimated_cost is None
    assert run.duration_ms is None
    assert any(event.tool_name == "lexicon" for event in run.events)


def test_nvidia_excerpt_success_has_no_failure_category():
    row = json.loads((FIXTURES / "nvidia_excerpt.json").read_text(encoding="utf-8"))
    run = normalize_nvidia(row, "v2.0", "swe-agent")
    assert run.task_outcome == "success"
    assert run.failure_category is None
    assert run.model_name == "Qwen3.8-Flash-Next"
    assert run.repository == "app-sre/qontract-reconcile"
    assert any(event.tool_name == "bash" for event in run.events)
    assert run.input_tokens is None


def test_unsuccessful_without_tool_evidence_is_not_a_tool_failure():
    run = normalize_nebius(
        {
            "instance_id": "owner__repo-1",
            "model_name": "demo",
            "target": False,
            "exit_status": "submitted",
            "trajectory": [
                {"role": "ai", "text": "I edited the file."},
                {"role": "user", "text": "OK"},
            ],
            "eval_logs": "patch applied",
        },
        "fixture",
    )
    assert run.failure_category == UNSUCCESSFUL
    assert run.failure_evidence == "direct"


def test_eval_log_test_failure_is_direct():
    run = normalize_nebius(
        {
            "instance_id": "owner__repo-2",
            "model_name": "demo",
            "target": False,
            "exit_status": "submitted",
            "trajectory": [{"role": "ai", "text": "done"}],
            "eval_logs": "pytest FAILED test_widget.py AssertionError",
        },
        "fixture",
    )
    assert run.failure_category == "test_failure"
    assert run.failure_evidence == "direct"


def test_missing_nvidia_id_is_quarantined_on_ingest(tmp_path: Path):
    db = _db(tmp_path)
    item = normalize_nvidia({"messages": []}, "v2.0", "swe-agent")
    summary = ingest_many(db, [item], "nvidia", "v2.0")
    assert summary["quarantined"] == 1
    assert summary["inserted"] == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM quarantine")["n"] == 1


def test_replaying_a_run_does_not_duplicate_rows(tmp_path: Path):
    db = _db(tmp_path)
    row = json.loads((FIXTURES / "nebius_excerpt.json").read_text(encoding="utf-8"))
    run = normalize_nebius(row, "fixture")
    first = ingest_many(db, [run], "nebius", "fixture")
    second = ingest_many(db, [run], "nebius", "fixture")
    assert first["inserted"] == 1
    assert second["duplicates"] == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM agent_runs")["n"] == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM agent_events")["n"] == len(run.events)


def test_a_bad_record_does_not_roll_back_the_previous_one(tmp_path: Path):
    db = _db(tmp_path)
    good = NormalizedRun(
        source="local",
        dataset_version="fixture",
        original_trajectory_id="good",
        task_outcome="unknown",
        source_outcome_label="missing",
        events=[NormalizedEvent(0, "system", observation="format only")],
    )
    bad = NormalizedRun(
        source="local",
        dataset_version="fixture",
        original_trajectory_id="",
        task_outcome="unknown",
        source_outcome_label="missing",
        events=[],
    )
    summary = ingest_many(db, [good, bad], "local", "fixture")
    assert summary["inserted"] == 1
    assert summary["quarantined"] == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM agent_runs")["n"] == 1


def test_local_format_fixture_does_not_invent_an_evaluation(tmp_path: Path):
    path = tmp_path / "example.traj"
    path.write_text(
        json.dumps(
            {
                "trajectory": [{"action": "ls", "observation": "README.md"}],
                "info": {
                    "exit_status": "submitted",
                    "model_stats": {"tokens_sent": 12, "instance_cost": 0.01},
                },
            }
        ),
        encoding="utf-8",
    )
    run = normalize_local(path)
    assert run.task_outcome == "unknown"
    assert run.input_tokens == 12
    assert run.estimated_cost == 0.01
    assert run.output_tokens is None
    assert "not an evaluation result" in run.source_outcome_label
