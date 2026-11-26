"""Label a run from source fields first, and from text only as a heuristic.

The source outcome is never rewritten into a tool failure by default.
"""

from __future__ import annotations

from src.telemetry.records import NormalizedRun
from src.telemetry.taxonomy import (
    ENVIRONMENT,
    INVALID_CODE,
    TEST_FAILURE,
    TIMEOUT,
    TOOL_EXECUTION,
    UNKNOWN,
    UNSUCCESSFUL,
)


def _has_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(needle in text for needle in needles)


def classify(run: NormalizedRun) -> tuple[str | None, str, str]:
    """Return category, evidence kind, and a short note that names the field."""
    if run.task_outcome == "success":
        return None, "none", "Source outcome is success. No failure category is assigned."
    if run.task_outcome == "unknown":
        return UNKNOWN, "direct", "Source outcome is missing or marked unavailable."

    label = (run.source_outcome_label or "").lower()
    observations = "\n".join(
        event.observation or "" for event in run.events if event.observation
    ).lower()
    # eval logs are carried on the evidence note input via observations of type eval,
    # and also via events whose event_type is "evaluation".
    evaluation = "\n".join(
        event.observation or ""
        for event in run.events
        if event.event_type == "evaluation" and event.observation
    ).lower()

    if "timeout" in label or "exit_context" in label:
        return (
            TIMEOUT,
            "direct",
            f"Source exit status is {run.source_outcome_label!r}.",
        )
    if _has_any(evaluation, ("patch does not apply", "error: patch failed", "patch failed")):
        return INVALID_CODE, "direct", "Evaluation log says the patch did not apply."
    if _has_any(evaluation, ("modulenotfounderror", "no module named", "importerror")):
        return ENVIRONMENT, "direct", "Evaluation log names a missing module."
    if "assertionerror" in evaluation or (
        "failed" in evaluation and ("pytest" in evaluation or "test_" in evaluation)
    ):
        return TEST_FAILURE, "direct", "Evaluation log contains a test failure."
    if _has_any(observations, ("modulenotfounderror", "no module named", "command not found")):
        return ENVIRONMENT, "direct", "A tool observation names a missing command or module."
    if _has_any(
        observations,
        ("traceback (most recent call last)", "command failed", "non-zero exit", "returncode"),
    ):
        return (
            TOOL_EXECUTION,
            "heuristic",
            "An observation contains an execution error. It may be the bug under repair, so this label is a heuristic.",
        )
    return (
        UNSUCCESSFUL,
        "direct",
        "Source outcome is unsuccessful. No tool, test, environment, or patch-apply error was identified.",
    )


def apply_classification(run: NormalizedRun) -> NormalizedRun:
    category, evidence, note = classify(run)
    run.failure_category = category
    run.failure_evidence = evidence
    run.failure_evidence_note = note
    return run
