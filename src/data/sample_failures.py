"""Generate a synthetic coding-agent evaluation failure backlog.

Mirrors the shape of failures from AI software-engineer agents
(tool use, retrieval, planning, codegen, eval gates).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]
TAXONOMY_PATH = ROOT / "configs" / "failure_taxonomy.yaml"

TEMPLATES = [
    ("tool_error", "Tool `{tool}` failed on task {task}: {detail}"),
    ("tool_timeout", "Tool `{tool}` timed out after {secs}s on task {task}"),
    ("wrong_edit", "Wrong edit on {path} for task {task}; expected change in {expected}"),
    ("hallucinated_api", "Hallucinated API `{symbol}` imported in {path} on task {task}"),
    ("test_fail", "Eval gate failed on task {task}: {n_fail} tests red after agent done"),
    ("wrong_file", "Retrieved irrelevant file {path} for task {task}; needed {expected}"),
    ("context_overflow", "Context overflow dropped instructions for task {task}"),
    ("plan_loop", "Planning loop: repeated step `{step}` {n} times on task {task}"),
    ("permission_denied", "Permission denied for `{tool}` under sandbox on task {task}"),
    ("flaky_eval", "Flaky eval harness flake on task {task}; rerun passed"),
]

DETAILS = [
    "exit_code=1",
    "ENOENT",
    "JSON schema mismatch",
    "unexpected empty stdout",
    "rate limited",
]
TOOLS = ["shell", "read_file", "apply_patch", "run_tests", "search_code", "browser"]
PATHS = ["src/app.py", "src/db.py", "tests/test_api.py", "README.md", "pkg/utils.ts"]
STEPS = ["gather_context", "propose_patch", "run_tests", "fix_imports"]


def load_taxonomy() -> dict:
    with TAXONOMY_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)["classes"]


def generate(n: int, seed: int = 42) -> list[dict]:
    rng = np.random.default_rng(seed)
    taxonomy = load_taxonomy()
    agent_versions = ["devin-sim-0.9", "devin-sim-1.0", "devin-sim-1.1"]
    rows = []
    for i in range(n):
        cls, tmpl = TEMPLATES[int(rng.integers(0, len(TEMPLATES)))]
        meta = taxonomy[cls]
        task = f"TASK-{int(rng.integers(1, 200)):04d}"
        tool = TOOLS[int(rng.integers(0, len(TOOLS)))]
        path = PATHS[int(rng.integers(0, len(PATHS)))]
        expected = PATHS[int(rng.integers(0, len(PATHS)))]
        text = tmpl.format(
            tool=tool,
            task=task,
            detail=DETAILS[int(rng.integers(0, len(DETAILS)))],
            secs=int(rng.integers(30, 180)),
            path=path,
            expected=expected,
            symbol=f"fake_{int(rng.integers(1, 40))}",
            n_fail=int(rng.integers(1, 8)),
            step=STEPS[int(rng.integers(0, len(STEPS)))],
            n=int(rng.integers(3, 12)),
        )
        # Intentional near-duplicates for dedupe demos
        if i % 17 == 0 and rows:
            text = rows[int(rng.integers(0, len(rows)))]["text"]
            cls = rows[-1]["failure_class"]
            meta = taxonomy[cls]
            task = rows[-1]["task_id"]
        rows.append(
            {
                "issue_id": f"AF-{i:05d}",
                "run_id": f"run_{int(rng.integers(1000, 9999))}",
                "task_id": task,
                "agent_version": agent_versions[int(rng.integers(0, len(agent_versions)))],
                "failure_class": cls,
                "stage": meta["stage"],
                "severity": meta["severity"],
                "category_hint": meta["stage"],
                "text": text,
                "latency_ms": int(rng.integers(200, 45000)),
                "tokens_in": int(rng.integers(500, 40000)),
                "tokens_out": int(rng.integers(50, 8000)),
                "success": False,
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=500)
    parser.add_argument("--out", default="data/sample/failures.jsonl")
    args = parser.parse_args()
    rows = generate(args.n)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"Wrote {len(rows)} failures -> {out}")


if __name__ == "__main__":
    main()
