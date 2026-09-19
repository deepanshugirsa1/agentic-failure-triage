# Failure taxonomy

Source of truth: `configs/failure_taxonomy.yaml`.

## Design rules

1. Every failure maps to exactly one `failure_class`.
2. `stage` is the owning subsystem (not the symptom).
3. Severity is fixed per class so dashboards stay comparable across agent versions.
4. `flaky_eval` is P2 so harness noise never outranks real agent regressions.

## Classes

| Class | Stage | Severity | When to use |
|-------|-------|----------|-------------|
| `tool_error` | tool_use | P0 | Tool returned error / unexpected payload |
| `tool_timeout` | tool_use | P0 | Tool exceeded deadline |
| `permission_denied` | tool_use | P1 | Sandbox blocked the action |
| `wrong_file` | retrieval | P1 | Retrieved / opened irrelevant file |
| `context_overflow` | retrieval | P1 | Required instructions dropped from context |
| `plan_loop` | planning | P1 | Same planning step repeated without progress |
| `wrong_edit` | codegen | P0 | Incorrect patch or wrong target file |
| `hallucinated_api` | codegen | P0 | Non-existent symbol / API / package |
| `test_fail` | evaluation | P0 | Tests red after agent claimed done |
| `flaky_eval` | evaluation | P2 | Harness flake; rerun passed |

## Attribution flow

```
raw text → failure_class (generator / classifier)
         → stage + severity (taxonomy join)
         → owner team (configs/owners.yaml)
```
