"""Normalized records. Missing telemetry stays None. It is never stored as zero."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class NormalizedEvent:
    event_sequence: int
    event_type: str
    tool_name: str | None = None
    tool_status: str | None = None
    error_category: str | None = None
    timestamp: str | None = None
    observation: str | None = None


@dataclass
class NormalizedRun:
    source: str
    dataset_version: str
    original_trajectory_id: str
    task_outcome: str
    source_outcome_label: str
    events: list[NormalizedEvent] = field(default_factory=list)
    task_id: str | None = None
    repository: str | None = None
    repo_license: str | None = None
    agent_framework: str | None = None
    model_name: str | None = None
    task_source: str | None = None
    failure_category: str | None = None
    failure_evidence: str | None = None
    failure_evidence_note: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost: float | None = None

    @property
    def run_id(self) -> str:
        return f"{self.source}:{self.dataset_version}:{self.original_trajectory_id}"


@dataclass
class QuarantineItem:
    source: str
    error: str
    excerpt: str
    dataset_version: str | None = None
