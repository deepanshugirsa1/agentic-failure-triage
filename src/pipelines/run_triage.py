"""End-to-end offline triage pipeline for coding-agent eval failures."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from src.clustering.embed_cluster import cluster_issues, dedupe_within_clusters
from src.graph.triage_graph import TriageState, node_propose_fix, node_route, run_graph
from src.routing.owners import load_owners, route_issue


def load_jsonl(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            rows.append(json.loads(line))
    return rows


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            flat = dict(r)
            if isinstance(flat.get("owner"), dict):
                flat["owner_team"] = flat["owner"].get("team")
                flat["owner_slack"] = flat["owner"].get("slack")
                flat["owner_reason"] = flat["owner"].get("reason")
            w.writerow(flat)


def cluster_summary(routed: list[dict]) -> list[dict]:
    buckets: dict[int, list[dict]] = defaultdict(list)
    for r in routed:
        buckets[int(r.get("cluster", -1))].append(r)
    out = []
    for cluster_id, items in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
        classes = sorted({i.get("failure_class") for i in items})
        severities = sorted({i.get("severity") for i in items})
        owner = items[0].get("owner", {}).get("team")
        out.append(
            {
                "cluster_id": cluster_id,
                "issue_count": len(items),
                "top_failure_classes": ",".join(c for c in classes if c),
                "severities": ",".join(s for s in severities if s),
                "owner_team": owner,
                "sample_text": items[0].get("text", "")[:180],
            }
        )
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/sample/failures.jsonl")
    parser.add_argument("--owners", default="configs/owners.yaml")
    parser.add_argument("--out", default="data/sample/triage_report.json")
    parser.add_argument("--export-dir", default="data/export")
    args = parser.parse_args()

    issues = load_jsonl(args.input)
    owners = load_owners(args.owners)
    texts = [i["text"] for i in issues]
    labels, (_vec, X, _model) = cluster_issues(texts)
    keep = dedupe_within_clusters(texts, labels, X)

    state = TriageState(issues=issues, labels=list(map(int, labels)), keep=keep)

    def route_node(s: TriageState) -> TriageState:
        return node_route(s, lambda text, cat: route_issue(text, cat, owners))

    state = run_graph(state, [route_node, node_propose_fix])
    clusters = cluster_summary(state.routed)

    out = {
        "summary": state.report,
        "clusters": clusters[:25],
        "proposals": state.proposals[:50],
        "how_agents_use_this": (
            "Ingest coding-agent run telemetry → cluster near-duplicate failures → "
            "attribute by taxonomy → route to owning agent teams → track regressions in BI."
        ),
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)

    export = Path(args.export_dir)
    write_csv(
        export / "mart_failure_events.csv",
        state.routed,
        [
            "issue_id",
            "run_id",
            "task_id",
            "agent_version",
            "failure_class",
            "stage",
            "severity",
            "cluster",
            "latency_ms",
            "tokens_in",
            "tokens_out",
            "owner_team",
            "owner_slack",
            "text",
        ],
    )
    write_csv(
        export / "mart_failure_clusters.csv",
        clusters,
        [
            "cluster_id",
            "issue_count",
            "top_failure_classes",
            "severities",
            "owner_team",
            "sample_text",
        ],
    )
    write_csv(
        export / "mart_fix_proposals.csv",
        state.proposals,
        ["issue_id", "failure_class", "severity", "proposed_fix"],
    )

    print(json.dumps(state.report, indent=2))
    print(f"Wrote report -> {args.out}")
    print(f"Wrote Metabase-ready marts -> {export}")


if __name__ == "__main__":
    main()
