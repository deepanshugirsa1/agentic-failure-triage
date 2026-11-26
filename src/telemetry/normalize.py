"""Map Nebius, NVIDIA, SWE-agent, and OpenHands records onto one run shape.

Downloaded commands and patches are parsed as text. They are not executed.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from src.telemetry.classify import apply_classification
from src.telemetry.records import NormalizedEvent, NormalizedRun, QuarantineItem
from src.telemetry.redact import sanitize

_FENCE = re.compile(r"```(?:bash|sh)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_ERROR_OBS = ("traceback (most recent call last)", "command failed", "non-zero", "error:")


def _loads(value: Any) -> Any:
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "[{":
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return value
    return value


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def repo_from_swebench_instance(instance_id: str | None) -> str | None:
    """``AnalogJ__lexicon-336`` -> ``AnalogJ/lexicon``."""
    if not instance_id or "__" not in instance_id:
        return None
    owner, rest = instance_id.split("__", 1)
    repo = rest.rsplit("-", 1)[0]
    if not owner or not repo:
        return None
    return f"{owner}/{repo}"


def _tool_status(text: str | None) -> str | None:
    if not text:
        return None
    lowered = text.lower()
    if any(needle in lowered for needle in _ERROR_OBS):
        return "error"
    return "ok"


def _command_name(text: str | None) -> str | None:
    if not text:
        return None
    match = _FENCE.search(text)
    body = match.group(1).strip() if match else ""
    if not body:
        return None
    first = body.splitlines()[0].strip()
    token = first.split()[0] if first else ""
    if token and re.fullmatch(r"[A-Za-z0-9_./+-]+", token):
        return token
    return None


def _nebius_id(row: dict) -> str:
    digest = hashlib.sha256()
    for key in ("instance_id", "model_name", "exit_status", "target"):
        digest.update(str(row.get(key)).encode())
        digest.update(b"\0")
    steps = _loads(row.get("trajectory")) or []
    if isinstance(steps, list):
        for step in steps:
            if isinstance(step, dict):
                digest.update((step.get("text") or "").encode())
                digest.update(b"\0")
    return digest.hexdigest()[:32]


def normalize_nebius(row: dict, dataset_version: str) -> NormalizedRun | QuarantineItem:
    if not row.get("instance_id"):
        return QuarantineItem("nebius", "missing instance_id", str(row.keys()), dataset_version)
    steps = _loads(row.get("trajectory"))
    if not isinstance(steps, list) or not steps:
        return QuarantineItem(
            "nebius",
            "trajectory is missing or not a list",
            str(row.get("instance_id")),
            dataset_version,
        )
    target = row.get("target")
    if target is True:
        outcome = "success"
    elif target is False:
        outcome = "unsuccessful"
    else:
        outcome = "unknown"
    exit_status = row.get("exit_status")
    events: list[NormalizedEvent] = []
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        role = str(step.get("role") or "unknown")
        text = sanitize(step.get("text"))
        if role == "ai":
            events.append(
                NormalizedEvent(
                    event_sequence=len(events),
                    event_type="action",
                    tool_name=_command_name(step.get("text")),
                    tool_status=None,
                    observation=text,
                )
            )
        elif role == "user":
            events.append(
                NormalizedEvent(
                    event_sequence=len(events),
                    event_type="observation",
                    tool_name=None,
                    tool_status=_tool_status(text),
                    observation=text,
                )
            )
        else:
            events.append(
                NormalizedEvent(
                    event_sequence=len(events),
                    event_type=role,
                    observation=text,
                )
            )
    eval_logs = sanitize(row.get("eval_logs"), limit=2000)
    if eval_logs:
        events.append(
            NormalizedEvent(
                event_sequence=len(events),
                event_type="evaluation",
                tool_status=_tool_status(eval_logs),
                observation=eval_logs,
            )
        )
    label = f"target={target}; exit_status={exit_status}"
    run = NormalizedRun(
        source="nebius",
        dataset_version=dataset_version,
        original_trajectory_id=_nebius_id(row),
        task_id=str(row.get("instance_id")),
        repository=repo_from_swebench_instance(str(row.get("instance_id"))),
        agent_framework="swe-agent",
        model_name=row.get("model_name"),
        task_outcome=outcome,
        source_outcome_label=label,
        task_source="nebius/SWE-agent-trajectories",
        events=events,
    )
    return apply_classification(run)


def _teacher_name(metadata: Any) -> str | None:
    metadata = _loads(metadata)
    if not isinstance(metadata, dict):
        return None
    teacher = metadata.get("teacher_model") or {}
    if isinstance(teacher, dict):
        name = teacher.get("name")
        return str(name) if name else None
    return None


def normalize_nvidia(
    row: dict,
    dataset_version: str,
    agent_framework: str,
) -> NormalizedRun | QuarantineItem:
    trajectory_id = row.get("trajectory_id")
    if not trajectory_id:
        return QuarantineItem("nvidia", "missing trajectory_id", str(row.keys()), dataset_version)
    messages = _loads(row.get("messages"))
    if not isinstance(messages, list):
        return QuarantineItem(
            "nvidia", "messages is not a list", str(trajectory_id), dataset_version
        )
    resolved = row.get("resolved")
    if resolved == 1:
        outcome = "success"
    elif resolved == 0:
        outcome = "unsuccessful"
    else:
        outcome = "unknown"
    events: list[NormalizedEvent] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "unknown")
        content = sanitize(message.get("content"))
        tool_calls = message.get("tool_calls") or []
        if role == "assistant" and tool_calls:
            for call in tool_calls:
                function = call.get("function") if isinstance(call, dict) else None
                name = function.get("name") if isinstance(function, dict) else None
                events.append(
                    NormalizedEvent(
                        event_sequence=len(events),
                        event_type="tool_call",
                        tool_name=str(name) if name else None,
                        tool_status=None,
                        observation=sanitize(
                            function.get("arguments") if isinstance(function, dict) else None,
                            limit=500,
                        ),
                    )
                )
            if content:
                events.append(
                    NormalizedEvent(
                        event_sequence=len(events),
                        event_type="action",
                        observation=content,
                    )
                )
        elif role == "tool":
            events.append(
                NormalizedEvent(
                    event_sequence=len(events),
                    event_type="observation",
                    tool_status=_tool_status(content),
                    observation=content,
                )
            )
        else:
            events.append(
                NormalizedEvent(
                    event_sequence=len(events),
                    event_type=role,
                    observation=content,
                )
            )
    run = NormalizedRun(
        source="nvidia",
        dataset_version=dataset_version,
        original_trajectory_id=str(trajectory_id),
        task_id=str(row["instance_id"]) if row.get("instance_id") else None,
        repository=row.get("repo"),
        repo_license=row.get("license"),
        agent_framework=agent_framework,
        model_name=_teacher_name(row.get("metadata")),
        task_outcome=outcome,
        source_outcome_label=f"resolved={resolved}",
        task_source=row.get("hf_dataset_name"),
        events=events,
    )
    return apply_classification(run)


def _parse_time(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    text = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def normalize_local(path: Path) -> NormalizedRun | QuarantineItem:
    """Read a SWE-agent ``.traj`` JSON file or an OpenHands event JSON/JSONL file."""
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        return QuarantineItem("local", f"unreadable file: {exc}", str(path))
    payload: Any
    if path.suffix == ".jsonl":
        payload = []
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                payload.append(json.loads(line))
            except json.JSONDecodeError as exc:
                return QuarantineItem("local", f"invalid jsonl: {exc}", path.name)
    else:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            return QuarantineItem("local", f"invalid json: {exc}", path.name)

    file_id = hashlib.sha256(raw.encode()).hexdigest()[:32]
    info = payload.get("info") if isinstance(payload, dict) else {}
    info = info if isinstance(info, dict) else {}
    stats = info.get("model_stats") if isinstance(info.get("model_stats"), dict) else {}
    trajectory = payload.get("trajectory") if isinstance(payload, dict) else payload
    if isinstance(payload, dict) and isinstance(payload.get("history"), list) and not trajectory:
        trajectory = payload["history"]
    if not isinstance(trajectory, list) or not trajectory:
        return QuarantineItem("local", "no trajectory or event list", path.name)

    events: list[NormalizedEvent] = []
    times: list[datetime] = []
    for step in trajectory:
        if not isinstance(step, dict):
            continue
        stamp = step.get("timestamp")
        parsed = _parse_time(stamp)
        if parsed:
            times.append(parsed)
        if "action" in step or "observation" in step:
            action = step.get("action")
            action_text = (
                action if isinstance(action, str) else json.dumps(action) if action else None
            )
            observation = step.get("observation")
            if isinstance(observation, dict):
                observation = observation.get("content") or json.dumps(observation)
            events.append(
                NormalizedEvent(
                    event_sequence=len(events),
                    event_type="tool_call" if action_text else "observation",
                    tool_name=_command_name(action_text)
                    or (
                        action_text.split()[0]
                        if isinstance(action_text, str) and action_text.split()
                        else None
                    ),
                    tool_status=_tool_status(str(observation) if observation else None),
                    timestamp=stamp if isinstance(stamp, str) else None,
                    observation=sanitize(str(observation) if observation else action_text),
                )
            )
        elif "role" in step:
            events.append(
                NormalizedEvent(
                    event_sequence=len(events),
                    event_type=str(step.get("role")),
                    timestamp=stamp if isinstance(stamp, str) else None,
                    observation=sanitize(step.get("text") or step.get("content")),
                )
            )
    if not events:
        return QuarantineItem("local", "trajectory contained no usable steps", path.name)

    exit_status = info.get("exit_status")
    if exit_status is None and isinstance(payload, dict):
        exit_status = payload.get("exit_status")
    # A local file with no outcome label stays unknown. Absence is not success.
    if exit_status is None:
        outcome = "unknown"
        label = "exit_status=missing"
    else:
        lowered = str(exit_status).lower()
        if lowered in {"submitted", "success", "resolved"}:
            outcome = "unknown"
            label = f"exit_status={exit_status}; submission is not an evaluation result"
        else:
            outcome = "unsuccessful"
            label = f"exit_status={exit_status}"
    duration = None
    started = completed = None
    if len(times) >= 2:
        started = min(times).isoformat()
        completed = max(times).isoformat()
        duration = int((max(times) - min(times)).total_seconds() * 1000)
    framework = (
        "openhands"
        if path.suffix == ".jsonl" or (isinstance(payload, dict) and payload.get("agent_class"))
        else "swe-agent"
    )
    run = NormalizedRun(
        source="local",
        dataset_version="local-file",
        original_trajectory_id=file_id,
        task_id=path.stem,
        agent_framework=framework,
        model_name=(stats.get("model") if isinstance(stats, dict) else None)
        or (payload.get("model") if isinstance(payload, dict) else None),
        task_outcome=outcome,
        source_outcome_label=label,
        events=events,
        started_at=started,
        completed_at=completed,
        duration_ms=duration,
        input_tokens=_optional_int(stats.get("tokens_sent") if isinstance(stats, dict) else None),
        output_tokens=_optional_int(
            stats.get("tokens_received") if isinstance(stats, dict) else None
        ),
        estimated_cost=_optional_float(
            stats.get("instance_cost") if isinstance(stats, dict) else None
        ),
    )
    return apply_classification(run)
