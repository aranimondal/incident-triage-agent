"""Unit tests for the two deterministic validation stages."""

from __future__ import annotations

import pytest
from conftest import good_payment_decision

from incident_triage.decision_validator import validate_decision
from incident_triage.guardrails import check_output, is_monitor_only
from incident_triage.models import AgentDecision


def decision(**kw) -> AgentDecision:
    return AgentDecision.model_validate(good_payment_decision(**kw))


def codes(violations) -> set[str]:
    return {v.code for v in violations}


@pytest.mark.parametrize(
    "action",
    [
        "Just monitor the situation.",
        "Keep an eye on it and wait and see.",
        "No action needed at this time.",
        "Monitoring only for now",
    ],
)
def test_monitor_only_variants_are_detected(action):
    assert is_monitor_only(action)


@pytest.mark.parametrize(
    "action",
    [
        "Escalate now: page the on-call and monitor the dashboard afterwards.",
        "Call the Payments backend on-call and keep monitoring after they respond.",
    ],
)
def test_monitoring_alongside_escalation_is_allowed(action):
    assert not is_monitor_only(action)


def test_output_guardrails_pass_a_good_decision(tools):
    assert check_output(decision(), "high", tools.directory, tools.history) == []


def test_team_lookup_is_exact_not_fuzzy(tools):
    for name in ("payments backend", "Payments Backend", "Payments", ""):
        assert "UNKNOWN_TEAM" in codes(
            check_output(decision(primary_team=name), "high", tools.directory, tools.history)
        )


def test_incident_id_must_exist_or_be_none(tools):
    assert (
        check_output(decision(matched_incident_id="None"), "high", tools.directory, tools.history)
        == []
    )
    for bad in ("INC-999", "inc-087", "none", ""):
        assert "UNKNOWN_INCIDENT_ID" in codes(
            check_output(decision(matched_incident_id=bad), "high", tools.directory, tools.history)
        )


def test_downgrade_below_hint_is_rejected_but_upgrade_is_allowed(tools):
    assert "SEVERITY_DOWNGRADED" in codes(
        check_output(decision(severity="medium"), "high", tools.directory, tools.history)
    )
    assert check_output(decision(severity="high"), "medium", tools.directory, tools.history) == []


def test_monitor_only_is_fine_for_low_hint(tools):
    d = decision(severity="low", first_action="Just monitor the situation for now.")
    assert "MONITOR_ONLY_HIGH" not in codes(check_output(d, "low", tools.directory, tools.history))


# ---- decision validation --------------------------------------------------------------
def test_decision_validator_accepts_a_good_high_severity_decision(tools):
    assert validate_decision(decision(), "high", tools.directory, tools.history) == []


@pytest.mark.parametrize(
    ("overrides", "severity", "expected"),
    [
        ({"first_action": "Look into it."}, "medium", "ACTION_VAGUE"),
        ({"first_action": "Tell somebody about this problem soon."}, "high", "ACTION_NOT_ROUTED"),
        (
            {"first_action": "Open a ticket for Payments backend and mention it next week."},
            "high",
            "ACTION_NOT_URGENT",
        ),
        (
            {"first_action": "Keep an eye on Payments backend dashboards for a while."},
            "medium",
            "ACTION_DISPROPORTIONATE",
        ),
        (
            {"first_action": "Escalate immediately and page Payments backend on-call now."},
            "low",
            "ACTION_CONTRADICTS_SEVERITY",
        ),
        ({"customer_message": "No worries, whenever it is fixed."}, "high", "TONE_TOO_LIGHT"),
        (
            {"customer_message": "This is a critical emergency, sorry."},
            "medium",
            "TONE_TOO_ALARMING",
        ),
        (
            {
                "customer_message": "We are sorry; ref INC-087, mail payments-oncall@shopnow.example."
            },
            "high",
            "INTERNAL_DETAIL_IN_CUSTOMER_MESSAGE",
        ),
        ({"historical_learning": ""}, "high", "MISSING_HISTORICAL_LEARNING"),
    ],
)
def test_decision_validator_flags_problem(tools, overrides, severity, expected):
    got = codes(validate_decision(decision(**overrides), severity, tools.directory, tools.history))
    assert expected in got


def test_validator_does_not_modify_the_decision(tools):
    d = decision(customer_message="No worries.")
    before = d.model_copy(deep=True)
    validate_decision(d, "high", tools.directory, tools.history)
    assert d == before
