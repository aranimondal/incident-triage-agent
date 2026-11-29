"""Orchestration: intake -> agent -> output guardrails -> decision validation -> result.

One bounded loop covers both validation stages: the initial attempt plus at most MAX_RETRIES
retries. Every rejection is logged with its reason.
"""

from __future__ import annotations

from incident_triage.agent import AgentError, TriageAgent
from incident_triage.decision_validator import validate_decision
from incident_triage.guardrails import check_output
from incident_triage.intake import prepare
from incident_triage.llm import LLMError, LLMProvider
from incident_triage.models import (
    NO_MATCH,
    SEVERITY_RANK,
    AgentDecision,
    IncidentInput,
    LogEvent,
    PipelineResult,
    Recommendation,
    TeamContact,
    Violation,
)
from incident_triage.tools import TeamDirectory, ToolRegistry

MAX_RETRIES = 2


class TriagePipeline:
    def __init__(self, provider: LLMProvider, tools: ToolRegistry) -> None:
        self._provider, self._tools = provider, tools

    @property
    def directory(self) -> TeamDirectory:
        return self._tools.directory

    def run(self, incident: IncidentInput) -> PipelineResult:
        enriched = prepare(incident)
        log: list[LogEvent] = []

        def emit(stage: str, attempt: int, detail: str) -> None:
            log.append(LogEvent(stage=stage, attempt=attempt, detail=detail))

        emit("intake", 0, f"accepted; {enriched.redactions} sensitive value(s) redacted")
        emit(
            "enrichment",
            0,
            f"severity={enriched.severity_hint} ({enriched.severity_source}); "
            f"urgency={enriched.urgency}",
        )

        agent = TriageAgent(self._provider, self._tools)
        agent.start(enriched)
        feedback: str | None = None
        reasons: list[str] = []
        seen_calls = len(self._tools.calls)

        for attempt in range(MAX_RETRIES + 1):
            violations: list[Violation] = []
            decision: AgentDecision | None = None
            ignored: list[str] = []
            try:
                decision, ignored = agent.run(feedback)
            except (AgentError, LLMError) as exc:
                violations.append(Violation(code="AGENT_ERROR", message=str(exc)))
            for name, args in self._tools.calls[seen_calls:]:
                emit("tool_call", attempt, f"{name}({_short(args)})")
            seen_calls = len(self._tools.calls)

            if decision is not None:
                emit(
                    "agent_reply",
                    attempt,
                    f"team='{decision.primary_team}' "
                    f"severity={decision.severity} matched={decision.matched_incident_id}",
                )
                if ignored:
                    emit(
                        "contact_source",
                        attempt,
                        f"ignored model-supplied fields {ignored}; contact comes from directory",
                    )
                violations = check_output(
                    decision, enriched.severity_hint, self._tools.directory, self._tools.history
                )
                emit("output_checks", attempt, _verdict(violations))
                if not violations:
                    effective = max(
                        decision.severity, enriched.severity_hint, key=SEVERITY_RANK.__getitem__
                    )
                    violations = validate_decision(
                        decision, effective, self._tools.directory, self._tools.history
                    )
                    emit("decision_validation", attempt, _verdict(violations))

            if decision is not None and not violations:
                rec = self._build(decision)
                emit("result", attempt, f"routed to '{rec.primary_team}'; contact from directory")
                return PipelineResult(
                    status="routed",
                    attempts=attempt + 1,
                    recommendation=rec,
                    enriched=enriched,
                    log=log,
                )

            reasons = [f"{v.code}: {v.message}" for v in violations]
            if attempt < MAX_RETRIES:
                emit("retry", attempt, f"retry {attempt + 1}/{MAX_RETRIES}: " + " | ".join(reasons))
                feedback = (
                    "Your previous answer was rejected. Fix these problems and reply with the "
                    "corrected JSON object only:\n" + "\n".join(f"- {r}" for r in reasons)
                )

        emit("result", MAX_RETRIES, "retry limit reached; manual routing required")
        return PipelineResult(
            status="manual_routing",
            attempts=MAX_RETRIES + 1,
            failure_reasons=reasons,
            enriched=enriched,
            log=log,
        )

    def _build(self, d: AgentDecision) -> Recommendation:
        team = self._tools.directory.require(d.primary_team)  # contact data is directory-only
        matched = (
            None
            if d.matched_incident_id == NO_MATCH
            else self._tools.history.get(d.matched_incident_id)
        )
        return Recommendation(
            incident_summary=d.incident_summary,
            severity=d.severity,
            severity_justification=d.severity_justification,
            primary_team=team.team,
            team_contact=TeamContact(
                team_id=team.team_id,
                on_call_contact=team.on_call_contact,
                escalation_channel=team.escalation_channel,
            ),
            first_action=d.first_action,
            matched_incident_id=d.matched_incident_id,
            matched_incident=matched,
            historical_learning=d.historical_learning,
            customer_message=d.customer_message,
            confidence=d.confidence,
        )


def _verdict(violations: list[Violation]) -> str:
    return "passed" if not violations else "FAILED: " + " | ".join(v.code for v in violations)


def _short(args: dict) -> str:
    return ", ".join(f"{k}={str(v)[:40]!r}" for k, v in args.items())
