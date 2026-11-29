"""Incident Triage Agent: a bounded tool-using conversation with the LLM provider.

The agent never validates or formats. It returns a parsed AgentDecision (or a reason it could
not) and the pipeline decides what happens next.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from incident_triage.llm import INCIDENT_MARKER, LLMProvider, extract_json_object
from incident_triage.models import AgentDecision, EnrichedIncident
from incident_triage.tools import ToolRegistry

MAX_TOOL_ROUNDS = 4  # model <-> tool exchanges per attempt; stops runaway tool loops

SYSTEM_PROMPT = """You are an incident routing agent for the ShopNow front desk.
Decide which single team should handle the incident and what the front desk does first.

Rules:
- Call search_team_directory first. Team names and contact details may only come from tool results.
- Call search_incident_history only if the symptoms plausibly match a past production fault. Skip it for clearly unrelated reports. Cite an incident id only if the tool returned it; otherwise use "None".
- Be decisive: exactly one primary team. Severity must not be lower than severity_hint.
- High severity: the first action must be an immediate escalation, never "just monitor".
- Customer message: plain language, no internal jargon; tone must match severity.

Reply with one JSON object and nothing else, with keys:
incident_summary, severity (low|medium|high), severity_justification, primary_team,
first_action, matched_incident_id, historical_learning (string or null), customer_message,
confidence (low|medium|high)."""


def build_prompt(incident: EnrichedIncident) -> str:
    payload = {
        "incident_description": incident.incident_description,
        "symptoms_reported": incident.symptoms_reported,
        "users_affected": incident.users_affected,
        "minutes_since_start": incident.minutes_since_start,
        "severity_hint": incident.severity_hint,
        "severity_reason": incident.severity_reason,
        "urgency": incident.urgency,
    }
    return f"Route this incident.\n{INCIDENT_MARKER}{json.dumps(payload)}"


class AgentError(RuntimeError):
    """The agent could not produce a parseable decision."""


class TriageAgent:
    def __init__(self, provider: LLMProvider, tools: ToolRegistry) -> None:
        self._provider, self._tools = provider, tools
        self._messages: list[dict[str, Any]] = []

    def start(self, incident: EnrichedIncident) -> None:
        self._messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(incident)},
        ]

    def run(self, feedback: str | None = None) -> tuple[AgentDecision, list[str]]:
        """One attempt. Conversation state is kept across retries so earlier tool results are
        reused instead of fetched again. Returns (decision, ignored_field_names)."""
        if feedback:
            self._messages.append({"role": "user", "content": feedback})
        for _ in range(MAX_TOOL_ROUNDS):
            reply = self._provider.chat(self._messages, self._tools.specs)
            if reply.tool_calls:
                self._messages.append(
                    {
                        "role": "assistant",
                        "content": reply.content,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.name,
                                    "arguments": json.dumps(tc.arguments),
                                },
                            }
                            for tc in reply.tool_calls
                        ],
                    }
                )
                for tc in reply.tool_calls:
                    self._messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": tc.name,
                            "content": self._tools.call(tc.name, tc.arguments),
                        }
                    )
                continue
            self._messages.append({"role": "assistant", "content": reply.content})
            return self._parse(reply.content or "")
        raise AgentError(f"no final answer after {MAX_TOOL_ROUNDS} tool rounds")

    @staticmethod
    def _parse(text: str) -> tuple[AgentDecision, list[str]]:
        try:
            raw = extract_json_object(text)
            decision = AgentDecision.model_validate(raw)
        except (ValueError, ValidationError) as exc:
            raise AgentError(f"reply was not a valid decision object: {exc}") from exc
        ignored = sorted(set(raw) - set(AgentDecision.model_fields))
        return decision, ignored
