"""Streamlit view of the warehouse. Every number is a query, not a hardcoded chart."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analytics.metrics import success_rate, summary
from src.telemetry.db import Database

DEFAULT_URL = os.environ.get("DATABASE_URL", "sqlite:///data/warehouse/agent_telemetry.db")


def _db_exists(url: str) -> bool:
    if not url.startswith("sqlite"):
        return True
    raw = url.removeprefix("sqlite:///")
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    return path.exists()


def main() -> None:
    st.set_page_config(page_title="Agent execution telemetry", layout="wide")
    st.title("Agent execution telemetry")
    st.caption(
        "Recorded Nebius and NVIDIA trajectories, plus any local files you ingested. "
        "A benchmark success rate is not a production customer-success rate."
    )
    if not _db_exists(DEFAULT_URL):
        st.info("No warehouse yet. Run `python -m src.telemetry` first.")
        return
    db = Database(DEFAULT_URL)
    db.connect()
    try:
        data = summary(db)
        totals = data["totals"] or {}
        runs = int(totals.get("runs") or 0)
        if runs == 0:
            st.info("The warehouse has no runs yet.")
            return
        known = int(totals["success"] or 0) + int(totals["unsuccessful"] or 0)
        rate = success_rate(int(totals["success"] or 0), int(totals["unsuccessful"] or 0))
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Runs", runs)
        c2.metric("Success rate (known outcomes)", "n/a" if rate is None else f"{rate:.1%}")
        c3.metric("Known-outcome denominator", known)
        c4.metric("Unknown outcomes", int(totals["unknown"] or 0))
        st.caption(
            f"Success rate uses {known} runs with a success or unsuccessful label. Unknown outcomes stay out of that denominator."
        )

        source = st.selectbox("Source", ["all", "nebius", "nvidia", "local"])
        framework = st.text_input("Framework contains", "")
        model = st.text_input("Model contains", "")
        outcome = st.selectbox("Outcome", ["all", "success", "unsuccessful", "unknown"])
        repository = st.text_input("Repository contains", "")
        clauses = ["1=1"]
        params: list[str] = []
        if source != "all":
            clauses.append("source = ?")
            params.append(source)
        if framework:
            clauses.append("agent_framework LIKE ?")
            params.append(f"%{framework}%")
        if model:
            clauses.append("model_name LIKE ?")
            params.append(f"%{model}%")
        if outcome != "all":
            clauses.append("task_outcome = ?")
            params.append(outcome)
        if repository:
            clauses.append("repository LIKE ?")
            params.append(f"%{repository}%")
        where = " AND ".join(clauses)
        filtered = db.fetchall(
            f"""
            SELECT source, agent_framework, model_name, repository, task_outcome,
                   failure_category, failure_evidence, event_count, tool_call_count,
                   run_id, cluster_id
            FROM agent_runs WHERE {where}
            ORDER BY source, model_name, run_id
            LIMIT 500
            """,
            tuple(params),
        )
        st.subheader("Runs")
        st.dataframe(pd.DataFrame(filtered), width="stretch")

        st.subheader("By source")
        st.dataframe(pd.DataFrame(data["by_source"]), width="stretch")
        st.subheader("By model")
        st.dataframe(pd.DataFrame(data["by_model"]), width="stretch")
        st.subheader("By framework")
        st.dataframe(pd.DataFrame(data["by_framework"]), width="stretch")
        st.subheader("Failure categories")
        st.caption(
            "Direct evidence comes from a source field or evaluation log. Heuristic labels are text matches and are not root causes."
        )
        st.dataframe(pd.DataFrame(data["categories"]), width="stretch")
        st.subheader("Tool events")
        st.dataframe(pd.DataFrame(data["tools"]), width="stretch")
        steps = data["steps"] or {}
        st.subheader("Steps")
        st.write(
            {
                "mean events on success": steps.get("steps_success"),
                "success runs": steps.get("n_success"),
                "mean events on unsuccessful": steps.get("steps_unsuccessful"),
                "unsuccessful runs": steps.get("n_unsuccessful"),
            }
        )
        st.subheader("Repositories with the most unsuccessful runs in this sample")
        st.dataframe(pd.DataFrame(data["repositories"]), width="stretch")

        missing = {
            "duration_ms": int(totals.get("duration_missing") or 0),
            "input_tokens": int(totals.get("input_tokens_missing") or 0),
            "output_tokens": int(totals.get("output_tokens_missing") or 0),
            "estimated_cost": int(totals.get("cost_missing") or 0),
        }
        st.subheader("Fields the sources did not provide")
        st.caption(
            f"Counts are runs where the column is null, out of {runs}. Null is not stored as zero."
        )
        st.dataframe(
            pd.DataFrame([{"field": key, "missing_runs": value} for key, value in missing.items()]),
            width="stretch",
        )

        st.subheader("Failure clusters")
        clusters = db.fetchall("SELECT * FROM failure_clusters ORDER BY size DESC")
        if not clusters:
            st.info("Run `python -m src.pipelines.run_agent_triage` to group unsuccessful runs.")
        else:
            st.dataframe(pd.DataFrame(clusters), width="stretch")
            choice = st.selectbox(
                "Cluster drill-down",
                [row["cluster_id"] for row in clusters],
            )
            members = db.fetchall(
                """
                SELECT run_id, source, repository, model_name, failure_category, failure_evidence
                FROM agent_runs WHERE cluster_id = ? ORDER BY run_id LIMIT 50
                """,
                (int(choice),),
            )
            st.dataframe(pd.DataFrame(members), width="stretch")
            if members:
                run_id = st.selectbox("Trajectory excerpts", [row["run_id"] for row in members])
                events = db.fetchall(
                    """
                    SELECT event_sequence, event_type, tool_name, tool_status, observation
                    FROM agent_events WHERE run_id = ? ORDER BY event_sequence
                    """,
                    (run_id,),
                )
                st.dataframe(pd.DataFrame(events), width="stretch")
    finally:
        db.close()


if __name__ == "__main__":
    main()
