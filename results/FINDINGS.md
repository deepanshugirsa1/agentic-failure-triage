# Findings: repeated attempts on one Nebius instance

Date of the warehouse queries: 26 Nov 2026. Sample: the prefix described in `results/reproducibility.json`. This note reports what that sample shows. It does not claim a causal ranking of agents.

## Question

In this bounded sample, do unsuccessful runs share a repeated, evidence-backed pattern, and can two configurations be compared on the same tasks?

## What is comparable

Paired comparison requires one known outcome in each cohort for the same `task_id`.

- Nebius `swe-agent-llama-70b` versus `swe-agent-llama-8b`: 11 tasks appear in the union. 9 are present in only one model. 2 have more than one trajectory on a side. Paired n is 0. No interval is reported.
- NVIDIA `swe-agent` versus `openhands` in this prefix: 100 tasks, all present in only one framework. Paired n is 0.

The descriptive rates below use known outcomes only. Unknown outcomes stay out of the denominator. Wilson intervals use z = 1.959964.

| Cohort | Source | Success / known | Rate | 95% Wilson interval |
| --- | --- | --- | --- | --- |
| swe-agent-llama-70b | nebius | 16/140 | 0.114 | 0.072 – 0.178 |
| swe-agent-llama-8b | nebius | 1/10 | 0.100 | 0.018 – 0.404 |
| swe-agent | nvidia | 33/56 | 0.589 | 0.459 – 0.708 |
| openhands | nvidia | 19/40 | 0.475 | 0.329 – 0.625 |
| mini-swe-agent | nvidia | 19/30 | 0.633 | 0.455 – 0.781 |
| claude-code | nvidia | 12/20 | 0.600 | 0.387 – 0.781 |

The 8b interval covers the 70b rate. The NVIDIA framework intervals overlap. These rows also come from different prefixes of different splits, so the task mix is not the same. The table is a description of this sample.

## Observed pattern

All 11 trajectories in the sample with repository `AnalogJ/lexicon` are the same task, `AnalogJ__lexicon-336`, the same model, `swe-agent-llama-70b`, and unsuccessful. There is no successful attempt of this instance in the prefix.

The source labels split:

- 6 runs have `target=False` and `exit_status=submitted`. The evaluation log matched the test-failure rule. Category `test_failure`, evidence `direct`.
- 5 runs have `exit_status=submitted (exit_context)`. Category `timeout_or_resource`, evidence `direct`, because an exit status containing `exit_context` is classified before the evaluation log is read.

TF-IDF cluster 6 contains exactly these 11 runs. The highest terms are `lexicon` and `memset`. The representative run is `nebius:68195a1450865274106246d0d0296a1d6807b88e:ee4e74a5ffa7a33620ce81df264dd5b9`. Its evaluation excerpt shows `lexicon/providers/memset.py` applying cleanly, and its assigned category is the exit status, not a test assertion. Near-duplicate filtering kept 6 of the 11 texts.

The cluster groups trajectories about the same issue. It does not decide whether the shared cause is the context limit, a failing test, or the underlying bug. Those distinctions come from the source fields and the rules in `src/telemetry/classify.py`.

Across the whole Nebius prefix, 45 unsuccessful runs are `timeout_or_resource` from an exit status of `submitted (exit_context)` (43) or `exit_context` (2). Two further `exit_context` runs have `target=True` and stay successes with no failure category.

## Limitations

- The prefix over-represents instances that happen to sit at the start of the file. Eleven copies of one instance is a property of that order.
- An evaluation log can contain a test failure and an `exit_context` status. The stored category is the exit status.
- Tool observations that contain a traceback are `tool_execution_failure` with evidence `heuristic`. That text may be the bug under repair. 1,530 events have `tool_status=error` (1,040 on unsuccessful runs, 475 on successful runs, 15 on unknown runs). The tool name on those events is null. Successful runs contain error observations, so an error event is not a failed task.
- No duration, token, or cost field was present. Those columns are null on all 300 runs.
- No local agent file was ingested.
