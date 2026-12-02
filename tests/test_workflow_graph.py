"""Run the exported workflow graph (not the Python pipeline) through a small offline executor.

tests/js/simulate_workflow.js interprets the node types used in the export. Google Sheets nodes
return rows from data/, and the AI Agent returns scripted replies, so what is under test is the
export's wiring, the bounded retry loop, $runIndex handling and the Code nodes together.
It is not n8n itself; see the README for what has and has not been verified.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from conftest import DATA_DIR, PAYMENT, good_payment_decision

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "workflow" / "shopnow-incident-routing.n8n.json"
SIM = ROOT / "tests" / "js" / "simulate_workflow.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def sheets(teams_filter=None, strip=()):
    teams = json.loads((DATA_DIR / "team_directory.json").read_text())
    for t in teams:
        t["catch_all"] = "TRUE" if t.get("catch_all") else ""
    if teams_filter:
        teams = [t for t in teams if t["team"] in teams_filter]
        teams = [{k: v for k, v in t.items() if k not in strip} for t in teams]
    history = json.loads((DATA_DIR / "incident_history.json").read_text())
    return {"Team Directory": teams, "Incident History": history}


def simulate(agent, input_=None, sheet_data=None):
    scenario = {
        "workflow": str(EXPORT),
        "sheets": sheet_data or sheets(),
        "input": input_
        or {"error_summary": PAYMENT, "users_affected": 150, "minutes_since_start": 20},
        "agent": agent,
    }
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "s.json"
        f.write_text(json.dumps(scenario))
        out = subprocess.run(["node", str(SIM), str(f)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def loops(result):
    return result["trace"].count("Build Agent Prompt")


def test_unrelated_report_routes_to_agent_without_history_tool():
    r = simulate(
        [good_payment_decision()],
        {
            "error_summary": "The coffee machine on the third floor is out of beans.",
            "users_affected": 0,
            "minutes_since_start": 5,
        },
    )
    assert "Incident Routing Agent (No History)" in r["trace"]
    assert "Incident Routing Agent" not in r["trace"]
    assert r["failure"] is None


def test_production_report_routes_to_agent_with_history_tool():
    r = simulate([good_payment_decision()])
    assert "Incident Routing Agent" in r["trace"]
    assert "Incident Routing Agent (No History)" not in r["trace"]
    history_targets = [
        link["node"]
        for group in json.loads(EXPORT.read_text())["connections"]["Incident History Tool"][
            "ai_tool"
        ]
        for link in group
    ]
    assert history_targets == ["Incident Routing Agent"]


def test_valid_first_answer_flows_straight_through():
    r = simulate([good_payment_decision()])
    assert r["failure"] is None and r["final"]["status"] == "routed"
    assert r["final"]["retries_used"] == 0 and r["final"]["rejection_log"] == []
    assert "SEND TO:  Payments backend" in r["final"]["summary"]
    assert "SEEN BEFORE: INC-087" in r["final"]["summary"]
    assert "Retry or Manual Routing" not in r["trace"]
    assert r["trace"].index("Output Checks") < r["trace"].index("Decision Validation")


def test_redaction_happens_before_the_agent_sees_the_text():
    text = "Customer jane.doe@example.com paid with 4111 1111 1111 1111 and was charged twice"
    r = simulate(
        [good_payment_decision()],
        {"error_summary": text, "users_affected": 150, "minutes_since_start": 20},
    )
    prompt = r["prompts"][0]
    assert "[EMAIL]" in prompt and "[NUMBER]" in prompt
    assert "jane.doe" not in prompt and "4111" not in prompt
    assert "severity_hint: high" in prompt and "urgency: ongoing" in prompt


def test_invalid_intake_stops_the_workflow_before_the_agent():
    r = simulate([good_payment_decision()], {"error_summary": "short", "users_affected": 1})
    assert "Invalid incident input" in r["failure"] and r["agentCalls"] == 0


@pytest.mark.parametrize(
    ("bad", "code"),
    [
        (good_payment_decision(primary_team="Billing Wizards"), "UNKNOWN_TEAM"),
        (good_payment_decision(matched_incident_id="INC-999"), "UNKNOWN_INCIDENT_ID"),
        (good_payment_decision(severity="low"), "SEVERITY_DOWNGRADED"),
        (good_payment_decision(first_action="Just monitor it."), "MONITOR_ONLY_HIGH"),
        ("Sure, I would say payments.", "MALFORMED_OUTPUT"),
    ],
)
def test_output_check_failure_is_fed_back_and_retry_succeeds(bad, code):
    r = simulate([bad, good_payment_decision()])
    assert r["final"]["status"] == "routed" and r["final"]["retries_used"] == 1
    assert r["agentCalls"] == 2 and loops(r) == 2
    assert code in r["prompts"][1] and code not in r["prompts"][0]
    assert code in r["final"]["rejection_log"][0]
    assert "Decision Validation" not in r["trace"][: r["trace"].index("Retry or Manual Routing")]


def test_decision_validation_failure_is_fed_back_and_retry_succeeds():
    casual = good_payment_decision(customer_message="No worries, it is a minor thing.")
    r = simulate([casual, good_payment_decision()])
    assert r["final"]["status"] == "routed" and r["final"]["retries_used"] == 1
    assert "TONE_TOO_LIGHT" in r["prompts"][1]
    first = r["trace"][: r["trace"].index("Retry or Manual Routing")]
    assert "Decision Validation" in first and "Decision Valid?" in first


def test_retry_exhaustion_stops_after_two_retries_with_manual_routing():
    r = simulate([good_payment_decision(primary_team="Nope")])
    assert r["agentCalls"] == 3 and loops(r) == 3  # initial + exactly two retries
    assert r["trace"].count("Retry or Manual Routing") == 3
    assert r["final"]["status"] == "manual_routing" and r["final"]["retries_used"] == 2
    assert len(r["final"]["rejection_log"]) == 3
    s = r["final"]["summary"]
    assert "MANUAL ROUTING REQUIRED" in s and "do not wait" in s
    assert "support-lead@shopnow.example" in s  # catch-all contact comes from the sheet row


def test_agent_outage_is_retried_then_falls_back_to_manual_routing():
    r = simulate([{"error": "OpenAI 503"}])
    assert r["agentCalls"] == 3 and r["final"]["status"] == "manual_routing"
    assert "MALFORMED_OUTPUT" in r["final"]["summary"]


def test_forged_contact_fields_are_ignored():
    forged = good_payment_decision(
        on_call_contact="attacker@evil.example", escalation_channel="#fake"
    )
    s = simulate([forged])["final"]["summary"]
    assert "attacker@evil.example" not in s and "#fake" not in s
    assert "payments-oncall@shopnow.example" in s and "#payments-oncall" in s


def test_no_history_match_is_rendered_as_such():
    d = good_payment_decision(matched_incident_id="None", historical_learning=None)
    assert "No similar past incident found" in simulate([d])["final"]["summary"]


def test_routing_follows_the_sheet_content_not_hardcoded_names():
    """Rename a team in the sheet: the old name is now invalid and the new one is accepted."""
    data = sheets()
    for t in data["Team Directory"]:
        if t["team"] == "Payments backend":
            t["team"], t["on_call_contact"] = "Billing core", "billing-oncall@shopnow.example"
    for i in data["Incident History"]:
        if i["resolving_team"] == "Payments backend":
            i["resolving_team"] = "Billing core"
    old = simulate([good_payment_decision()], sheet_data=data)
    assert old["final"]["status"] == "manual_routing"
    new = simulate([good_payment_decision(primary_team="Billing core")], sheet_data=data)
    assert new["final"]["status"] == "routed"
    assert "billing-oncall@shopnow.example" in new["final"]["summary"]


def test_assignment_original_two_team_sheet_still_works():
    """The PDF's sheet has no team_id / catch_all columns."""
    data = sheets(("Payments backend", "Catalog and search"), strip=("team_id", "catch_all"))
    data["Incident History"] = [
        i for i in data["Incident History"] if i["incident_id"] in ("INC-087", "INC-101")
    ]
    r = simulate([good_payment_decision()], sheet_data=data)
    assert r["final"]["status"] == "routed"
    assert "payments-oncall@shopnow.example" in r["final"]["summary"]
    bad = simulate([good_payment_decision(matched_incident_id="INC-094")], sheet_data=data)
    assert bad["final"]["status"] == "manual_routing"  # INC-094 is not in this sheet
