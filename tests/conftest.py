from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from incident_triage.llm import LLMResponse, MockProvider, ToolCall
from incident_triage.models import IncidentInput
from incident_triage.pipeline import TriagePipeline
from incident_triage.tools import ToolRegistry, build_tools
from incident_triage.tools.sources import LocalJsonSource

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "sample-incidents.json"


class ScriptedProvider:
    """Test double: returns pre-written replies in order and records every call."""

    def __init__(self, replies: list[Any]) -> None:
        self._replies = list(replies)
        self.calls: list[list[dict[str, Any]]] = []

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        self.calls.append([dict(m) for m in messages])
        reply = self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, LLMResponse):
            return reply
        return LLMResponse(content=json.dumps(reply))


def tool_round(name: str, **args: Any) -> LLMResponse:
    return LLMResponse(tool_calls=[ToolCall(id=f"c_{name}", name=name, arguments=args)])


def good_payment_decision(**overrides: Any) -> dict[str, Any]:
    d = {
        "incident_summary": "Customers charged twice after a payment timeout.",
        "severity": "high",
        "severity_justification": "Money is being taken twice; 150 customers affected.",
        "primary_team": "Payments backend",
        "first_action": (
            "Escalate now: page the Payments backend on-call (payments-oncall@shopnow.example) "
            "and post in #payments-oncall."
        ),
        "matched_incident_id": "INC-087",
        "historical_learning": "INC-087: duplicate requests after a timeout; fixed and refunded.",
        "customer_message": (
            "We are very sorry. This is our priority and our technical team is investigating now."
        ),
        "confidence": "high",
    }
    d.update(overrides)
    return d


@pytest.fixture
def tools() -> ToolRegistry:
    return build_tools(LocalJsonSource(DATA_DIR))


def make_incident(description: str, severity: str | None = "high", **kw: Any) -> IncidentInput:
    return IncidentInput.model_validate(
        {"incident_description": description, "severity_hint": severity, **kw}
    )


@pytest.fixture
def mock_pipeline(tools: ToolRegistry) -> TriagePipeline:
    return TriagePipeline(MockProvider(), tools)


@pytest.fixture
def scripted_pipeline(tools: ToolRegistry):
    def _make(replies: list[Any]) -> tuple[TriagePipeline, ScriptedProvider]:
        provider = ScriptedProvider(replies)
        return TriagePipeline(provider, tools), provider

    return _make


PAYMENT = "Customers are being charged twice for one order after a payment timeout."
