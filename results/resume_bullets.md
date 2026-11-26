# Draft bullets

Personal project, past tense. Numbers are the ones in `results/REPORT.md`.

Built an idempotent **FastAPI** and **SQLite** ingest for **300** **Nebius** and **NVIDIA** coding-agent trajectories, preventing **300** duplicate rows on replay and leaving token, cost, and duration null when the source omitted them.

Classified **196** unsuccessful recorded runs from source fields, grouped similar traces with **TF-IDF**, and measured local **GET /v1/runs** throughput at **875** requests/second with **p95 latency of 18 ms** on **SQLite**.
