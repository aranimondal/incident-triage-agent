"""End-to-end scenarios through the full pipeline (intake -> agent -> both validators)."""

from __future__ import annotations

import pytest
from conftest import PAYMENT, good_payment_decision, make_incident, tool_round

from incident_triage.formatter import format_result
from incident_triage.llm import LLMError
from incident_triage.pipeline import MAX_RETRIES


# ---- routing with the deterministic provider -----------------------------------------
@pytest.mark.parametrize(
    ("description", "severity", "team", "incident"),
    [
        (PAYMENT, "high", "Payments backend", "INC-087"),
        (
            "Checkout page errors after this morning's deployment and the cart cannot proceed.",
            "high",
            "Checkout platform",
            "INC-112",
        ),
        (
            "Customers receive empty search results even when products are available.",
            "medium",
            "Catalog and search",
            "INC-094",
        ),
    ],
)
def test_routes_to_expected_team_and_history(mock_pipeline, description, severity, team, incident):
    result = mock_pipeline.run(make_incident(description, severity, users_affected=50))
    assert result.status == "routed"
    assert result.recommendation.primary_team == team
    assert result.recommendation.matched_incident_id == incident
    assert result.attempts == 1


def test_different_inputs_give_different_actions_and_tone(mock_pipeline):
    pay = mock_pipeline.run(make_incident(PAYMENT, "high", users_affected=150)).recommendation
    search = mock_pipeline.run(
        make_incident("Customers receive empty search results for in-stock products.", "medium")
    ).recommendation
    assert pay.primary_team != search.primary_team
    assert pay.first_action != search.first_action
    assert "priority" in pay.customer_message and "priority" not in search.customer_message


def test_high_severity_gets_urgent_first_action(mock_pipeline):
    rec = mock_pipeline.run(make_incident(PAYMENT, "high")).recommendation
    assert rec.first_action.lower().startswith("escalate now")
    assert "monitor" not in rec.first_action.lower()


# ---- history tool usage --------------------------------------------------------------
def test_historical_match_returns_existing_incident_id(mock_pipeline, tools):
    rec = mock_pipeline.run(make_incident(PAYMENT, "high")).recommendation
    assert rec.matched_incident_id in tools.history.ids
    assert rec.matched_incident.resolving_team == "Payments backend"
    assert "INC-087" in rec.historical_learning


def test_no_relevant_match_returns_none(mock_pipeline, tools):
    desc = "Customer cannot reset their password and wants to know what the loyalty tiers are."
    result = mock_pipeline.run(make_incident(desc, "low"))
    assert tools.called("search_incident_history")  # looked, found nothing
    assert result.recommendation.matched_incident_id == "None"
    assert result.recommendation.matched_incident is None


def test_unrelated_symptoms_do_not_call_history_tool(mock_pipeline, tools):
    result = mock_pipeline.run(
        make_incident("The coffee machine on the third floor is broken.", "low")
    )
    assert tools.called("search_team_directory")
    assert not tools.called("search_incident_history")
    assert result.recommendation.primary_team == "Customer support"
    assert result.recommendation.matched_incident_id == "None"


# ---- contact source integrity --------------------------------------------------------
def test_contact_details_come_from_directory_not_the_model(scripted_pipeline, tools):
    forged = good_payment_decision(
        on_call_contact="attacker@evil.example", escalation_channel="#fake", team_contact="x"
    )
    pipeline, _ = scripted_pipeline([forged])
    result = pipeline.run(make_incident(PAYMENT, "high"))
    team = tools.directory.require("Payments backend")
    assert result.recommendation.team_contact.on_call_contact == team.on_call_contact
    assert result.recommendation.team_contact.escalation_channel == team.escalation_channel
    assert "attacker@evil.example" not in format_result(result)
    assert any("ignored model-supplied fields" in e.detail for e in result.log)


# ---- guardrail failure -> feedback -> retry ------------------------------------------
def test_invalid_team_is_rejected_then_corrected(scripted_pipeline):
    pipeline, provider = scripted_pipeline(
        [good_payment_decision(primary_team="Billing Wizards"), good_payment_decision()]
    )
    result = pipeline.run(make_incident(PAYMENT, "high"))
    assert result.status == "routed" and result.attempts == 2
    assert result.recommendation.primary_team == "Payments backend"
    feedback = provider.calls[1][-1]["content"]  # what the agent was told on the retry
    assert "UNKNOWN_TEAM" in feedback and "Billing Wizards" in feedback
    assert any(e.stage == "retry" and "UNKNOWN_TEAM" in e.detail for e in result.log)


def test_fabricated_incident_id_is_rejected_then_corrected(scripted_pipeline):
    pipeline, provider = scripted_pipeline(
        [good_payment_decision(matched_incident_id="INC-999"), good_payment_decision()]
    )
    result = pipeline.run(make_incident(PAYMENT, "high"))
    assert result.status == "routed" and result.attempts == 2
    assert "UNKNOWN_INCIDENT_ID" in provider.calls[1][-1]["content"]
    assert result.recommendation.matched_incident_id == "INC-087"


def test_monitor_only_action_for_high_severity_is_rejected(scripted_pipeline):
    bad = good_payment_decision(first_action="Just monitor the situation for now.")
    pipeline, provider = scripted_pipeline([bad, good_payment_decision()])
    result = pipeline.run(make_incident(PAYMENT, "high"))
    assert result.attempts == 2
    assert "MONITOR_ONLY_HIGH" in provider.calls[1][-1]["content"]


def test_severity_downgrade_is_rejected(scripted_pipeline):
    bad = good_payment_decision(severity="low")
    pipeline, provider = scripted_pipeline([bad, good_payment_decision()])
    result = pipeline.run(make_incident(PAYMENT, "high"))
    assert result.attempts == 2
    assert "SEVERITY_DOWNGRADED" in provider.calls[1][-1]["content"]


def test_decision_validation_failure_also_triggers_retry(scripted_pipeline):
    casual = good_payment_decision(customer_message="No worries, it is a minor thing.")
    pipeline, provider = scripted_pipeline([casual, good_payment_decision()])
    result = pipeline.run(make_incident(PAYMENT, "high"))
    assert result.attempts == 2
    assert "TONE_TOO_LIGHT" in provider.calls[1][-1]["content"]
    assert [e.detail for e in result.log if e.stage == "decision_validation"][0].startswith(
        "FAILED"
    )


def test_retry_does_not_repeat_tool_calls(scripted_pipeline, tools):
    pipeline, _ = scripted_pipeline(
        [
            tool_round("search_team_directory", query="charged twice"),
            good_payment_decision(primary_team="Nope"),
            good_payment_decision(),
        ]
    )
    pipeline.run(make_incident(PAYMENT, "high"))
    assert [n for n, _ in tools.calls] == ["search_team_directory"]


# ---- bounded retries -> manual routing -----------------------------------------------
def test_retry_limit_exhausted_returns_manual_routing(scripted_pipeline):
    pipeline, provider = scripted_pipeline([good_payment_decision(primary_team="Nope")])
    result = pipeline.run(make_incident(PAYMENT, "high"))
    assert result.status == "manual_routing"
    assert result.recommendation is None
    assert result.attempts == MAX_RETRIES + 1 == 3
    assert len(provider.calls) == 3  # initial attempt + exactly two retries, then stop
    assert [e.detail.split(":")[0] for e in result.log if e.stage == "retry"] == [
        "retry 1/2",
        "retry 2/2",
    ]
    text = format_result(result)
    assert "MANUAL ROUTING REQUIRED" in text and "UNKNOWN_TEAM" in text


def test_manual_routing_message_for_high_severity_says_not_to_wait(scripted_pipeline, tools):
    pipeline, _ = scripted_pipeline([good_payment_decision(primary_team="Nope")])
    result = pipeline.run(make_incident(PAYMENT, "high"))
    text = format_result(result, tools.directory.catch_all())
    assert "do not wait" in text and "support-lead@shopnow.example" in text


def test_llm_outage_is_bounded_and_ends_in_manual_routing(scripted_pipeline):
    pipeline, provider = scripted_pipeline([LLMError("LLM request failed with HTTP 503")])
    result = pipeline.run(make_incident(PAYMENT, "high"))
    assert result.status == "manual_routing" and len(provider.calls) == 3
    assert "AGENT_ERROR" in result.failure_reasons[0]


def test_agent_that_never_stops_calling_tools_is_cut_off(scripted_pipeline):
    pipeline, provider = scripted_pipeline([tool_round("search_team_directory", query="x")])
    result = pipeline.run(make_incident(PAYMENT, "high"))
    assert result.status == "manual_routing"
    assert len(provider.calls) <= 3 * 4  # attempts x MAX_TOOL_ROUNDS


def test_unparseable_reply_is_retried(scripted_pipeline):
    from incident_triage.llm import LLMResponse

    pipeline, _ = scripted_pipeline(
        [LLMResponse(content="Sure! I think payments."), good_payment_decision()]
    )
    result = pipeline.run(make_incident(PAYMENT, "high"))
    assert result.status == "routed" and result.attempts == 2
