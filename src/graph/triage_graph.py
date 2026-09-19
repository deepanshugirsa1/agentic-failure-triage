"""
Triage state machine for coding-agent evaluation failures.

Offline-first: cluster → dedupe → attribute → route → propose fix → export marts.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Callable


FIX_TEMPLATES = {
    "tool_use": "Harden tool schema validation and retries; add fixture covering this tool error path.",
    "retrieval": "Tighten retrieval filters and file-ranking; add grounding check before edits.",
    "planning": "Cap repeated planning steps; inject progress check and early-stop on loops.",
    "codegen": "Add API/symbol existence checks before apply_patch; expand regression tests.",
    "evaluation": "Stabilize eval gate; quarantine flaky tests; fail closed on P0 regressions.",
}


@dataclass
class TriageState:
    issues: list[dict]
    labels: list[int] = field(default_factory=list)
    keep: list[bool] = field(default_factory=list)
    routed: list[dict] = field(default_factory=list)
    proposals: list[dict] = field(default_factory=list)
    report: dict = field(default_factory=dict)


def node_route(state: TriageState, route_fn: Callable) -> TriageState:
    routed = []
    for i, issue in enumerate(state.issues):
        if state.keep and not state.keep[i]:
            continue
        r = route_fn(issue["text"], issue.get("category_hint") or issue.get("stage"))
        routed.append(
            {
                **issue,
                "owner": r,
                "cluster": state.labels[i] if state.labels else -1,
            }
        )
    state.routed = routed
    return state


def node_propose_fix(state: TriageState) -> TriageState:
    props = []
    for issue in state.routed:
        stage = issue.get("stage") or issue.get("category_hint", "default")
        props.append(
            {
                "issue_id": issue["issue_id"],
                "failure_class": issue.get("failure_class"),
                "severity": issue.get("severity"),
                "proposed_fix": FIX_TEMPLATES.get(
                    stage,
                    "Gather run telemetry and similar clusters; escalate to Agent Reliability.",
                ),
                "evidence": {
                    "cluster": issue.get("cluster"),
                    "owner": issue.get("owner"),
                    "agent_version": issue.get("agent_version"),
                    "task_id": issue.get("task_id"),
                    "run_id": issue.get("run_id"),
                },
            }
        )
    state.proposals = props
    return state


def run_graph(state: TriageState, steps: list[Callable[[TriageState], TriageState]]) -> TriageState:
    for step in steps:
        state = step(state)

    class_counts = Counter(i.get("failure_class") for i in state.routed)
    severity_counts = Counter(i.get("severity") for i in state.routed)
    stage_counts = Counter(i.get("stage") for i in state.routed)
    state.report = {
        "input_issues": len(state.issues),
        "kept_after_dedupe": sum(state.keep) if state.keep else len(state.issues),
        "routed": len(state.routed),
        "proposals": len(state.proposals),
        "by_failure_class": dict(class_counts),
        "by_severity": dict(severity_counts),
        "by_stage": dict(stage_counts),
    }
    return state
