"""Output guardrails: hard checks on the agent's decision against authoritative data.

These are deterministic and run after every agent attempt. A failure is returned to the agent
as feedback (see pipeline.py); nothing here edits the decision.
"""

from __future__ import annotations

import re

from incident_triage.models import NO_MATCH, SEVERITY_RANK, AgentDecision, Severity, Violation
from incident_triage.tools import IncidentHistory, TeamDirectory

ESCALATION = re.compile(
    r"\b(escalat\w*|page[ds]?|paging|call|phone|notify|alert|contact|raise)\b", re.I
)
MONITOR_ONLY = re.compile(
    r"\b(just|only|simply)\s+(monitor|watch|wait)\b|\bmonitor(ing)?\b|\bkeep(ing)?\s+an\s+eye\b"
    r"|\bwait\s+and\s+see\b|\bno\s+(further\s+)?action\b|\bdo\s+nothing\b"
    r"|\bnothing\s+(to\s+do|needed)\b",
    re.I,
)


def is_monitor_only(action: str) -> bool:
    """True when the action only watches/waits: monitor language and no escalation verb."""
    return bool(MONITOR_ONLY.search(action)) and not ESCALATION.search(action)


def check_output(
    decision: AgentDecision,
    severity_hint: Severity,
    directory: TeamDirectory,
    history: IncidentHistory,
) -> list[Violation]:
    found: list[Violation] = []

    if directory.get(decision.primary_team) is None:
        found.append(
            Violation(
                code="UNKNOWN_TEAM",
                message=(
                    f"'{decision.primary_team}' is not a team in the Team Directory. "
                    f"Use exactly one of: {', '.join(directory.names)}."
                ),
            )
        )

    if (
        decision.matched_incident_id != NO_MATCH
        and history.get(decision.matched_incident_id) is None
    ):
        found.append(
            Violation(
                code="UNKNOWN_INCIDENT_ID",
                message=(
                    f"'{decision.matched_incident_id}' does not exist in Incident History. "
                    f'Use "None" or an id returned by search_incident_history.'
                ),
            )
        )

    if SEVERITY_RANK[decision.severity] < SEVERITY_RANK[severity_hint]:
        found.append(
            Violation(
                code="SEVERITY_DOWNGRADED",
                message=(
                    f"Severity '{decision.severity}' is below the reported severity "
                    f"'{severity_hint}'. Do not downgrade."
                ),
            )
        )

    if severity_hint == "high" and is_monitor_only(decision.first_action):
        found.append(
            Violation(
                code="MONITOR_ONLY_HIGH",
                message=(
                    "A high-severity incident cannot get a monitor-only first action. "
                    "Escalate to the team immediately."
                ),
            )
        )
    return found
