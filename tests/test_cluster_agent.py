"""The original TF-IDF clusterer still runs, and it can group stored run text."""

from src.clustering.embed_cluster import cluster_issues, dedupe_within_clusters
from src.pipelines.run_agent_triage import cluster_failures
from src.telemetry.db import Database
from src.telemetry.records import NormalizedEvent, NormalizedRun
from src.telemetry.service import ingest_many


def test_tfidf_cluster_and_dedupe_still_run():
    texts = [
        "pytest FAILED test_widget AssertionError",
        "pytest FAILED test_widget AssertionError",
        "ModuleNotFoundError no module named requests",
    ]
    labels, (_vectorizer, matrix, _model) = cluster_issues(texts, n_clusters=2, seed=0)
    keep = dedupe_within_clusters(texts, labels, matrix, threshold=0.92)
    assert len(labels) == 3
    assert sum(keep) < 3


def test_agent_cluster_links_back_to_run_ids(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'c.db'}")
    db.connect()
    runs = []
    for index, text in enumerate(
        [
            "pytest FAILED test_one AssertionError",
            "pytest FAILED test_two AssertionError",
            "ModuleNotFoundError no module named foo",
            "ModuleNotFoundError no module named bar",
        ]
    ):
        runs.append(
            NormalizedRun(
                source="nebius",
                dataset_version="fixture",
                original_trajectory_id=f"id-{index}",
                task_outcome="unsuccessful",
                source_outcome_label="target=False",
                failure_category="test_failure"
                if "pytest" in text
                else "environment_or_dependency",
                repository="acme/widgets",
                model_name="demo",
                events=[NormalizedEvent(0, "observation", observation=text)],
            )
        )
    ingest_many(db, runs, "nebius", "fixture")
    report = cluster_failures(db)
    assert report["input_unsuccessful"] == 4
    assert report["clusters"]
    linked = db.fetchone("SELECT COUNT(*) AS n FROM agent_runs WHERE cluster_id IS NOT NULL")
    assert linked["n"] == 4
    assert "root cause" in report["note"]
