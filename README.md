# Agent execution telemetry and failure triage

This repository records coding-agent trajectories, normalizes them into runs and events, and reports reliability metrics from that warehouse. The original offline triage for synthetic driving failures is still here and still runs.

The measured warehouse is SQLite. A Postgres URL is accepted when `psycopg` is installed. That path was not the one measured in `results/REPORT.md`. SQLite serves one writer at a time. Request threads share one connection behind a lock, with WAL and a busy timeout.

```mermaid
flowchart LR
  subgraph sources [Sources]
    Nebius[Nebius SWE-agent trajectories]
    Nvidia[NVIDIA Open-SWE-Traces]
    Local[Local SWE-agent or OpenHands file]
  end
  subgraph ingest [Ingest]
    Norm[Normalize and classify]
    API[FastAPI]
    DB[(SQLite warehouse)]
    Quar[Quarantine]
  end
  subgraph analysis [Analysis]
    Metrics[Metric queries]
    Pair[Cohort comparison]
    Cluster[TF-IDF clusters]
    Dash[Streamlit]
  end
  Nebius --> Norm
  Nvidia --> Norm
  Local --> Norm
  API --> Norm
  Norm --> DB
  Norm --> Quar
  DB --> Metrics
  DB --> Pair
  DB --> Cluster
  Cluster --> DB
  DB --> Dash
```

| Piece | Responsibility |
| --- | --- |
| `src/telemetry` | Stream a bounded sample, normalize schemas, classify, write idempotently |
| `src/api` | Health check, submit one run or a batch, list runs with filters and pagination |
| `src/analytics` | Rates, denominators, Wilson intervals, paired comparison when tasks overlap |
| `src/pipelines/run_agent_triage.py` | TF-IDF clusters of unsuccessful runs, linked back to `run_id` |
| `src/pipelines/run_triage.py` | Original synthetic driving-failure triage |
| `app/dashboard.py` | Streamlit view of the warehouse |
| `results/` | Counts, clusters, load test, findings, and the reproducibility manifest |

## Datasets and versions

| Source | Dataset | Revision used | What was read |
| --- | --- | --- | --- |
| `nebius` | [nebius/SWE-agent-trajectories](https://huggingface.co/datasets/nebius/SWE-agent-trajectories) | `68195a1450865274106246d0d0296a1d6807b88e` | First 150 rows of `train` |
| `nvidia` | [nvidia/Open-SWE-Traces](https://huggingface.co/datasets/nvidia/Open-SWE-Traces) | `4fa4c2ae9afc6b397bc50391d43450c79993c138` | Prefixes of five splits, 150 rows |

NVIDIA prefixes, in order: `v2.0/sweagent` 40, `v2.0/openhands` 40, `v2.0/minisweagent` 30, `v2.0/claudecode` 20, `v1.0/sweagent` 20. The row `dataset_version` is the config name (`v2.0` or `v1.0`). The batch record stores the repository sha. Framework comes from the split name.

Sampling is the prefix of each split. It is deterministic and configurable. It is not a random draw, and it is not the full dataset. Streaming stops at the limit. The first parquet shard of a split is what the `datasets` library touches. Commands and patches inside trajectories are not executed.

Both datasets are **CC BY 4.0**. Nebius model outputs are also under the Llama 3.1 license, and each repository in a trajectory keeps its own license. Attribute the datasets when you reuse rows. CI uses the truncated excerpts in `tests/fixtures/` and does not download these datasets. See `tests/fixtures/PROVENANCE.md`.

No local SWE-agent or OpenHands file was present for this run, so the measured warehouse has no `local` rows. The adapter is covered by a format fixture that is not a recorded execution.

## Install

```bash
pip install -r requirements.txt
```

Python 3.12. Leave the Hugging Face cache on its default user path. Pointing `HF_DATASETS_CACHE` at a directory under a long OneDrive path can exceed the Windows path limit.

## Ingest

```bash
python -m src.telemetry --nebius-limit 150
```

Useful flags: `--skip-nebius`, `--skip-nvidia`, `--database sqlite:///data/warehouse/agent_telemetry.db`, `--local path\to\run.traj`. A second run of the same command writes no duplicate runs. The replay for this sample is `results/ingest_replay.json`.

Raw trajectories are not stored in git. The warehouse file `data/warehouse/agent_telemetry.db` is gitignored. Rebuild it with the command above.

## API and database

```bash
uvicorn src.api.app:app --host 127.0.0.1 --port 8000
```

`DATABASE_URL` defaults to `sqlite:///data/warehouse/agent_telemetry.db`. Use a `postgresql://` URL only after installing `psycopg`.

- `GET /health`
- `POST /v1/runs` and `POST /v1/runs/batch`
- `GET /v1/runs?source=&agent_framework=&model_name=&task_outcome=&repository=&limit=&offset=`
- `GET /v1/runs/{run_id}` and `GET /v1/runs/{run_id}/events`

An unknown `task_outcome` returns 422. A malformed batch row is quarantined and does not roll back valid rows in that batch.

Docker Compose runs the API on port 8000 with a SQLite file under `./data/warehouse`. Postgres is a profile, not the default:

```bash
docker compose up --build
docker compose --profile postgres up
```

The Compose Postgres service was not started for the numbers in `results/`.

## Dashboard

```bash
streamlit run app/dashboard.py
```

Filters are source, framework, model, outcome, and repository. Sources stay in separate rows. Cluster drill-down lists member runs and their event excerpts. Every figure is a query. Null duration, tokens, and cost stay null.

## Tests

```bash
ruff check src tests scripts app
ruff format --check src tests scripts app
pytest -q
```

GitHub Actions runs the same lint and `pytest` on Ubuntu. It does not download Hugging Face datasets. Coverage was not measured.

The original synthetic path:

```bash
python -m src.data.sample_failures --n 500 --out data/sample/failures.jsonl
python -m src.pipelines.run_triage --input data/sample/failures.jsonl --out data/sample/triage_report.json
```

## Reproduce the analysis

```bash
python -m src.telemetry --nebius-limit 150
python -m src.telemetry --nebius-limit 150 --out results/ingest_replay.json
python -m src.pipelines.run_agent_triage
python scripts/write_measured.py
python scripts/load_test.py
```

Metric definitions and denominators are in `docs/metrics.md`. The written comparison is `results/FINDINGS.md`. Counts from this machine are in `results/REPORT.md` and `results/reproducibility.json`.

## Licenses and limitations

- Benchmark success is a dataset label (`target` or `resolved`). It is not a production customer-success rate.
- Model and framework rates in this sample are observational. The NVIDIA prefixes share no `task_id` across frameworks, so no paired contrast was computed.
- Duration, token counts, and cost are null on all 300 ingested runs. They are not zeros.
- A tool-error string in an observation can be the bug the agent was asked to fix. Those labels are marked heuristic.
- `exit_context` is classified as a context or resource stop before the evaluation log is read.
- TF-IDF clusters group similar text. A cluster is not a diagnosed root cause.
- The public sample is a prefix of each split, so some instances appear many times and others never appear.
- Trajectory text is untrusted. Ingest redacts a few token shapes and truncates observations. It does not execute commands.

## What is and is not claimed

Stated plainly, because a reviewer will check.

- **The 300 rows are a prefix, not a random sample.** Ingest reads the first rows of each split and stops at the limit. There is no seed. This is not a random draw from either dataset, and it is not the full corpus.
- **SQLite is the measured engine.** The warehouse, the metric queries, and the load test ran on SQLite. A Postgres URL is accepted when `psycopg` is installed. That service was not started, and none of the numbers below were measured on Postgres.
- **Duration, tokens, and cost are null on all 300 runs.** The sources do not carry `duration_ms`, token counts, or cost. Those columns stay null. They are not zero-filled.
- **Which tool fails most is unanswerable from this data.** Tool name is null on error events. An error observation is not tied to a tool name, so a ranking of failing tools cannot be computed.
- **0.338 describes this slice, not these models.** Known-outcome success is 100/296 on the ingested prefixes. It is not a quality ranking of the models in the slice.

## Measured results

On 26 Nov 2026 this machine ingested **300** runs (150 Nebius, 150 NVIDIA), **25,084** events, **0** quarantined public rows, and a replay that prevented **300** duplicate runs. Known-outcome success was **100/296**. Local `GET /v1/runs` on uvicorn, 200 requests and 8 workers, measured **875.3** requests/second and **p95 18.1 ms**. The load-test record is `artifacts/load_test.json`. Full tables are in `results/REPORT.md`.
