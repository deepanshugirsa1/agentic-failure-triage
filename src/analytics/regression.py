"""Compare two observable cohorts on tasks that appear in both.

A shared instance id is a matched task, not proof that the evaluation harness
was identical. When the overlap is empty, the function returns descriptive
counts and does not invent a contrast.
"""

from __future__ import annotations

import math

from src.telemetry.db import Database


def wilson_interval(successes: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    if n <= 0:
        return None
    p = successes / n
    denom = 1 + z**2 / n
    center = (p + z**2 / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return (max(0.0, center - margin), min(1.0, center + margin))


def paired_difference_interval(
    both_success: int, only_a: int, only_b: int, n: int, z: float = 1.959964
) -> dict | None:
    """Wald interval for the paired difference p_b - p_a.

    only_a: task succeeded for A and failed for B. only_b is the reverse.
    """
    if n <= 1:
        return None
    diff = (only_b - only_a) / n
    discordant = only_a + only_b
    variance = (discordant / n) - diff**2
    se = math.sqrt(max(variance, 0.0) / n)
    return {
        "diff": diff,
        "se": se,
        "ci_low": diff - z * se,
        "ci_high": diff + z * se,
        "n": n,
        "discordant": discordant,
        "both_success": both_success,
    }


def cohort_table(db: Database, source: str, field: str = "model_name") -> list[dict]:
    if field not in {"model_name", "agent_framework"}:
        raise ValueError("field must be model_name or agent_framework")
    rows = db.fetchall(
        f"""
        SELECT COALESCE({field}, '(missing)') AS cohort,
               COUNT(*) AS runs,
               SUM(CASE WHEN task_outcome = 'success' THEN 1 ELSE 0 END) AS success,
               SUM(CASE WHEN task_outcome = 'unsuccessful' THEN 1 ELSE 0 END) AS unsuccessful,
               SUM(CASE WHEN task_outcome = 'unknown' THEN 1 ELSE 0 END) AS unknown
        FROM agent_runs
        WHERE source = ?
        GROUP BY {field}
        ORDER BY runs DESC
        """,
        (source,),
    )
    for row in rows:
        known = int(row["success"]) + int(row["unsuccessful"])
        row["known_outcomes"] = known
        row["success_rate"] = (int(row["success"]) / known) if known else None
        interval = wilson_interval(int(row["success"]), known)
        row["ci_low"] = interval[0] if interval else None
        row["ci_high"] = interval[1] if interval else None
    return rows


def paired_on_tasks(
    db: Database, source: str, cohort_a: str, cohort_b: str, field: str = "model_name"
) -> dict:
    if field not in {"model_name", "agent_framework"}:
        raise ValueError("field must be model_name or agent_framework")
    rows = db.fetchall(
        f"""
        SELECT task_id,
               SUM(CASE WHEN {field} = ? AND task_outcome = 'success' THEN 1 ELSE 0 END) AS a_success,
               SUM(CASE WHEN {field} = ? AND task_outcome = 'unsuccessful' THEN 1 ELSE 0 END) AS a_fail,
               SUM(CASE WHEN {field} = ? AND task_outcome = 'unknown' THEN 1 ELSE 0 END) AS a_unknown,
               SUM(CASE WHEN {field} = ? AND task_outcome = 'success' THEN 1 ELSE 0 END) AS b_success,
               SUM(CASE WHEN {field} = ? AND task_outcome = 'unsuccessful' THEN 1 ELSE 0 END) AS b_fail,
               SUM(CASE WHEN {field} = ? AND task_outcome = 'unknown' THEN 1 ELSE 0 END) AS b_unknown
        FROM agent_runs
        WHERE source = ? AND task_id IS NOT NULL AND {field} IN (?, ?)
        GROUP BY task_id
        """,
        (cohort_a, cohort_a, cohort_a, cohort_b, cohort_b, cohort_b, source, cohort_a, cohort_b),
    )
    comparable = []
    unknown = 0
    one_sided = 0
    ambiguous = 0
    for row in rows:
        a_known = int(row["a_success"]) + int(row["a_fail"])
        b_known = int(row["b_success"]) + int(row["b_fail"])
        a_present = a_known + int(row["a_unknown"]) > 0
        b_present = b_known + int(row["b_unknown"]) > 0
        if not a_present or not b_present:
            one_sided += 1
            continue
        if int(row["a_unknown"]) or int(row["b_unknown"]) or a_known == 0 or b_known == 0:
            unknown += 1
            continue
        if a_known != 1 or b_known != 1:
            ambiguous += 1
            continue
        comparable.append(row)
    both = only_a = only_b = neither = 0
    for row in comparable:
        a_ok = int(row["a_success"]) == 1
        b_ok = int(row["b_success"]) == 1
        if a_ok and b_ok:
            both += 1
        elif a_ok and not b_ok:
            only_a += 1
        elif b_ok and not a_ok:
            only_b += 1
        else:
            neither += 1
    n = len(comparable)
    return {
        "source": source,
        "field": field,
        "cohort_a": cohort_a,
        "cohort_b": cohort_b,
        "tasks_seen": len(rows),
        "excluded_one_sided": one_sided,
        "excluded_unknown": unknown,
        "excluded_ambiguous": ambiguous,
        "paired_n": n,
        "both_success": both,
        "only_a_success": only_a,
        "only_b_success": only_b,
        "neither_success": neither,
        "interval": paired_difference_interval(both, only_a, only_b, n),
        "comparable": n > 0,
    }
