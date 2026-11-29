"""Controlled demo of the guardrail and bounded retry.

A stand-in model keeps answering with a team that is not in the Team Directory. The real pipeline,
guardrails and formatter run unchanged, so the log shows each rejection, the two retries, and the
final manual-routing message.

    python scripts/demo_retry.py              # model never corrects itself -> manual routing
    python scripts/demo_retry.py --recover    # model corrects itself on the second attempt
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from incident_triage.formatter import format_result
from incident_triage.llm import LLMResponse
from incident_triage.models import IncidentInput
from incident_triage.pipeline import TriagePipeline
from incident_triage.tools import build_tools
from incident_triage.tools.sources import LocalJsonSource

DATA = Path(__file__).resolve().parents[1] / "data"

GOOD = {
    "incident_summary": "Customers charged twice after a payment timeout.",
    "severity": "high",
    "severity_justification": "Money taken twice; many customers affected.",
    "primary_team": "Payments backend",
    "first_action": (
        "Escalate now: page the Payments backend on-call (payments-oncall@shopnow.example) "
        "and post in #payments-oncall."
    ),
    "matched_incident_id": "INC-087",
    "historical_learning": "INC-087: duplicate requests after a timeout; fixed and refunded.",
    "customer_message": "We are very sorry. This is our priority and our team is investigating now.",
    "confidence": "high",
}


class StubModel:
    def __init__(self, recover: bool) -> None:
        self.recover, self.calls = recover, 0

    def chat(self, messages, tools):  # noqa: ARG002 - provider interface
        self.calls += 1
        if self.recover and self.calls >= 2:
            return LLMResponse(content=json.dumps(GOOD))
        return LLMResponse(content=json.dumps({**GOOD, "primary_team": "Billing Wizards"}))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--recover", action="store_true")
    args = ap.parse_args()

    model = StubModel(args.recover)
    pipeline = TriagePipeline(model, build_tools(LocalJsonSource(DATA)))
    result = pipeline.run(
        IncidentInput(
            incident_description="Customers are being charged twice after a payment timeout.",
            severity_hint="high",
            users_affected=150,
        )
    )
    print(format_result(result, pipeline.directory.catch_all()))
    print(f"\nmodel calls: {model.calls}  attempts: {result.attempts}  status: {result.status}")
    print("\nEXECUTION LOG")
    for e in result.log:
        print(f"  [attempt {e.attempt}] {e.stage}: {e.detail}")


if __name__ == "__main__":
    main()
