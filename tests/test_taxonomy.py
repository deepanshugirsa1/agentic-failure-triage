import yaml
from pathlib import Path

from src.data.sample_failures import generate


def test_taxonomy_classes_cover_generator():
    tax = yaml.safe_load(Path("configs/failure_taxonomy.yaml").read_text(encoding="utf-8"))["classes"]
    rows = generate(100, seed=1)
    for r in rows:
        assert r["failure_class"] in tax
        assert r["stage"] == tax[r["failure_class"]]["stage"]
        assert r["severity"] == tax[r["failure_class"]]["severity"]


def test_eval_schema_required_fields():
    row = generate(1, seed=0)[0]
    for key in (
        "issue_id",
        "run_id",
        "task_id",
        "agent_version",
        "failure_class",
        "stage",
        "severity",
        "text",
    ):
        assert key in row and row[key] is not None
