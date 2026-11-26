"""Failure categories for recorded coding-agent runs.

These sit beside the original autonomy categories in ``configs/owners.yaml``.
A label is either direct evidence from a source field or a heuristic over text.
An unsuccessful task is not a tool failure unless a tool observation says so.
"""

from __future__ import annotations

TOOL_EXECUTION = "tool_execution_failure"
INVALID_CODE = "invalid_code_change"
TEST_FAILURE = "test_failure"
ENVIRONMENT = "environment_or_dependency"
TIMEOUT = "timeout_or_resource"
UNSUCCESSFUL = "unsuccessful_task_completion"
UNKNOWN = "unknown"

FAILURE_CATEGORIES = (
    TOOL_EXECUTION,
    INVALID_CODE,
    TEST_FAILURE,
    ENVIRONMENT,
    TIMEOUT,
    UNSUCCESSFUL,
    UNKNOWN,
)

OUTCOMES = ("success", "unsuccessful", "unknown")
EVIDENCE = ("direct", "heuristic", "none")
