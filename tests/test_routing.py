from src.routing.owners import load_owners, route_issue


def test_route_codegen_category():
    owners = load_owners("configs/owners.yaml")
    r = route_issue("Wrong edit on src/app.py", "codegen", owners)
    assert r["team"] == "Codegen Quality"


def test_route_tool_keyword():
    owners = load_owners("configs/owners.yaml")
    r = route_issue("shell tool_error with exit_code=1", None, owners)
    assert r["team"] == "Agent Tools"


def test_route_default():
    owners = load_owners("configs/owners.yaml")
    r = route_issue("mysterious unrelated failure", None, owners)
    assert r["team"] == "Agent Reliability"
