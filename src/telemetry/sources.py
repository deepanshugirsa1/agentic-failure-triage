"""Bounded, streaming reads of the public trajectory datasets.

The first parquet shard of a split is downloaded by the datasets library.
Iteration stops at the configured limit. Raw trajectories are not written to disk.
Commands inside those trajectories are not executed.
"""

from __future__ import annotations

import logging
import time

from src.telemetry.normalize import normalize_nebius, normalize_nvidia
from src.telemetry.records import NormalizedRun, QuarantineItem

logger = logging.getLogger("telemetry.sources")

NVIDIA_DATASET = "nvidia/Open-SWE-Traces"
NEBIUS_DATASET = "nebius/SWE-agent-trajectories"
NVIDIA_REVISION = "4fa4c2ae9afc6b397bc50391d43450c79993c138"
NEBIUS_REVISION = "68195a1450865274106246d0d0296a1d6807b88e"

FRAMEWORK_BY_SPLIT = {
    "sweagent": "swe-agent",
    "openhands": "openhands",
    "minisweagent": "mini-swe-agent",
    "claudecode": "claude-code",
    "opencode": "opencode",
}

# Default mix stays inside 200–500 runs and touches more than one framework.
DEFAULT_NVIDIA_SLICES = (
    ("v2.0", "sweagent", 40),
    ("v2.0", "openhands", 40),
    ("v2.0", "minisweagent", 30),
    ("v2.0", "claudecode", 20),
    ("v1.0", "sweagent", 20),
)


def _transient(exc: Exception) -> bool:
    name = type(exc).__name__
    text = str(exc).lower()
    return name in {"ConnectionError", "TimeoutError", "ReadTimeout"} or any(
        token in text for token in ("timeout", "temporarily", "429", "503", "connection reset")
    )


def _retry(fn, attempts: int = 3):
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:
            last = exc
            if attempt == attempts - 1 or not _transient(exc):
                raise
            logger.warning("retrying after %s", exc)
            time.sleep(1.5**attempt)
    raise last  # pragma: no cover


def stream_nebius(
    limit: int, dataset_version: str, hf_revision: str | None = None
) -> list[NormalizedRun | QuarantineItem]:
    from datasets import load_dataset

    def _open():
        return load_dataset(
            NEBIUS_DATASET,
            split="train",
            streaming=True,
            revision=hf_revision or NEBIUS_REVISION,
        )

    dataset = _retry(_open)
    rows: list[NormalizedRun | QuarantineItem] = []
    for row in dataset:
        rows.append(normalize_nebius(dict(row), dataset_version or "unspecified"))
        if len(rows) >= limit:
            break
    logger.info("nebius streamed %s rows (limit %s)", len(rows), limit)
    return rows


def stream_nvidia(
    limit_per_slice: dict[tuple[str, str], int] | None = None,
) -> list[NormalizedRun | QuarantineItem]:
    from datasets import load_dataset

    slices = DEFAULT_NVIDIA_SLICES
    if limit_per_slice is not None:
        slices = tuple(
            (config, split, limit_per_slice.get((config, split), 0))
            for config, split, _ in DEFAULT_NVIDIA_SLICES
        )
    rows: list[NormalizedRun | QuarantineItem] = []
    for config, split, limit in slices:
        if limit <= 0:
            continue
        framework = FRAMEWORK_BY_SPLIT[split]

        def _open(config=config, split=split):
            return load_dataset(
                NVIDIA_DATASET,
                config,
                split=split,
                streaming=True,
                revision=NVIDIA_REVISION,
            )

        dataset = _retry(_open)
        taken = 0
        for row in dataset:
            rows.append(normalize_nvidia(dict(row), config, framework))
            taken += 1
            if taken >= limit:
                break
        logger.info("nvidia %s/%s streamed %s rows", config, split, taken)
    return rows
