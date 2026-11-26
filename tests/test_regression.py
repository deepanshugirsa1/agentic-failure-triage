"""Paired comparison stays descriptive when tasks do not overlap."""

from __future__ import annotations

from src.analytics.regression import (
    cohort_table,
    paired_difference_interval,
    paired_on_tasks,
    wilson_interval,
)
from src.telemetry.db import Database
from src.telemetry.records import NormalizedRun
from src.telemetry.service import ingest_many


def _db(tmp_path) -> Database:
    db = Database(f"sqlite:///{tmp_path / 'reg.db'}")
    db.connect()
    return db


def _run(model: str, task: str, outcome: str, trajectory: str) -> NormalizedRun:
    return NormalizedRun(
        source="nebius",
        dataset_version="fixture",
        original_trajectory_id=trajectory,
        task_id=task,
        model_name=model,
        task_outcome=outcome,
        source_outcome_label=outcome,
        agent_framework="swe-agent",
    )


def test_wilson_bounds_stay_inside_zero_and_one():
    low, high = wilson_interval(80, 100)
    assert 0.0 <= low <= 0.80 <= high <= 1.0
    assert wilson_interval(0, 0) is None


def test_paired_interval_on_a_fixed_table():
    # A succeeds on task 1 only. B succeeds on task 2 only. Difference is zero.
    interval = paired_difference_interval(both_success=0, only_a=1, only_b=1, n=2)
    assert interval is not None
    assert interval["diff"] == 0
    assert interval["ci_low"] < 0 < interval["ci_high"]


def test_overlap_is_paired_and_missing_tasks_are_not(tmp_path):
    db = _db(tmp_path)
    ingest_many(
        db,
        [
            _run("model-a", "shared", "success", "a-shared"),
            _run("model-b", "shared", "unsuccessful", "b-shared"),
            _run("model-a", "only-a", "success", "a-only"),
        ],
        "nebius",
        "fixture",
    )
    paired = paired_on_tasks(db, "nebius", "model-a", "model-b")
    assert paired["paired_n"] == 1
    assert paired["only_a_success"] == 1
    assert paired["excluded_one_sided"] == 1
    assert paired["excluded_unknown"] == 0
    table = cohort_table(db, "nebius")
    assert {row["cohort"] for row in table} == {"model-a", "model-b"}
    rates = {row["cohort"]: row["success_rate"] for row in table}
    assert rates["model-a"] == 1.0
    assert rates["model-b"] == 0.0
