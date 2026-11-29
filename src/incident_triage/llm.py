"""Provider-neutral LLM interface with a deterministic mock and an OpenAI-compatible client.

Messages use the OpenAI chat format. The mock derives every value it emits from tool results
and the incident JSON in the prompt, so reviewers can run the full pipeline offline.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from incident_triage.config import Settings

INCIDENT_MARKER = "INCIDENT_JSON:"
# Below this top directory score the report is treated as not being a production fault.
MIN_DOMAIN_SCORE = 0.15


class LLMError(RuntimeError):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMProvider(Protocol):
    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse: ...


# --------------------------------------------------------------------------------------
class MockProvider:
    """Rule-based stand-in for a model. Same interface, same tool-use behaviour."""

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        incident = self._incident(messages)
        text = f"{incident['incident_description']} {incident['symptoms_reported']}".strip()
        results = self._tool_results(messages)
        asked = {
            tc["function"]["name"]
            for m in messages
            if m["role"] == "assistant"
            for tc in m.get("tool_calls", [])
        }

        if "search_team_directory" not in asked:
            return self._call("search_team_directory", {"query": text})
        directory = results["search_team_directory"]
        top = directory["matches"][0] if directory["matches"] else None
        in_domain = top is not None and top["score"] >= MIN_DOMAIN_SCORE
        if in_domain and "search_incident_history" not in asked:
            return self._call("search_incident_history", {"symptoms": text})

        history = results.get("search_incident_history", {}).get("match")
        return LLMResponse(
            content=json.dumps(self._decide(incident, directory, history, in_domain))
        )

    # -- helpers
    @staticmethod
    def _call(name: str, args: dict[str, Any]) -> LLMResponse:
        return LLMResponse(tool_calls=[ToolCall(id=f"call_{name}", name=name, arguments=args)])

    @staticmethod
    def _incident(messages: list[dict[str, Any]]) -> dict[str, Any]:
        for m in messages:
            if m["role"] == "user" and INCIDENT_MARKER in m["content"]:
                line = next(
                    ln for ln in m["content"].splitlines() if ln.startswith(INCIDENT_MARKER)
                )
                return json.loads(line[len(INCIDENT_MARKER) :])
        raise LLMError("mock provider: incident JSON not found in prompt")

    @staticmethod
    def _tool_results(messages: list[dict[str, Any]]) -> dict[str, Any]:
        return {m["name"]: json.loads(m["content"]) for m in messages if m["role"] == "tool"}

    @staticmethod
    def _decide(
        inc: dict[str, Any],
        directory: dict[str, Any],
        history: dict[str, Any] | None,
        in_domain: bool,
    ) -> dict[str, Any]:
        matches = {m["team"]: m for m in directory["matches"]}
        if not in_domain:
            contact = directory["catch_all_team"] or directory["matches"][0]
            team = contact["team"]
            confidence = "low"
        else:
            team = directory["matches"][0]["team"]
            # A historical resolver that is also a top-two candidate decides close calls.
            if history and history["resolving_team"] in [
                m["team"] for m in directory["matches"][:2]
            ]:
                team = history["resolving_team"]
            contact = matches[team]
            confidence = "high" if history else "medium"
        sev = inc["severity_hint"]
        n, mins = inc["users_affected"], inc["minutes_since_start"]
        who, chan = contact["on_call_contact"], contact["escalation_channel"]

        if sev == "high":
            action = (
                f"Escalate now: page the {team} on-call ({who}) and post in {chan} with the "
                f"summary. {n} customers are affected and it has been {mins} minutes."
            )
            msg = (
                "We are very sorry for the trouble. We have escalated this as a priority to our "
                "technical team and they are investigating right now. We will update you as soon "
                "as we know more."
            )
        elif sev == "medium":
            action = (
                f"Raise an urgent ticket with {team} in {chan}, email {who} with the reported "
                "symptoms, and re-check for new reports in 30 minutes."
            )
            msg = (
                "Thank you for letting us know, and sorry for the inconvenience. Our technical "
                "team is looking into it and we will update you shortly."
            )
        else:
            action = (
                f"Log the report with {team} via {chan} ({who}) and tell the customer it has been "
                "passed on; keep an eye out for further reports of the same problem."
            )
            msg = "Thanks for getting in touch. We have passed this on and will let you know if anything changes."

        learning = None
        if history:
            learning = (
                f"{history['incident_id']} ({history['resolving_team']}): {history['root_cause']}. "
                f"Previous fix: {history['resolution']}."
            )
            action += f" Mention {history['incident_id']}: {history['resolution']}."
        summary = f"{inc['incident_description'].rstrip('.')} ({n} customers affected, {mins} min)."
        return {
            "incident_summary": summary,
            "severity": sev,
            "severity_justification": inc["severity_reason"],
            "primary_team": team,
            "first_action": action,
            "matched_incident_id": history["incident_id"] if history else "None",
            "historical_learning": learning,
            "customer_message": msg,
            "confidence": confidence,
        }


# --------------------------------------------------------------------------------------
Transport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


def _http_post(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - https only
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        # Body may echo request details; report status only.
        raise LLMError(f"LLM request failed with HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise LLMError(f"LLM request failed: {type(exc).__name__}") from exc


class OpenAICompatibleProvider:
    """Chat-completions client with tool calling (OpenAI, Azure-compatible gateways, etc.)."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        timeout: float = 60.0,
        transport: Transport = _http_post,
    ) -> None:
        if not api_key:
            raise LLMError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        self._key, self._model = api_key, model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._timeout, self._transport = timeout, transport

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        body = {"model": self._model, "messages": messages, "tools": tools, "temperature": 0}
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        data = self._transport(self._url, headers, body, self._timeout)
        try:
            msg = data["choices"][0]["message"]
            calls = [
                ToolCall(
                    tc["id"],
                    tc["function"]["name"],
                    json.loads(tc["function"]["arguments"] or "{}"),
                )
                for tc in msg.get("tool_calls") or []
            ]
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise LLMError("malformed LLM response") from exc
        return LLMResponse(content=msg.get("content"), tool_calls=calls)


def build_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "mock":
        return MockProvider()
    if settings.llm_provider == "openai":
        return OpenAICompatibleProvider(
            settings.openai_api_key, settings.llm_model, settings.openai_base_url
        )
    raise ValueError(f"unknown LLM_PROVIDER '{settings.llm_provider}' (use mock or openai)")


def extract_json_object(text: str) -> dict[str, Any]:
    """Pull the first JSON object out of a model reply (tolerates code fences / prose)."""
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("no JSON object in reply")
    return json.loads(match.group(0))
