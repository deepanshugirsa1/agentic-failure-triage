"""Cluster unsuccessful coding-agent runs with the existing TF-IDF pipeline.

Clusters group similar observation text. They do not establish a root cause.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from src.clustering.embed_cluster import (
    cluster_issues,
    cluster_representatives,
    dedupe_within_clusters,
    top_terms_for_cluster,
)
from src.graph.triage_graph import TriageState, node_propose_fix, node_route, run_graph
from src.routing.owners import load_owners, route_issue
from src.telemetry.db import Database


def cluster_failures(db: Database, owners_path: str = "configs/owners.yaml") -> dict:
    runs = db.fetchall(
        """
        SELECT run_id, failure_category, repository, model_name, agent_framework, source
        FROM agent_runs
        WHERE task_outcome = 'unsuccessful'
        ORDER BY run_id
        """
    )
    if not runs:
        return {"clusters": [], "note": "No unsuccessful runs are loaded."}
    texts = []
    for run in runs:
        observations = db.fetchall(
            """
            SELECT observation FROM agent_events
            WHERE run_id = ? AND event_type IN ('observation', 'evaluation', 'action')
            ORDER BY event_sequence
            """,
            (run["run_id"],),
        )
        snippet = " ".join(row["observation"] or "" for row in observations)[:4000]
        category = run["failure_category"] or "unknown"
        texts.append(f"{category} {snippet}".strip() or category)
    labels, (vectorizer, matrix, model) = cluster_issues(texts, n_clusters=8, seed=0)
    keep = dedupe_within_clusters(texts, labels, matrix)
    reps = cluster_representatives(matrix, labels, model)
    owners = load_owners(owners_path)
    issues = [
        {"issue_id": run["run_id"], "text": texts[i], "category_hint": run["failure_category"]}
        for i, run in enumerate(runs)
    ]
    state = TriageState(issues=issues, labels=list(map(int, labels)), keep=keep)

    def route_node(current: TriageState) -> TriageState:
        return node_route(current, lambda text, cat: route_issue(text, cat, owners))

    state = run_graph(state, [route_node, node_propose_fix])
    db.execute("DELETE FROM failure_clusters")
    clusters = []
    for cluster in sorted(set(int(label) for label in labels)):
        members = [runs[i] for i, label in enumerate(labels) if int(label) == cluster]
        for run in members:
            db.execute(
                "UPDATE agent_runs SET cluster_id = ? WHERE run_id = ?", (cluster, run["run_id"])
            )
        terms = top_terms_for_cluster(vectorizer, matrix, labels, cluster)
        representative = runs[reps[cluster]]["run_id"]
        categories = Counter(run["failure_category"] or "unknown" for run in members)
        repos = Counter(run["repository"] or "(missing)" for run in members)
        summary = (
            f"{len(members)} unsuccessful runs share similar text. "
            f"Most common source label: {categories.most_common(1)[0][0]}. "
            f"Most common repository: {repos.most_common(1)[0][0]}. "
            "Terms describe the text, not a diagnosed root cause."
        )
        db.execute(
            """
            INSERT INTO failure_clusters (cluster_id, size, top_terms, representative_run_id, summary)
            VALUES (?,?,?,?,?)
            """,
            (cluster, len(members), ", ".join(terms), representative, summary),
        )
        clusters.append(
            {
                "cluster_id": cluster,
                "size": len(members),
                "top_terms": terms,
                "representative_run_id": representative,
                "summary": summary,
                "categories": dict(categories),
                "repositories": dict(repos.most_common(5)),
                "models": dict(Counter(run["model_name"] or "(missing)" for run in members)),
                "kept_after_dedupe": sum(
                    1 for i, label in enumerate(labels) if int(label) == cluster and keep[i]
                ),
            }
        )
    db.commit()
    return {
        "input_unsuccessful": len(runs),
        "kept_after_dedupe": int(sum(keep)),
        "routed": len(state.routed),
        "clusters": clusters,
        "note": "TF-IDF groups similar observations. It does not identify a causal root cause.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cluster unsuccessful agent runs already in the warehouse."
    )
    parser.add_argument("--database", default="sqlite:///data/warehouse/agent_telemetry.db")
    parser.add_argument("--out", default="results/clusters.json")
    args = parser.parse_args()
    db = Database(args.database)
    db.connect()
    try:
        report = cluster_failures(db)
    finally:
        db.close()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"clusters": len(report.get("clusters", [])), "out": str(out)}, indent=2))


if __name__ == "__main__":
    main()
