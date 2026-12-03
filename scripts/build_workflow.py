"""Generate workflow/shopnow-incident-routing.n8n.json from workflow/code/*.js.

The Code-node sources live as plain .js files so they can be reviewed and unit-tested; this
script embeds them into the importable export. Run it after editing any file in workflow/code.

    python scripts/build_workflow.py            # rewrite the export
    python scripts/build_workflow.py --check    # exit 1 if the export is stale
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "workflow" / "code"
OUT = ROOT / "workflow" / "shopnow-incident-routing.n8n.json"
NS = uuid.UUID("6f1d3c52-0c64-4b43-9a55-2d7f0c1f9a10")

SHEET_ID = "157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ"
SHEETS_CRED = {"googleSheetsOAuth2Api": {"id": "87HmMIPaouT02xWf", "name": "Google Sheets account"}}
GROQ_CRED = {"groqApi": {"id": "HtMf4xqPUZUnvfKY", "name": "Groq account"}}

SYSTEM_MESSAGE = """You are the Incident Routing Agent for ShopNow's front desk (customer support). \
Front-desk staff are not engineers. Decide which ONE team should handle the incident and what the \
front desk should do first.

Tools:
- Team Directory tool: the only source of team names and contacts. Call it first.
- Incident History tool: past incidents with resolving team, root cause and resolution. Call it only \
when the symptoms may have happened before. Skip it when the report clearly is not a production \
fault (for example an office or personal matter).

Rules:
- Team names and contact details must come from the Team Directory tool, spelled exactly.
- If the Incident History tool returns a match, cite its incident id and the team that resolved it, \
and let it inform your team choice and first action. If there is no match, say so and use "None". \
Never invent an incident id.
- Be decisive: exactly one primary team. If nothing in the directory fits, use the team that handles \
reports that are not production faults.
- Severity must not be lower than severity_hint. For high severity the first action must be an \
immediate escalation (name the team, its contact or channel, and say "now"); never "just monitor".
- Customer message: plain language, no incident ids, emails or channel names. High severity: apologise \
and say it is being treated as a priority. Medium/low: calm and reassuring, no alarming words.

Reply with ONE JSON object and nothing else, using exactly these keys:
incident_summary, severity (low|medium|high), severity_justification, primary_team, first_action, \
matched_incident_id ("None" or a real id), historical_learning (string or null), customer_message, \
confidence (low|medium|high)."""

SYSTEM_MESSAGE_NO_HISTORY = SYSTEM_MESSAGE.replace(
    "- Incident History tool: past incidents with resolving team, root cause and resolution. Call it only "
    "when the symptoms may have happened before. Skip it when the report clearly is not a production "
    "fault (for example an office or personal matter).",
    '- Incident History tool: not available for this report because a deterministic pre-check classified it as clearly unrelated to ShopNow production systems. Set matched_incident_id to "None" and historical_learning to null; do not infer historical incidents.',
).replace(
    "If the Incident History tool returns a match, cite its incident id and the team that resolved it, "
    'and let it inform your team choice and first action. If there is no match, say so and use "None". '
    "Never invent an incident id.",
    'History lookup was intentionally skipped for this report. Use matched_incident_id "None" and historical_learning null. Never invent an incident id.',
)

SETUP_NOTE = """## ShopNow incident routing agent

**Project resources**
- Google Sheet: https://docs.google.com/spreadsheets/d/157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ/edit
- Spreadsheet ID: `157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ`
- Groq API keys: https://console.groq.com/keys
- Groq API quickstart: https://console.groq.com/docs/quickstart

**Before running**
1. Confirm the spreadsheet has tabs `Team Directory` and `Incident History`; use the CSV templates in `data/google_sheets/` only if you need to recreate the data.
2. In the 4 nodes `Read Team Directory`, `Read Incident History`, `Team Directory Tool`, `Incident History Tool`: select your Google Sheets OAuth2 credential, set the document ID above and select the matching tab.
3. Create a dedicated Groq API key in the Groq Console and store it in an n8n Groq credential. Select that credential in `Groq Chat Model`. Never put the key in this workflow export, source code or Git.
4. Edit `Incident Input`, then click *Execute workflow*.

**Security:** credential references in this export are placeholders. Configure credentials in n8n after import. Do not commit API keys, OAuth tokens or service-account private keys. Check current model availability, rate limits and quotas in the provider console/docs; do not rely on fixed quota figures in this note.

**Flow:** input -> redact -> severity/urgency -> read sheets -> build prompt -> deterministic history-lookup gate -> agent with history tool (production/ambiguous reports) or agent without history tool (clearly unrelated office/facilities reports) -> output checks -> decision validation -> final summary. A failed check loops back through the same gate with the reasons, at most 2 retries, then a manual-routing message.
"""


def _id(name: str) -> str:
    return str(uuid.uuid5(NS, name))


def _node(
    name: str,
    type_: str,
    version: float,
    pos: tuple[int, int],
    params: dict[str, Any],
    **extra: Any,
) -> dict[str, Any]:
    return {
        "parameters": params,
        "id": _id(name),
        "name": name,
        "type": type_,
        "typeVersion": version,
        "position": list(pos),
        **extra,
    }


def _code(name: str, file: str, pos: tuple[int, int]) -> dict[str, Any]:
    js = (CODE / file).read_text(encoding="utf-8")
    return _node(name, "n8n-nodes-base.code", 2, pos, {"jsCode": js})


def _if(name: str, field: str, pos: tuple[int, int]) -> dict[str, Any]:
    cond = {
        "id": _id(name + ":cond"),
        "leftValue": "={{ $json." + field + " }}",
        "rightValue": "",
        "operator": {"type": "boolean", "operation": "true", "singleValue": True},
    }
    return _node(
        name,
        "n8n-nodes-base.if",
        2.2,
        pos,
        {
            "conditions": {
                "options": {
                    "caseSensitive": True,
                    "leftValue": "",
                    "typeValidation": "strict",
                    "version": 2,
                },
                "conditions": [cond],
                "combinator": "and",
            },
            "options": {},
        },
    )


def _sheet(tab: str) -> dict[str, Any]:
    return {
        "documentId": {"__rl": True, "value": SHEET_ID, "mode": "id"},
        "sheetName": {"__rl": True, "value": tab, "mode": "name"},
        "options": {},
    }


def _link(target: str, type_: str = "main", index: int = 0) -> dict[str, Any]:
    return {"node": target, "type": type_, "index": index}


def build() -> dict[str, Any]:
    sample = {
        "error_summary": "Customers are being charged twice for one order after a payment timeout.",
        "specific_error": "",
        "users_affected": 150,
        "minutes_since_start": 20,
    }
    assignments = [
        {
            "id": _id("in:" + k),
            "name": k,
            "value": v,
            "type": "number" if isinstance(v, int) else "string",
        }
        for k, v in sample.items()
    ]
    tool_common = {"descriptionType": "manual", "resource": "sheet", "operation": "read"}
    nodes = [
        _node(
            "Setup Notes",
            "n8n-nodes-base.stickyNote",
            1,
            (-200, -140),
            {"content": SETUP_NOTE, "height": 300, "width": 640},
        ),
        _node("Manual Trigger", "n8n-nodes-base.manualTrigger", 1, (0, 300), {}),
        _node(
            "Incident Input",
            "n8n-nodes-base.set",
            3.4,
            (220, 300),
            {"assignments": {"assignments": assignments}, "options": {}},
        ),
        _code("Redact Sensitive Text", "01_redact.js", (440, 300)),
        _code("Derive Severity and Urgency", "02_enrich.js", (660, 300)),
        _node(
            "Read Team Directory",
            "n8n-nodes-base.googleSheets",
            4.5,
            (880, 300),
            {"resource": "sheet", "operation": "read", **_sheet("Team Directory")},
            executeOnce=True,
            credentials=SHEETS_CRED,
        ),
        _node(
            "Read Incident History",
            "n8n-nodes-base.googleSheets",
            4.5,
            (1100, 300),
            {"resource": "sheet", "operation": "read", **_sheet("Incident History")},
            executeOnce=True,
            credentials=SHEETS_CRED,
        ),
        _code("Build Agent Prompt", "03_build_prompt.js", (1320, 300)),
        _code("Classify History Lookup", "03a_history_gate.js", (1480, 300)),
        _if("History Lookup Required?", "history_lookup_required", (1660, 300)),
        _node(
            "Incident Routing Agent",
            "@n8n/n8n-nodes-langchain.agent",
            1.7,
            (1880, 220),
            {
                "promptType": "define",
                "text": "={{ $json.prompt }}",
                "hasOutputParser": False,
                "options": {"systemMessage": SYSTEM_MESSAGE, "maxIterations": 4},
            },
            onError="continueRegularOutput",
        ),
        _node(
            "Incident Routing Agent (No History)",
            "@n8n/n8n-nodes-langchain.agent",
            1.7,
            (1880, 420),
            {
                "promptType": "define",
                "text": "={{ $json.prompt }}",
                "hasOutputParser": False,
                "options": {"systemMessage": SYSTEM_MESSAGE_NO_HISTORY, "maxIterations": 4},
            },
            onError="continueRegularOutput",
        ),
        _node(
            "Groq Chat Model",
            "@n8n/n8n-nodes-langchain.lmChatGroq",
            1,
            (1440, 540),
            {
                "model": "openai/gpt-oss-120b",
                "options": {"temperature": 0, "maxTokensToSample": 1024},
            },
            credentials=GROQ_CRED,
        ),
        _node(
            "Team Directory Tool",
            "n8n-nodes-base.googleSheetsTool",
            4.5,
            (1580, 540),
            {
                **tool_common,
                **_sheet("Team Directory"),
                "toolDescription": (
                    "Team Directory. Returns every team with its exact name, what it owns, the "
                    "symptoms it typically handles, its on-call contact and escalation channel. "
                    "Use it to decide which team owns the problem and who to contact. It is the "
                    "only valid source of team names and contacts."
                ),
            },
            credentials=SHEETS_CRED,
        ),
        _node(
            "Incident History Tool",
            "n8n-nodes-base.googleSheetsTool",
            4.5,
            (1740, 540),
            {
                **tool_common,
                **_sheet("Incident History"),
                "toolDescription": (
                    "Incident History of past incidents: incident_id, symptoms_reported, "
                    "resolving_team, root_cause, resolution. Use it to check whether the reported "
                    "symptoms have happened before and which team fixed them. Only cite incident "
                    "ids that appear here."
                ),
            },
            credentials=SHEETS_CRED,
        ),
        _code("Output Checks", "04_output_checks.js", (1860, 300)),
        _if("Output Checks Passed?", "passed", (2080, 300)),
        _code("Decision Validation", "05_decision_validation.js", (2300, 200)),
        _if("Decision Valid?", "passed", (2520, 200)),
        _code("Retry or Manual Routing", "06_retry_or_manual.js", (2300, 420)),
        _if("Retry Allowed?", "retry", (2520, 420)),
        _code("Final Output", "07_final_output.js", (2760, 300)),
    ]
    connections = {
        "Manual Trigger": {"main": [[_link("Incident Input")]]},
        "Incident Input": {"main": [[_link("Redact Sensitive Text")]]},
        "Redact Sensitive Text": {"main": [[_link("Derive Severity and Urgency")]]},
        "Derive Severity and Urgency": {"main": [[_link("Read Team Directory")]]},
        "Read Team Directory": {"main": [[_link("Read Incident History")]]},
        "Read Incident History": {"main": [[_link("Build Agent Prompt")]]},
        "Build Agent Prompt": {"main": [[_link("Classify History Lookup")]]},
        "Classify History Lookup": {"main": [[_link("History Lookup Required?")]]},
        "History Lookup Required?": {
            "main": [
                [_link("Incident Routing Agent")],
                [_link("Incident Routing Agent (No History)")],
            ]
        },
        "Incident Routing Agent": {"main": [[_link("Output Checks")]]},
        "Incident Routing Agent (No History)": {"main": [[_link("Output Checks")]]},
        "Groq Chat Model": {
            "ai_languageModel": [
                [
                    _link("Incident Routing Agent", "ai_languageModel"),
                    _link("Incident Routing Agent (No History)", "ai_languageModel"),
                ]
            ]
        },
        "Team Directory Tool": {
            "ai_tool": [
                [
                    _link("Incident Routing Agent", "ai_tool"),
                    _link("Incident Routing Agent (No History)", "ai_tool"),
                ]
            ]
        },
        "Incident History Tool": {"ai_tool": [[_link("Incident Routing Agent", "ai_tool")]]},
        "Output Checks": {"main": [[_link("Output Checks Passed?")]]},
        "Output Checks Passed?": {
            "main": [[_link("Decision Validation")], [_link("Retry or Manual Routing")]]
        },
        "Decision Validation": {"main": [[_link("Decision Valid?")]]},
        "Decision Valid?": {"main": [[_link("Final Output")], [_link("Retry or Manual Routing")]]},
        "Retry or Manual Routing": {"main": [[_link("Retry Allowed?")]]},
        "Retry Allowed?": {"main": [[_link("Build Agent Prompt")], [_link("Final Output")]]},
    }
    return {
        "name": "ShopNow - Smart Incident Response Agent",
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1"},
        "pinData": {},
        "meta": {"templateCredsSetupCompleted": False},
    }


def render() -> str:
    return json.dumps(build(), indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if the committed export is stale")
    args = ap.parse_args()
    text = render()
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("workflow export is stale: run python scripts/build_workflow.py", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
