"""HTTP contract: validation, idempotency, pagination, and a missing run."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from src.api.app import create_app
from src.telemetry.db import Database


def _client(tmp_path) -> TestClient:
    app = create_app(f"sqlite:///{tmp_path / 'api.db'}")
    return TestClient(app)


def _body(trajectory_id: str = "t-1") -> dict:
    return {
        "source": "local",
        "dataset_version": "fixture",
        "original_trajectory_id": trajectory_id,
        "task_outcome": "unsuccessful",
        "source_outcome_label": "exit_status=submitted",
        "task_id": "task-1",
        "events": [{"event_sequence": 0, "event_type": "action", "observation": "edited a file"}],
    }


def test_health_and_idempotent_post(tmp_path):
    client = _client(tmp_path)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    first = client.post("/v1/runs", json=_body())
    second = client.post("/v1/runs", json=_body())
    assert first.status_code == 200
    assert first.json()["inserted"] == 1
    assert second.json()["duplicates"] == 1
    listed = client.get("/v1/runs", params={"limit": 1, "offset": 0})
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert len(listed.json()["runs"]) == 1


def test_unknown_outcome_is_rejected(tmp_path):
    client = _client(tmp_path)
    body = _body()
    body["task_outcome"] = "maybe"
    response = client.post("/v1/runs", json=body)
    assert response.status_code == 422


def test_missing_run_is_404(tmp_path):
    client = _client(tmp_path)
    response = client.get("/v1/runs/does-not-exist")
    assert response.status_code == 404


def test_concurrent_reads_keep_the_count(tmp_path):
    url = f"sqlite:///{tmp_path / 'api.db'}"
    client = TestClient(create_app(url))
    assert client.post("/v1/runs", json=_body()).status_code == 200
    db = Database(url)
    db.connect()

    def one(_: int) -> None:
        row = db.fetchone("SELECT COUNT(*) AS n FROM agent_runs")
        assert row is not None
        assert int(row["n"]) == 1

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(one, range(40)))
    db.close()


def test_batch_keeps_valid_rows(tmp_path):
    client = _client(tmp_path)
    bad = _body("bad")
    bad["task_outcome"] = "maybe"
    response = client.post("/v1/runs/batch", json=[_body("ok"), bad])
    assert response.status_code == 200
    assert response.json()["inserted"] == 1
    assert response.json()["quarantined"] == 1
