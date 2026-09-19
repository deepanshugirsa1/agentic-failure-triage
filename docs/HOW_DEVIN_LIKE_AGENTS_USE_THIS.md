# How Devin-like agents use this

This project is a **data layer for coding-agent reliability**, not a toy chatbot demo.

## Mapping to an AI software engineer (e.g. Devin)

| Agent system concern | What this repo provides |
|----------------------|-------------------------|
| Run telemetry | Eval schema with `run_id`, `task_id`, tokens, latency |
| Failure understanding | Fixed taxonomy (`wrong_edit`, `tool_timeout`, …) |
| Noise reduction | Clustering + near-duplicate collapse |
| Ownership | Route to Tools / Retrieval / Planning / Codegen / Eval |
| Regression tracking | Cluster counts by `agent_version` and severity |
| Human review | Fix proposals with evidence packs |

## Recommended production wiring

1. **Emit** one eval event per failed agent run (JSONL or warehouse table).
2. **Schedule** `run_triage` after each eval suite (Airflow / cron / CI).
3. **Open tickets** only for new/growing P0 clusters (not every raw failure).
4. **Load** `data/export/*.csv` into Metabase or your warehouse for:
   - P0 cluster volume by agent version
   - Mean latency / tokens by failure class
   - Owner-team workload
5. **Gate releases** when a new agent version increases P0 cluster rate beyond threshold.

## What an HM should look for in this repo

- `configs/failure_taxonomy.yaml` — opinionated, interviewable taxonomy
- `docs/EVAL_SCHEMA.md` — clear contract for instrumenting agents
- `data/sample/triage_report.json` — real sample run output
- `data/export/mart_*.csv` — BI-ready marts without extra glue
- `tests/` — routing and taxonomy coverage
