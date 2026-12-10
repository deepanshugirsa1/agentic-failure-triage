"""Download a bounded sample and load it. Safe to rerun: existing run ids are counted as duplicates."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from src.telemetry.db import Database
from src.telemetry.normalize import normalize_local
from src.telemetry.service import ingest_many
from src.telemetry.sources import (
    NEBIUS_DATASET,
    NEBIUS_REVISION,
    NVIDIA_DATASET,
    NVIDIA_REVISION,
    stream_nebius,
    stream_nvidia,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _revision(dataset: str) -> str:
    pinned = {
        NEBIUS_DATASET: NEBIUS_REVISION,
        NVIDIA_DATASET: NVIDIA_REVISION,
    }
    return pinned[dataset]


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest recorded coding-agent trajectories.")
    parser.add_argument("--database", default="sqlite:///data/warehouse/agent_telemetry.db")
    parser.add_argument("--nebius-limit", type=int, default=150)
    parser.add_argument("--skip-nebius", action="store_true")
    parser.add_argument("--skip-nvidia", action="store_true")
    parser.add_argument(
        "--local",
        action="append",
        default=[],
        help="SWE-agent .traj or OpenHands .json/.jsonl file",
    )
    parser.add_argument("--out", default="results/ingest_batches.json")
    args = parser.parse_args()
    db = Database(args.database)
    db.connect()
    batches = []
    try:
        if not args.skip_nebius and args.nebius_limit > 0:
            revision = _revision(NEBIUS_DATASET)
            rows = stream_nebius(args.nebius_limit, revision, hf_revision=revision)
            batches.append(ingest_many(db, rows, "nebius", revision))
        if not args.skip_nvidia:
            revision = _revision(NVIDIA_DATASET)
            rows = stream_nvidia()
            # dataset_version on each row is the config name (v2.0, v1.0). The batch records the repo sha separately.
            summary = ingest_many(db, rows, "nvidia", revision)
            summary["dataset_sha"] = revision
            batches.append(summary)
        for file_name in args.local:
            record = normalize_local(Path(file_name))
            batches.append(ingest_many(db, [record], "local", "local-file"))
    finally:
        db.close()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(batches, indent=2), encoding="utf-8")
    print(json.dumps(batches, indent=2))


if __name__ == "__main__":
    main()
