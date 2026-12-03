# Architecture

## High-level design

The system turns a front-desk incident report into one routing recommendation. It has one LLM
agent and everything around it is deterministic. The agent decides *which team* and *what to do
first*; code decides whether that answer is allowed through.

```mermaid
flowchart LR
    A[Incident input] --> B[Redact sensitive text]
    B --> C[Derive severity + urgency]
    C --> G{History lookup required?}
    G -- Yes: production or ambiguous --> D[Agent with history tool]
    G -- No: clearly unrelated --> N[Agent without history tool]
    subgraph tools [Authoritative data]
        T1[(Team Directory)]
        T2[(Incident History)]
    end
    D <-->|Team Directory| T1
    D <-.->|Incident History| T2
    N <-->|Team Directory| T1
    D --> E{Output checks}
    N --> E
    E -- fail --> R{Retries left?}
    E -- pass --> F{Decision validation}
    F -- fail --> R
    R -- yes, with reasons --> G
    R -- no --> M[Manual-routing message]
    F -- pass --> H[Front-desk summary]
```

Two implementations share this design:

| | n8n workflow | Python package |
|---|---|---|
| Orchestration | n8n nodes and an IF-based loop | `pipeline.TriagePipeline` |
| Agent | n8n AI Agent node + Groq Chat Model | `agent.TriageAgent` + `llm.LLMProvider` |
| Tools | Two Google Sheets Tool nodes | `tools.TeamDirectory`, `tools.IncidentHistory` over a `DataSource` |
| Guardrails / validation | Code nodes `04_output_checks.js`, `05_decision_validation.js` | `guardrails.py`, `decision_validator.py` |

The n8n workflow is the deliverable. The two n8n Agent nodes are mutually exclusive configurations of one logical agent: the clearly-unrelated branch is not connected to the Incident History tool. The Python package is an offline reference implementation used
as a test oracle (see `design-decisions.md`).

The Code nodes are kept as `.js` files in `workflow/code/`, embedded into the export by
`scripts/build_workflow.py`, and run under Node.js in the test suite against the Python code.

## Component design (Python)

| Module | Responsibility | Notes |
|---|---|---|
| `intake.py` | Validate input, `redact()`, `derive_severity()`, `derive_urgency()`, `prepare()` | Redaction happens before the agent, the log, or the output sees the text |
| `models.py` | Pydantic contracts: `IncidentInput`, `EnrichedIncident`, `AgentDecision`, `Recommendation`, `PipelineResult` | `AgentDecision` has no contact fields; extras the model emits are ignored |
| `tools/sources.py` | `LocalJsonSource`, `GoogleSheetsSource`, `check_integrity()` | Integrity: unique names/ids; every `resolving_team` is a real team |
| `tools/team_directory.py` | Ranked search, exact `get()`, `require()`, `catch_all()` | Exact, case-sensitive name lookup is the guardrail's source of truth |
| `tools/incident_history.py` | `search()` returns the best match above `MIN_MATCH_SCORE` or `match: null`; `get()` by id | |
| `matching.py` | Tokenise, canonicalise synonyms, TF-IDF cosine | Returns the shared terms so a score can be explained |
| `agent.py` | Prompt, tool-call loop (max 4 rounds per attempt), JSON parsing | Keeps the conversation across retries so tool results are reused |
| `llm.py` | `LLMProvider` protocol; `MockProvider`; `OpenAICompatibleProvider` | Mock derives every value from tool results; no hardcoded teams or contacts |
| `guardrails.py` | Hard checks against authoritative data | Team, incident id, severity floor, monitor-only for high severity |
| `decision_validator.py` | Proportionality, concreteness, tone, no internal detail in customer text | Reports only; never edits |
| `pipeline.py` | The bounded loop, execution log, attaching directory contact | |
| `formatter.py` | Plain-text summary or manual-routing message | |

## Agent interaction and tool flow

1. The pipeline sends the redacted incident plus derived `severity_hint` and `urgency`.
2. The agent calls `search_team_directory(query)`. It receives up to three candidate teams with
   scores, matched terms, contacts and the catch-all team.
3. A deterministic pre-agent gate excludes only clearly unrelated office/facilities/personal reports. Those reports route to an Agent configuration that has no Incident History tool connection. Production-related and ambiguous reports route to the configuration with both tools. This makes the no-history case a workflow-level constraint rather than a prompt-only instruction. The Python mock retains its existing directory-relevance gate.
4. The agent answers with a single JSON object.
5. A tool-round cap (`MAX_TOOL_ROUNDS = 4`) stops an agent that keeps calling tools without
   answering; that counts as a failed attempt.

## Data flow

```
raw input -> intake validation -> redaction -> EnrichedIncident -> agent prompt
agent -> AgentDecision -> guardrails (team, id, severity, monitor-only)
      -> decision validator (action, tone, leakage) -> Recommendation
Recommendation.team_contact <- TeamDirectory.require(primary_team)     # never from the model
Recommendation.matched_incident <- IncidentHistory.get(matched_id)     # never from the model
```

## Guardrail and retry flow

- Attempt 0 is the initial call. Each failure produces `reasons`; if fewer than two retries have
  been used, the reasons are appended to the conversation as a user message and the agent answers
  again.
- Attempt 2 is the last. A failure there ends the loop with `status = manual_routing`.
- Both validators share the same budget, so the worst case is exactly three agent answers.
- In n8n, `Retry or Manual Routing` accumulates `rejection_log`; `Final Output` exposes it with
  `retries_used`.
- Every stage appends to the execution log: `tool_call`, `agent_reply`, `output_checks`,
  `decision_validation`, `retry n/2` with reasons, and `result`. `--show-log` prints it; n8n shows
  the same information in the per-node execution data.
- The validators never change the decision. The only post-agent substitution is the directory lookup
  for contact details, which is recorded in the log (`contact_source`) when the model had supplied
  contact-like fields.

## Failure handling

| Failure | Behaviour |
|---|---|
| Missing or short description, negative counts, bad severity | Rejected at intake with a readable message (CLI exit code 2) |
| Directory / history empty, duplicate ids, history references an unknown team | `DataIntegrityError` at load, before any agent call |
| Model returns prose or malformed JSON | `AGENT_ERROR` / `MALFORMED_OUTPUT`; retried within the budget |
| LLM HTTP error or timeout | `LLMError` with status only (no response body); retried within the budget |
| Unknown team, fabricated incident id, downgraded severity, monitor-only on high | Rejected with the reason sent back to the agent |
| Weak action, wrong tone, internal ids or contacts in the customer message | Rejected by decision validation; same retry path |
| Retries exhausted | Manual-routing message; for high severity it says not to wait and names the catch-all team's contact from the directory |
| Google auth or sheet error | Surfaces as an error before the agent runs (Python) or at the sheet node (n8n) |


## External integration configuration

The n8n workflow reads the ShopNow operational spreadsheet:

- Spreadsheet: [ShopNow incident-routing data](https://docs.google.com/spreadsheets/d/157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ/edit)
- Spreadsheet ID: `157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ`
- Required tabs: `Team Directory` and `Incident History`

The spreadsheet ID is a resource locator, not an authentication credential. It is configured in the workflow export and Python environment example. Google access is still authenticated separately: select an authorized Google Sheets OAuth2 credential in all four n8n sheet nodes. The export does not contain OAuth tokens or credential IDs.

The n8n agent uses Groq's `openai/gpt-oss-120b` model through the Groq Chat Model node. Create a project-scoped key at [Groq Console → API Keys](https://console.groq.com/keys), then store it as an n8n Groq credential and select it on the model node. Never commit the key or embed it in the workflow JSON. The Python reference adapter is provider-neutral and uses the OpenAI-compatible endpoint configuration; for Groq, set `OPENAI_BASE_URL=https://api.groq.com/openai/v1`, `LLM_MODEL=openai/gpt-oss-120b`, `LLM_PROVIDER=openai` and provide the key through `OPENAI_API_KEY` in the local environment only.

Useful provider references: [Groq API quickstart](https://console.groq.com/docs/quickstart), [Groq security onboarding](https://console.groq.com/docs/production-readiness/security-onboarding). Model availability, quotas and rate limits are provider-controlled and should be checked at deployment time.
