# Agentic Autonomy Failure Triage

Production-style **coding-agent evaluation triage**: ingest AI software-engineer run failures, **cluster** near-duplicates, **attribute** them with a fixed failure taxonomy, **route** to owning teams, and export **BI-ready marts** for reliability dashboards.

Built for the same problem space as agents like **Devin**: when an autonomous coding agent fails a task, you need ranked, attributable signal — not a raw log dump.

## Why this exists

Coding agents fail in patterned ways (wrong edit, tool timeout, hallucinated API, test-gate fail). Without clustering + taxonomy + ownership:

- the same bug opens 40 tickets
- P0 regressions hide under noise
- eval teams cannot prove whether a model/prompt/tool change helped

This repo turns noisy **agent-run telemetry** into prioritized, actionable clusters.

## Architecture

```
agent eval runs (JSONL)
        │
        ▼
  failure taxonomy (configs/failure_taxonomy.yaml)
        │
        ▼
  TF-IDF cluster + near-dupe collapse
        │
        ▼
  attribute stage / severity → route owners (configs/owners.yaml)
        │
        ▼
  fix proposals + triage_report.json
        │
        ▼
  mart_failure_events / mart_failure_clusters / mart_fix_proposals  (CSV)
```

## Eval schema (canonical event)

| Field | Type | Meaning |
|-------|------|---------|
| `issue_id` | string | Unique failure id |
| `run_id` | string | Agent run identifier |
| `task_id` | string | Eval task the agent attempted |
| `agent_version` | string | Agent / model build under test |
| `failure_class` | enum | Taxonomy class (see below) |
| `stage` | enum | `tool_use` / `retrieval` / `planning` / `codegen` / `evaluation` |
| `severity` | enum | `P0` / `P1` / `P2` |
| `text` | string | Failure message / stack summary |
| `latency_ms` | int | Run latency |
| `tokens_in` / `tokens_out` | int | Token telemetry |

Full docs: [docs/EVAL_SCHEMA.md](docs/EVAL_SCHEMA.md) · [docs/FAILURE_TAXONOMY.md](docs/FAILURE_TAXONOMY.md) · [docs/HOW_DEVIN_LIKE_AGENTS_USE_THIS.md](docs/HOW_DEVIN_LIKE_AGENTS_USE_THIS.md)

## Failure taxonomy (excerpt)

| Class | Stage | Severity |
|-------|-------|----------|
| `tool_error` / `tool_timeout` | tool_use | P0 |
| `wrong_edit` / `hallucinated_api` | codegen | P0 |
| `test_fail` | evaluation | P0 |
| `wrong_file` / `context_overflow` | retrieval | P1 |
| `plan_loop` | planning | P1 |
| `flaky_eval` | evaluation | P2 |

## Quick start

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m src.data.sample_failures --n 500 --out data/sample/failures.jsonl
python -m src.pipelines.run_triage \
  --input data/sample/failures.jsonl \
  --out data/sample/triage_report.json \
  --export-dir data/export

pytest tests/ -q
```

Sample run output is committed under `data/sample/` and `data/export/` so reviewers can inspect without running anything.

## Sample report shape

```json
{
  "summary": {
    "input_issues": 500,
    "kept_after_dedupe": 470,
    "routed": 470,
    "by_failure_class": { "test_fail": 52, "wrong_edit": 48 },
    "by_severity": { "P0": 280, "P1": 160, "P2": 30 }
  }
}
```

## How Devin-like agents use this

1. **Instrument** each agent run with the eval schema above (success/fail, tool traces, task id).
2. **Ingest** failed runs into this pipeline (batch or near-real-time).
3. **Cluster + attribute** so identical root causes collapse into one ticket.
4. **Route** P0 clusters to Agent Tools / Retrieval / Codegen / Eval owners.
5. **Track** cluster volume and severity over agent versions in BI (CSV marts load cleanly into Metabase, Streamlit, or any warehouse).

See [docs/HOW_DEVIN_LIKE_AGENTS_USE_THIS.md](docs/HOW_DEVIN_LIKE_AGENTS_USE_THIS.md).

## Stack

Python, scikit-learn (TF-IDF + MiniBatchKMeans), PyYAML, pandas, pytest

## License

MIT
