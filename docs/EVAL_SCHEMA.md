# Eval schema

Canonical event schema for coding-agent evaluation failures.

## Required fields

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `issue_id` | string | yes | Stable unique id (`AF-00001`) |
| `run_id` | string | yes | One agent execution attempt |
| `task_id` | string | yes | Eval harness task id |
| `agent_version` | string | yes | Build / prompt / model label under test |
| `failure_class` | string | yes | Must exist in `configs/failure_taxonomy.yaml` |
| `stage` | string | yes | Pipeline stage owning the failure |
| `severity` | string | yes | `P0`, `P1`, or `P2` |
| `text` | string | yes | Human-readable failure summary |
| `category_hint` | string | no | Usually equals `stage`; used for owner routing |
| `latency_ms` | int | no | End-to-end run latency |
| `tokens_in` | int | no | Prompt / context tokens |
| `tokens_out` | int | no | Completion tokens |
| `success` | bool | no | Always `false` for this backlog |

## Example

```json
{
  "issue_id": "AF-00042",
  "run_id": "run_4812",
  "task_id": "TASK-0091",
  "agent_version": "devin-sim-1.1",
  "failure_class": "wrong_edit",
  "stage": "codegen",
  "severity": "P0",
  "category_hint": "codegen",
  "text": "Wrong edit on src/db.py for task TASK-0091; expected change in tests/test_api.py",
  "latency_ms": 18240,
  "tokens_in": 12040,
  "tokens_out": 890,
  "success": false
}
```

## Downstream marts

| Mart | Grain | Use |
|------|-------|-----|
| `mart_failure_events` | issue | Raw attributed + routed failures |
| `mart_failure_clusters` | cluster | Volume / severity / owner rollups |
| `mart_fix_proposals` | issue | Suggested remediation text |
