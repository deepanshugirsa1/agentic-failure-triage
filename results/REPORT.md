# Measured results

Every count below was produced on this machine on 26 Nov 2026. Sources are the warehouse queries, `results/measured.json`, `results/ingest_batches.json`, `results/ingest_replay.json`, `results/clusters.json`, `results/load_test.json`, and `pytest` (20 passed).

## Ingest

| Item | Value | Source |
| --- | --- | --- |
| Runs in `agent_runs` | 300 | `SELECT COUNT(*) FROM agent_runs` |
| Events in `agent_events` | 25,084 | `SELECT COUNT(*) FROM agent_events` |
| Nebius runs | 150 | `measured.json` `by_source` |
| NVIDIA runs | 150 | `measured.json` `by_source` |
| Local runs | 0 | no `local` source row |
| First load inserted | 150 Nebius + 150 NVIDIA | `results/ingest_batches.json` |
| First load quarantined | 0 | `results/ingest_batches.json` |
| Replay duplicates prevented | 150 Nebius + 150 NVIDIA | `results/ingest_replay.json` |
| Quarantine table | 0 | `SELECT COUNT(*) FROM quarantine` |

The replay scanned the same prefixes again. `agent_runs` stayed at 300. Batch totals in `measured.json` sum both passes: scanned 300, inserted 150, duplicates 150 per source.

Normalized records equal inserted runs. The public sample produced no rejected rows. Malformed-row quarantine is covered by `tests/test_ingest.py` and `tests/test_api.py`, not by this download.

## Outcomes

| Outcome | Runs |
| --- | --- |
| Success | 100 |
| Unsuccessful | 196 |
| Unknown | 4 |
| Known-outcome denominator | 296 |
| Success rate | 100/296 = 0.33783783783783783 |

Unknown rows are the four NVIDIA records with `resolved=-1`, all `MiniMax-M2.5`. They are excluded from the success rate.

| Source | Success | Unsuccessful | Unknown |
| --- | --- | --- | --- |
| nebius | 17 | 133 | 0 |
| nvidia | 83 | 63 | 4 |

## Failure categories

| Category | Evidence | Runs |
| --- | --- | --- |
| (none, success) | none | 100 |
| unsuccessful_task_completion | direct | 53 |
| timeout_or_resource | direct | 45 |
| tool_execution_failure | heuristic | 42 |
| environment_or_dependency | direct | 33 |
| test_failure | direct | 23 |
| unknown | direct | 4 |

Labeled failures: 200. That is every non-success run. Successes have no failure category.

## Missing telemetry

| Field | Runs where the value is null |
| --- | --- |
| duration_ms | 300 |
| input_tokens | 300 |
| output_tokens | 300 |
| estimated_cost | 300 |

## Steps

Mean `event_count` on success: 91.28 (n = 100). Mean `event_count` on unsuccessful: 78.10714285714286 (n = 196). From `measured.json` `steps`.

## Tool status

From `agent_events`: `tool_status` null 13,346, ok 10,208, error 1,530. Error events by run outcome: unsuccessful 1,040, success 475, unknown 15. Tool name is null on the error rows.

## Clusters

`python -m src.pipelines.run_agent_triage` clustered 196 unsuccessful runs into 8 TF-IDF groups and kept 121 after near-duplicate filtering. Cluster 6 holds the 11 `AnalogJ/lexicon` runs described in `results/FINDINGS.md`.

## API load

`python scripts/load_test.py`. 200 requests, 8 workers, `GET /v1/runs?limit=20`. SQLite warehouse with the concurrency lock.

| Mode | Wall seconds | Throughput (req/s) | p50 (ms) | p95 (ms) |
| --- | --- | --- | --- | --- |
| Starlette TestClient | 0.3906455999240279 | 511.9730006914084 | 13.720399932935834 | 25.840200018137693 |
| uvicorn `http://127.0.0.1:8765/v1/runs` | 0.22849080001469702 | 875.3087651106109 | 7.6527000637725 | 18.076200038194656 |

These are one local run. They are not a capacity plan.

## Tests

`pytest -q`: 20 passed, 2 warnings, about 5 seconds, Python 3.12.10. Coverage was not measured. `ruff check` and `ruff format --check` passed on `src`, `tests`, `scripts`, and `app`.
