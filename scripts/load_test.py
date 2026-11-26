"""Measure the local API. Writes the numbers it observes. Does not fill in missing ones."""

from __future__ import annotations

import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn
from fastapi.testclient import TestClient

from src.api.app import create_app


def _percentiles(samples: list[float]) -> dict:
    ordered = sorted(samples)

    def at(q: float) -> float:
        index = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
        return ordered[index]

    return {"p50_ms": at(0.50), "p95_ms": at(0.95), "n": len(ordered)}


def run_load(database: str, requests: int = 200, workers: int = 8) -> dict:
    app = create_app(database)
    # TestClient measures application time without socket overhead. A live
    # uvicorn thread is also measured below so the report can show both.
    client = TestClient(app)
    client.get("/health")

    def one_get(i: int) -> float:
        started = time.perf_counter()
        response = client.get("/v1/runs", params={"limit": 20, "offset": i % 5})
        elapsed = (time.perf_counter() - started) * 1000
        if response.status_code != 200:
            raise RuntimeError(response.text)
        return elapsed

    with ThreadPoolExecutor(max_workers=workers) as pool:
        started = time.perf_counter()
        samples = list(pool.map(one_get, range(requests)))
        wall = time.perf_counter() - started
    return {
        "mode": "starlette TestClient, in-process",
        "requests": requests,
        "workers": workers,
        "wall_seconds": wall,
        "throughput_rps": requests / wall,
        **_percentiles(samples),
    }


def run_live(
    database: str, host: str = "127.0.0.1", port: int = 8765, requests: int = 200, workers: int = 8
) -> dict:
    import urllib.request

    app = create_app(database)
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"http://{host}:{port}/health", timeout=1)
            break
        except Exception:
            time.sleep(0.1)
    else:
        raise RuntimeError("uvicorn did not become ready")

    def one(i: int) -> float:
        started = time.perf_counter()
        with urllib.request.urlopen(
            f"http://{host}:{port}/v1/runs?limit=20&offset={i % 5}", timeout=10
        ) as response:
            response.read()
        return (time.perf_counter() - started) * 1000

    with ThreadPoolExecutor(max_workers=workers) as pool:
        started = time.perf_counter()
        samples = list(pool.map(one, range(requests)))
        wall = time.perf_counter() - started
    server.should_exit = True
    thread.join(timeout=5)
    return {
        "mode": "uvicorn HTTP",
        "url": f"http://{host}:{port}/v1/runs",
        "requests": requests,
        "workers": workers,
        "wall_seconds": wall,
        "throughput_rps": requests / wall,
        **_percentiles(samples),
    }


def main() -> None:
    database = "sqlite:///data/warehouse/agent_telemetry.db"
    report = {"in_process": run_load(database), "http": run_live(database)}
    out = Path("results/load_test.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
