# Metrics dictionary

A recorded benchmark success rate is not a production customer-success rate. Model and framework comparisons below are observational. They are not estimates of a causal effect unless a paired section says the same `task_id` was observed in both cohorts, and even then the harness, prompts, and sampling can differ.

Null telemetry is null. Token counts, cost, and duration are omitted from averages when the source did not record them. They are not filled with zero.

| Metric | Definition | Denominator |
| --- | --- | --- |
| Runs | Rows in `agent_runs` after idempotent ingest | All ingested runs |
| Success | `task_outcome = success`. Nebius `target = true`. NVIDIA `resolved = 1` | — |
| Unsuccessful | Nebius `target = false`. NVIDIA `resolved = 0`. A local file is not marked unsuccessful merely because it exited `submitted` | — |
| Unknown outcome | NVIDIA `resolved` other than 0 or 1, a missing Nebius `target`, or a local file whose exit status is not an evaluation result | All runs |
| Unknown-outcome rate | Unknown runs / all runs | All runs |
| Success rate | Success / (success + unsuccessful) | Known outcomes only. Unknown runs are excluded |
| Success rate by model | Same rate, grouped by `model_name` and source | Known outcomes in that model and source |
| Success rate by framework | Same rate, grouped by `agent_framework` | Known outcomes in that framework |
| Tool-call count | Events whose type is `tool_call` or `action` and that have a tool name | Runs |
| Tool failures | Events with `tool_status = error` | Tool and observation events |
| Failure category | See `src/telemetry/classify.py`. Direct evidence is a source field or evaluation log. A heuristic is a text match and is not a root cause | Unsuccessful runs, plus unknown runs labeled `unknown` |
| Unsuccessful task completion | Source says the task failed, and no tool, test, environment, or patch-apply error was identified | Unsuccessful runs |
| Steps | `event_count`, including the evaluation excerpt when one was present | Success runs and unsuccessful runs, reported separately |
| Evaluation coverage | Runs whose source outcome label is present. Every ingested public row has one. Local files without an evaluation stay unknown | All runs |
| Duration, tokens, cost | Averages over non-null values only | Runs where that field was present in the source |
| Human interventions | Not reported. The public schemas used here do not mark a human turn | — |
| Paired difference | On tasks with exactly one known outcome in each cohort, p(B success) − p(A success), with a Wald interval | Tasks that meet that rule. Ambiguous or unknown tasks are excluded and counted |

Failure categories:

- `tool_execution_failure` — heuristic when an observation contains an execution error. It may be the bug the agent was asked to fix.
- `invalid_code_change` — direct, when the evaluation log says the patch did not apply.
- `test_failure` — direct, when the evaluation log contains a pytest or assertion failure.
- `environment_or_dependency` — direct, when a log names a missing module or command.
- `timeout_or_resource` — direct, when the source exit status contains `timeout` or `exit_context`.
- `unsuccessful_task_completion` — direct from the source outcome alone.
- `unknown` — direct, when the source did not provide an outcome.
