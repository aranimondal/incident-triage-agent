"""The n8n export is a deliverable, so it is tested like code:

* structural checks on the generated JSON,
* parity checks that run each Code-node body under Node.js with a mocked n8n context and compare
  the result with the Python implementation on identical inputs.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from conftest import DATA_DIR, PAYMENT, good_payment_decision, make_incident

from incident_triage.decision_validator import validate_decision
from incident_triage.formatter import format_result
from incident_triage.guardrails import check_output
from incident_triage.intake import derive_severity, derive_urgency, redact
from incident_triage.models import AgentDecision

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "workflow" / "shopnow-incident-routing.n8n.json"
CODE = ROOT / "workflow" / "code"
RUNNER = ROOT / "tests" / "js" / "run_code_node.js"

_spec = importlib.util.spec_from_file_location(
    "build_workflow", ROOT / "scripts" / "build_workflow.py"
)
build_workflow = importlib.util.module_from_spec(_spec)
sys.modules["build_workflow"] = build_workflow
_spec.loader.exec_module(build_workflow)

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


@pytest.fixture(scope="module")
def export() -> dict:
    return json.loads(EXPORT.read_text(encoding="utf-8"))


# ---- structure ------------------------------------------------------------------------
def test_export_matches_generator(export):
    assert EXPORT.read_text(encoding="utf-8") == build_workflow.render(), (
        "stale export: run `python scripts/build_workflow.py`"
    )


def test_every_connection_points_at_existing_nodes(export):
    names = {n["name"] for n in export["nodes"]}
    for src, outputs in export["connections"].items():
        assert src in names
        for branches in outputs.values():
            for branch in branches:
                for link in branch:
                    assert link["node"] in names, (src, link)


def test_workflow_has_required_building_blocks(export):
    by_type: dict[str, list[str]] = {}
    for n in export["nodes"]:
        by_type.setdefault(n["type"], []).append(n["name"])
    assert by_type["n8n-nodes-base.manualTrigger"] == ["Manual Trigger"]
    assert len(by_type["@n8n/n8n-nodes-langchain.agent"]) == 2
    assert sorted(by_type["n8n-nodes-base.googleSheetsTool"]) == [
        "Incident History Tool",
        "Team Directory Tool",
    ]
    assert "Redact Sensitive Text" in by_type["n8n-nodes-base.code"]
    tools = export["connections"]
    assert [link["node"] for link in tools["Team Directory Tool"]["ai_tool"][0]] == [
        "Incident Routing Agent",
        "Incident Routing Agent (No History)",
    ]
    assert tools["Incident History Tool"]["ai_tool"][0][0]["node"] == "Incident Routing Agent"


def test_retry_loop_has_a_single_back_edge_guarded_by_the_retry_check(export):
    back = [
        src
        for src, out in export["connections"].items()
        for branch in out.get("main", [])
        for link in branch
        if link["node"] == "Build Agent Prompt"
    ]
    assert sorted(back) == ["Read Incident History", "Retry Allowed?"]
    retry_if = export["connections"]["Retry Allowed?"]["main"]
    assert retry_if[0][0]["node"] == "Build Agent Prompt"  # true -> retry
    assert retry_if[1][0]["node"] == "Final Output"  # false -> manual routing message
    assert "MAX_RETRIES = 2" in (CODE / "06_retry_or_manual.js").read_text()


def test_sheet_nodes_run_once_and_no_secrets_are_embedded(export):
    for n in export["nodes"]:
        if n["type"] == "n8n-nodes-base.googleSheets":
            assert n.get("executeOnce") is True
        for cred_type, cred in n.get("credentials", {}).items():
            if cred_type == "googleSheetsOAuth2Api":
                assert cred["id"] == "87HmMIPaouT02xWf"
            elif cred_type == "groqApi":
                assert cred["id"] == "HtMf4xqPUZUnvfKY"
            else:
                raise AssertionError(f"Unexpected credential type: {cred_type}")
    blob = EXPORT.read_text()
    assert "github_pat_" not in blob and "AIza" not in blob and "Bearer " not in blob


# ---- JS <-> Python parity ---------------------------------------------------------------
def run_js(file: str, input_: dict, nodes: dict, run_index: int = 0, tmp: Path | None = None):
    """Execute one Code-node file under Node.js. `tmp` is accepted for call-site symmetry."""
    ctx = {"input": input_, "runIndex": run_index, "nodes": nodes}
    with tempfile.TemporaryDirectory() as d:
        ctx_file = Path(d) / "ctx.json"
        ctx_file.write_text(json.dumps(ctx))
        out = subprocess.run(
            ["node", str(RUNNER), str(CODE / file), str(ctx_file)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    result = json.loads(out)
    if isinstance(result, dict) and "error" in result:
        raise RuntimeError(result["error"])
    return result[0]["json"]


@pytest.fixture
def sheet_nodes(tmp_path):
    teams = json.loads((DATA_DIR / "team_directory.json").read_text())
    for t in teams:
        t["catch_all"] = "TRUE" if t.get("catch_all") else ""
    history = json.loads((DATA_DIR / "incident_history.json").read_text())
    return {"Read Team Directory": teams, "Read Incident History": history}, tmp_path


@needs_node
@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("The coffee machine on the third floor is out of beans.", False),
        ("The office printer is jammed.", False),
        ("Customers cannot complete checkout after deployment.", True),
        ("An unclear internal service issue is being reported.", True),
    ],
)
def test_js_history_gate_disables_only_clearly_unrelated_reports(description, expected, tmp_path):
    nodes = {"Derive Severity and Urgency": [{"error_summary": description, "specific_error": ""}]}
    out = run_js("03a_history_gate.js", {"prompt": "route it"}, nodes, tmp=tmp_path)
    assert out["history_lookup_required"] is expected


@needs_node
@pytest.mark.parametrize(
    "text",
    [
        "Mail jane.doe@example.com or call +44 20 7946 0958 / (555) 123-4567",
        "card 4111 1111 1111 1111 and key AKIAIOSFODNN7EXAMPLE and sk-abcdef1234567890",
        "150 customers since 2026-11-28 10:15 saw error 502 on order 12345",
        "Token 550e8400-e29b-41d4-a716-446655440000 leaked, account 123456789012",
    ],
)
def test_js_redaction_matches_python(text, tmp_path):
    js = run_js("01_redact.js", {"error_summary": text, "specific_error": ""}, {}, tmp=tmp_path)
    expected, count = redact(text)
    assert js["error_summary"] == expected and js["redactions"] == count


@needs_node
def test_js_intake_rejects_bad_input(tmp_path):
    with pytest.raises(RuntimeError, match="Invalid incident input"):
        run_js("01_redact.js", {"error_summary": "short", "users_affected": -1}, {}, tmp=tmp_path)


@needs_node
@pytest.mark.parametrize("users", [0, 9, 10, 99, 100, 5000])
@pytest.mark.parametrize("minutes", [0, 14, 15, 59, 60, 119, 120])
@pytest.mark.parametrize("desc", ["Gift card images look wrong", "Customers charged twice"])
def test_js_enrichment_matches_python(users, minutes, desc, tmp_path):
    js = run_js(
        "02_enrich.js",
        {
            "error_summary": desc,
            "specific_error": "",
            "users_affected": users,
            "minutes_since_start": minutes,
        },
        {},
        tmp=tmp_path,
    )
    sev, _ = derive_severity(desc, users, minutes)
    assert (js["severity_hint"], js["urgency"]) == (sev, derive_urgency(minutes))


CASES = [
    ({}, "high"),
    ({"primary_team": "Billing Wizards"}, "high"),
    ({"primary_team": "payments backend"}, "high"),
    ({"matched_incident_id": "INC-999"}, "high"),
    ({"severity": "low"}, "high"),
    ({"first_action": "Just monitor the situation for now."}, "high"),
    ({"first_action": "Tell somebody about this problem soon."}, "high"),
    ({"first_action": "Open a ticket for Payments backend and mention it next week."}, "high"),
    ({"customer_message": "No worries, it is a minor thing."}, "high"),
    ({"customer_message": "We are sorry; ref INC-087."}, "high"),
    ({"historical_learning": ""}, "high"),
    ({"severity": "medium", "customer_message": "This is a critical emergency, sorry."}, "medium"),
    (
        {"severity": "medium", "first_action": "Keep an eye on Payments backend dashboards."},
        "medium",
    ),
    (
        {"severity": "low", "first_action": "Escalate immediately and page Payments backend now."},
        "low",
    ),
    ({"severity": "low", "first_action": "Monitor it."}, "low"),
]


@needs_node
@pytest.mark.parametrize(("overrides", "hint"), CASES)
def test_js_validation_stages_match_python(overrides, hint, sheet_nodes, tools):
    nodes, tmp = sheet_nodes
    nodes = {**nodes, "Derive Severity and Urgency": [{"severity_hint": hint}]}
    decision = good_payment_decision(**overrides)

    py = {
        v.code
        for v in check_output(AgentDecision(**decision), hint, tools.directory, tools.history)
    }
    stage = "output"
    if not py:
        stage = "decision"
        py = {
            v.code
            for v in validate_decision(
                AgentDecision(**decision),
                max(decision["severity"], hint, key={"low": 0, "medium": 1, "high": 2}.get),
                tools.directory,
                tools.history,
            )
        }

    out = run_js("04_output_checks.js", {"output": json.dumps(decision)}, nodes, tmp=tmp)
    js = {v["code"] for v in out["violations"]}
    if stage == "decision":
        assert js == set()
        out = run_js("05_decision_validation.js", out, nodes, tmp=tmp)
        js = {v["code"] for v in out["violations"]}
    assert js == py


@needs_node
def test_js_output_checks_flag_unparseable_reply(sheet_nodes):
    nodes, tmp = sheet_nodes
    nodes["Derive Severity and Urgency"] = [{"severity_hint": "high"}]
    out = run_js("04_output_checks.js", {"output": "Sure, payments I think."}, nodes, tmp=tmp)
    assert [v["code"] for v in out["violations"]] == ["MALFORMED_OUTPUT"] and not out["passed"]
    out = run_js("04_output_checks.js", {}, nodes, tmp=tmp)  # agent errored: no output at all
    assert [v["code"] for v in out["violations"]] == ["MALFORMED_OUTPUT"]


@needs_node
@pytest.mark.parametrize(("attempt", "retry"), [(0, True), (1, True), (2, False)])
def test_js_retry_is_bounded_at_two(attempt, retry, tmp_path):
    out = run_js(
        "06_retry_or_manual.js",
        {"violations": [{"code": "UNKNOWN_TEAM", "message": "bad team"}], "attempt": attempt},
        {"Build Agent Prompt": [{"rejection_log": ["earlier"]}]},
        tmp=tmp_path,
    )
    assert out["rejection_log"][0] == "earlier" and "UNKNOWN_TEAM" in out["rejection_log"][-1]
    assert out["retry"] is retry
    assert ("feedback" in out) is retry and out.get("manual", False) is (not retry)


@needs_node
def test_js_build_prompt_carries_feedback_only_on_retries(sheet_nodes):
    nodes, tmp = sheet_nodes
    nodes["Derive Severity and Urgency"] = [
        {
            "error_summary": PAYMENT,
            "specific_error": "",
            "users_affected": 150,
            "minutes_since_start": 20,
            "severity_hint": "high",
            "severity_reason": "r",
            "urgency": "ongoing",
        }
    ]
    first = run_js("03_build_prompt.js", {}, nodes, run_index=0, tmp=tmp)
    assert first["attempt"] == 0 and "rejected" not in first["prompt"]
    nodes["Retry or Manual Routing"] = [
        {"feedback": "Your previous answer was rejected. - UNKNOWN_TEAM"}
    ]
    second = run_js("03_build_prompt.js", {}, nodes, run_index=1, tmp=tmp)
    assert second["attempt"] == 1 and "UNKNOWN_TEAM" in second["prompt"]


@needs_node
def test_js_final_output_matches_python_formatter(sheet_nodes, scripted_pipeline, tools):
    nodes, tmp = sheet_nodes
    nodes["Derive Severity and Urgency"] = [{"severity_hint": "high"}]
    decision = good_payment_decision()
    pipeline, _ = scripted_pipeline([decision])
    py_result = pipeline.run(make_incident(PAYMENT, "high"))
    js = run_js("07_final_output.js", {"decision": decision, "attempt": 0}, nodes, tmp=tmp)
    assert js["status"] == "routed" and js["summary"] == format_result(py_result)


@needs_node
def test_js_manual_routing_message_matches_python_formatter(sheet_nodes, scripted_pipeline, tools):
    nodes, tmp = sheet_nodes
    nodes["Derive Severity and Urgency"] = [{"severity_hint": "high"}]
    pipeline, _ = scripted_pipeline([good_payment_decision(primary_team="Nope")])
    py_result = pipeline.run(make_incident(PAYMENT, "high"))
    js = run_js(
        "07_final_output.js",
        {"manual": True, "attempt": 2, "reasons": py_result.failure_reasons},
        nodes,
        tmp=tmp,
    )
    assert js["status"] == "manual_routing"
    assert js["summary"] == format_result(py_result, tools.directory.catch_all())
