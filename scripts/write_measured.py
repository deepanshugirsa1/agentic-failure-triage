"""Write results/measured.json from the warehouse. Numbers come from SQL."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analytics.metrics import success_rate, summary
from src.analytics.regression import cohort_table, paired_on_tasks
from src.telemetry.db import Database


def main() -> None:
    db = Database("sqlite:///data/warehouse/agent_telemetry.db")
    db.connect()
    try:
        data = summary(db)
        totals = data["totals"] or {}
        known = int(totals.get("success") or 0) + int(totals.get("unsuccessful") or 0)
        models = cohort_table(db, "nebius", "model_name")
        frameworks = cohort_table(db, "nvidia", "agent_framework")
        pair = None
        named = [row["cohort"] for row in models if row["cohort"] != "(missing)"]
        if len(named) >= 2:
            pair = paired_on_tasks(db, "nebius", named[0], named[1])
        nvidia_pair = None
        named_fw = [row["cohort"] for row in frameworks if row["cohort"] != "(missing)"]
        if len(named_fw) >= 2:
            nvidia_pair = paired_on_tasks(
                db, "nvidia", named_fw[0], named_fw[1], field="agent_framework"
            )
        payload = {
            "totals": totals,
            "known_outcome_denominator": known,
            "success_rate_known_outcomes": success_rate(
                int(totals.get("success") or 0), int(totals.get("unsuccessful") or 0)
            ),
            "by_source": data["by_source"],
            "by_model": data["by_model"],
            "by_framework": data["by_framework"],
            "categories": data["categories"],
            "steps": data["steps"],
            "repositories": data["repositories"],
            "batches": data["batches"],
            "nebius_model_cohorts": models,
            "nvidia_framework_cohorts": frameworks,
            "nebius_pair": pair,
            "nvidia_framework_pair": nvidia_pair,
            "missing": {
                "duration_ms": totals.get("duration_missing"),
                "input_tokens": totals.get("input_tokens_missing"),
                "output_tokens": totals.get("output_tokens_missing"),
                "estimated_cost": totals.get("cost_missing"),
            },
        }
    finally:
        db.close()
    out = Path("results/measured.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
