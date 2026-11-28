"""Decision validation: is the recommendation proportionate, concrete and appropriately worded?

Rule-based on purpose. Every criterion here can be decided from the text and the directory, so an
extra LLM call would add cost and non-determinism without adding coverage. The validator only
reports; it never rewrites the decision.
"""

from __future__ import annotations

import re

from incident_triage.guardrails import ESCALATION, is_monitor_only
from incident_triage.models import NO_MATCH, AgentDecision, Severity, Violation
from incident_triage.tools import IncidentHistory, TeamDirectory

URGENT = re.compile(r"\b(now|immediately|urgent\w*|right away|straight away|asap)\b", re.I)
ACTION_VERB = re.compile(
    r"\b(escalat\w*|page|call|phone|contact|email|notify|raise|post|log|open|create|send|ask|"
    r"check|verify|route|pass|inform|tell|file|hand)\b",
    re.I,
)
APOLOGY = re.compile(r"\b(sorry|apolog\w*)\b", re.I)
PRIORITY = re.compile(r"\b(priority|urgent\w*|escalated|investigating|right now)\b", re.I)
DISMISSIVE = re.compile(
    r"no worries|nothing to worry|not a big deal|no rush|whenever|\bminor\b|small issue", re.I
)
ALARMIST = re.compile(r"\b(critical|emergency|major outage|severe|disaster|panic)\b", re.I)
INTERNAL_REF = re.compile(r"\bINC-\d+\b|@\S+\.\w+|#[a-z][\w-]+", re.I)


def validate_decision(
    decision: AgentDecision,
    severity: Severity,
    directory: TeamDirectory,
    history: IncidentHistory,
) -> list[Violation]:
    """`severity` is the incident severity the action and tone must be proportionate to
    (the higher of the reported hint and the agent's own classification)."""
    v: list[Violation] = []
    action, msg = decision.first_action, decision.customer_message

    # -- first action: concrete
    if len(action.split()) < 6 or not ACTION_VERB.search(action):
        v.append(Violation(code="ACTION_VAGUE", message="First action must be a concrete step."))

    # -- first action: proportionate to severity
    if severity in ("medium", "high"):
        team = directory.get(decision.primary_team)
        names = [decision.primary_team]
        if team:
            names += [team.on_call_contact, team.escalation_channel]
        if not any(n.lower() in action.lower() for n in names):
            v.append(
                Violation(
                    code="ACTION_NOT_ROUTED",
                    message="First action must name the team, its contact or its channel.",
                )
            )
        if is_monitor_only(action):
            v.append(
                Violation(
                    code="ACTION_DISPROPORTIONATE",
                    message=f"A monitor-only action is not proportionate to {severity} severity.",
                )
            )
    if severity == "high" and not (ESCALATION.search(action) and URGENT.search(action)):
        v.append(
            Violation(
                code="ACTION_NOT_URGENT",
                message="High severity needs an urgent escalation (e.g. 'Escalate now: page ...').",
            )
        )
    if severity == "low" and ESCALATION.search(action) and URGENT.search(action):
        v.append(
            Violation(
                code="ACTION_CONTRADICTS_SEVERITY",
                message="Low severity should not trigger an urgent escalation.",
            )
        )

    # -- customer message: tone matches urgency, no internal details
    if severity == "high":
        if not (APOLOGY.search(msg) and PRIORITY.search(msg)) or DISMISSIVE.search(msg):
            v.append(
                Violation(
                    code="TONE_TOO_LIGHT",
                    message="High severity message must apologise, state it is a priority, "
                    "and avoid dismissive wording.",
                )
            )
    elif ALARMIST.search(msg):
        v.append(
            Violation(
                code="TONE_TOO_ALARMING",
                message=f"Alarmist wording is out of proportion for {severity} severity.",
            )
        )
    if INTERNAL_REF.search(msg):
        v.append(
            Violation(
                code="INTERNAL_DETAIL_IN_CUSTOMER_MESSAGE",
                message="Customer message must not contain incident ids, emails or channels.",
            )
        )

    # -- history cited => lesson must be stated
    if (
        decision.matched_incident_id != NO_MATCH
        and not (decision.historical_learning or "").strip()
    ):
        if history.get(decision.matched_incident_id):
            v.append(
                Violation(
                    code="MISSING_HISTORICAL_LEARNING",
                    message="State what the matched incident teaches (root cause and fix).",
                )
            )
    return v
