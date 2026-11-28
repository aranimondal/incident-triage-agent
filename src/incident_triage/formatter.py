"""Front-desk presentation. Plain text only: no JSON, no model reasoning."""

from __future__ import annotations

from incident_triage.models import PipelineResult, Team


def format_result(result: PipelineResult, catch_all: Team | None = None) -> str:
    if result.status == "manual_routing":
        return _manual(result, catch_all)
    rec = result.recommendation
    assert rec is not None
    c = rec.team_contact
    lines = [
        f"INCIDENT: {rec.incident_summary}",
        f"SEVERITY: {rec.severity.upper()} ({rec.severity_justification})",
        "",
        f"SEND TO:  {rec.primary_team}",
        f"CONTACT:  {c.on_call_contact}   CHANNEL: {c.escalation_channel}",
        "",
        f"DO THIS FIRST: {rec.first_action}",
    ]
    if rec.matched_incident:
        m = rec.matched_incident
        lines += [
            "",
            f"SEEN BEFORE: {m.incident_id}, resolved by {m.resolving_team}.",
            f"  Cause: {m.root_cause}. Fix: {m.resolution}.",
        ]
    else:
        lines += ["", "SEEN BEFORE: No similar past incident found."]
    lines += [
        "",
        f'TELL THE CUSTOMER: "{rec.customer_message}"',
        f"CONFIDENCE: {rec.confidence}",
    ]
    return "\n".join(lines)


def _manual(result: PipelineResult, catch_all: Team | None) -> str:
    lines = [
        "MANUAL ROUTING REQUIRED",
        f"The system could not produce a validated recommendation after {result.attempts} attempts.",
        "Please route this incident by hand.",
        f"SEVERITY REPORTED: {result.enriched.severity_hint.upper()}",
    ]
    if result.enriched.severity_hint == "high":
        lines.append("This is high severity: do not wait. Ask a team lead to route it now.")
    if catch_all:
        lines.append(
            f"If unsure, hand it to {catch_all.team}: {catch_all.on_call_contact} "
            f"({catch_all.escalation_channel})."
        )
    lines.append("Reasons the checks failed: " + "; ".join(result.failure_reasons))
    return "\n".join(lines)
