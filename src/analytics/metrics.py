"""Aggregate queries. Rates use the denominators in docs/metrics.md."""

from __future__ import annotations

from src.telemetry.db import Database


def summary(db: Database) -> dict:
    totals = db.fetchone(
        """
        SELECT
            COUNT(*) AS runs,
            SUM(CASE WHEN task_outcome = 'success' THEN 1 ELSE 0 END) AS success,
            SUM(CASE WHEN task_outcome = 'unsuccessful' THEN 1 ELSE 0 END) AS unsuccessful,
            SUM(CASE WHEN task_outcome = 'unknown' THEN 1 ELSE 0 END) AS unknown,
            SUM(CASE WHEN duration_ms IS NULL THEN 1 ELSE 0 END) AS duration_missing,
            SUM(CASE WHEN input_tokens IS NULL THEN 1 ELSE 0 END) AS input_tokens_missing,
            SUM(CASE WHEN output_tokens IS NULL THEN 1 ELSE 0 END) AS output_tokens_missing,
            SUM(CASE WHEN estimated_cost IS NULL THEN 1 ELSE 0 END) AS cost_missing,
            SUM(CASE WHEN failure_category IS NOT NULL THEN 1 ELSE 0 END) AS labeled_failures
        FROM agent_runs
        """
    )
    by_source = db.fetchall(
        """
        SELECT source,
               COUNT(*) AS runs,
               SUM(CASE WHEN task_outcome = 'success' THEN 1 ELSE 0 END) AS success,
               SUM(CASE WHEN task_outcome = 'unsuccessful' THEN 1 ELSE 0 END) AS unsuccessful,
               SUM(CASE WHEN task_outcome = 'unknown' THEN 1 ELSE 0 END) AS unknown
        FROM agent_runs GROUP BY source ORDER BY source
        """
    )
    by_model = db.fetchall(
        """
        SELECT COALESCE(model_name, '(missing)') AS model_name, source,
               COUNT(*) AS runs,
               SUM(CASE WHEN task_outcome = 'success' THEN 1 ELSE 0 END) AS success,
               SUM(CASE WHEN task_outcome = 'unsuccessful' THEN 1 ELSE 0 END) AS unsuccessful,
               SUM(CASE WHEN task_outcome = 'unknown' THEN 1 ELSE 0 END) AS unknown
        FROM agent_runs GROUP BY model_name, source ORDER BY runs DESC
        """
    )
    by_framework = db.fetchall(
        """
        SELECT COALESCE(agent_framework, '(missing)') AS agent_framework,
               COUNT(*) AS runs,
               SUM(CASE WHEN task_outcome = 'success' THEN 1 ELSE 0 END) AS success,
               SUM(CASE WHEN task_outcome = 'unsuccessful' THEN 1 ELSE 0 END) AS unsuccessful
        FROM agent_runs GROUP BY agent_framework ORDER BY runs DESC
        """
    )
    categories = db.fetchall(
        """
        SELECT COALESCE(failure_category, '(none)') AS failure_category,
               COALESCE(failure_evidence, 'none') AS failure_evidence,
               COUNT(*) AS runs
        FROM agent_runs GROUP BY failure_category, failure_evidence ORDER BY runs DESC
        """
    )
    tools = db.fetchall(
        """
        SELECT COALESCE(tool_name, '(none)') AS tool_name,
               COALESCE(tool_status, '(unknown)') AS tool_status,
               COUNT(*) AS events
        FROM agent_events
        WHERE event_type IN ('tool_call', 'action', 'observation')
        GROUP BY tool_name, tool_status
        ORDER BY events DESC
        LIMIT 30
        """
    )
    steps = db.fetchone(
        """
        SELECT
            AVG(CASE WHEN task_outcome = 'success' THEN event_count END) AS steps_success,
            AVG(CASE WHEN task_outcome = 'unsuccessful' THEN event_count END) AS steps_unsuccessful,
            COUNT(CASE WHEN task_outcome = 'success' THEN 1 END) AS n_success,
            COUNT(CASE WHEN task_outcome = 'unsuccessful' THEN 1 END) AS n_unsuccessful
        FROM agent_runs
        """
    )
    repos = db.fetchall(
        """
        SELECT COALESCE(repository, '(missing)') AS repository,
               COUNT(*) AS runs,
               SUM(CASE WHEN task_outcome = 'unsuccessful' THEN 1 ELSE 0 END) AS unsuccessful
        FROM agent_runs GROUP BY repository ORDER BY unsuccessful DESC, runs DESC LIMIT 15
        """
    )
    batches = db.fetchall(
        """
        SELECT source, SUM(scanned) AS scanned, SUM(inserted) AS inserted,
               SUM(duplicates) AS duplicates, SUM(quarantined) AS quarantined
        FROM ingest_batches GROUP BY source
        """
    )
    return {
        "totals": totals,
        "by_source": by_source,
        "by_model": by_model,
        "by_framework": by_framework,
        "categories": categories,
        "tools": tools,
        "steps": steps,
        "repositories": repos,
        "batches": batches,
    }


def success_rate(success: int, unsuccessful: int) -> float | None:
    denominator = success + unsuccessful
    if denominator == 0:
        return None
    return success / denominator
