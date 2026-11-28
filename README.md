# incident-triage-agent

An incident routing agent for ShopNow's front desk. Given a plain-language incident report it
recommends **which team should handle it** and **what the front desk should do first**, using a
Team Directory and an Incident History as the only sources of team names, contacts and incident IDs.

The assignment brief (Task 2, "Smart Incident Response Agent") asks for an **n8n** workflow with a
JSON export. That export is the primary deliverable. This repository also contains a Python
implementation of the same pipeline, which exists so the guardrail logic can be run and tested
without n8n, Google credentials or an LLM account.

| | What it is | Where |
|---|---|---|
| n8n workflow | Importable export: Manual Trigger, redaction, enrichment, AI Agent with two Google Sheets tools, output checks, bounded retry, decision validation, final summary | `workflow/shopnow-incident-routing.n8n.json` |
| Python implementation | Same stages as a CLI and library; deterministic mock LLM plus an OpenAI-compatible client | `src/incident_triage/` |
| Tests | 196 pytest cases, including Node.js execution of every n8n Code node compared with the Python implementation | `tests/` |

## What has and has not been verified

- Python implementation: run end to end in mock mode; all tests pass (see [Tests](#tests)).
- n8n Code nodes: each one executes under Node.js with a mocked n8n context and is compared against
  the Python implementation (`tests/test_workflow.py`).
- **Not done:** the export has not been imported into a running n8n instance, no Google Sheet has been
  created or connected, and the OpenAI-compatible client has not been called against a live API
  (it is unit-tested with a fake transport). The agent's real tool-calling behaviour in n8n is
  therefore unobserved. Node and parameter names were checked against the `n8n-nodes-base` and
  `@n8n/n8n-nodes-langchain` 2.49.8 packages.
- No demo video is included.

## How it works

```
Manual Trigger -> Incident Input -> Redact Sensitive Text -> Derive Severity and Urgency
   -> Read Team Directory -> Read Incident History -> Build Agent Prompt
   -> AI Agent (tools: Team Directory, Incident History)
   -> Output Checks -> Decision Validation -> Final Output
          \_____ on failure: Retry or Manual Routing ----+---> back to Build Agent Prompt (max 2)
                                                          \--> Final Output (manual-routing message)
```

1. **Intake and redaction.** Input is validated, then emails, phone numbers, long numbers and
   token-like strings are masked before anything else sees the text.
2. **Enrichment.** `severity_hint` and `urgency` are derived from users affected, elapsed minutes and
   a few high-impact keywords (thresholds in [docs/design-decisions.md](docs/design-decisions.md)).
3. **Agent.** The LLM may call two tools: *Team Directory* (always) and *Incident History* (only when
   the symptoms may have happened before). It returns one decision.
4. **Output checks (deterministic).** The team must match a directory entry exactly; the matched
   incident ID must be `None` or exist in the history; severity may not drop below the hint; a high
   severity incident may not get a monitor-only action.
5. **Decision validation (deterministic).** The first action must be concrete and proportionate to the
   severity, and the customer message tone must match the urgency.
6. **Bounded retry.** A failure from either check goes back to the agent with the reasons. The initial
   attempt plus two retries is the hard limit; after that the output is a manual-routing message.
7. **Final output.** Plain text for a non-technical reader. Contact details are always taken from the
   Team Directory by exact team name, never from the model's reply.

More detail: [docs/architecture.md](docs/architecture.md), [docs/design-decisions.md](docs/design-decisions.md).

## Repository layout

```
src/incident_triage/   intake.py  agent.py  guardrails.py  decision_validator.py  pipeline.py
                       models.py  llm.py  matching.py  formatter.py  config.py  main.py
                       tools/ (team_directory.py  incident_history.py  sources.py)
data/                  team_directory.json  incident_history.json  google_sheets/*.csv
workflow/              shopnow-incident-routing.n8n.json  code/*.js (Code-node sources)
scripts/build_workflow.py   regenerates the export from workflow/code
examples/sample-incidents.json
tests/  docs/  .github/workflows/tests.yml
```

## Setup (Python)

Requires Python 3.10+. Node.js 18+ is optional and only needed for the Code-node parity tests.

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env                                   # optional; defaults work in mock mode
```

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock` (deterministic, offline) or `openai` (OpenAI-compatible endpoint) |
| `LLM_MODEL` | `gpt-4o-mini` | Model name for `openai` |
| `OPENAI_API_KEY` | | Required for `openai`. Read from the environment only |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Any OpenAI-compatible gateway |
| `DATA_SOURCE` | `local` | `local` (JSON in `data/`) or `sheets` (Google Sheets) |
| `INCIDENT_TRIAGE_DATA_DIR` | `./data` | Alternative folder for the JSON files |
| `GOOGLE_SHEET_ID` | | Required for `sheets` |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | | Optional key file path (keep it outside the repo); empty uses interactive OAuth |

## Run

```bash
# sample scenarios (names are in examples/sample-incidents.json)
incident-triage --file examples/sample-incidents.json --name payment-duplicate-charge --show-log
incident-triage --file examples/sample-incidents.json --name search-empty-results --show-log
incident-triage --file examples/sample-incidents.json --name checkout-after-deployment
incident-triage --file examples/sample-incidents.json --name unrelated-office-issue --show-log

# ad hoc
incident-triage --description "Customers see no search results" --severity medium --users 40 --minutes 30
```

`python -m incident_triage ...` is equivalent. Exit codes: `0` routed, `2` invalid input or
configuration, `3` manual routing required. `--show-log` prints the execution log, including each
tool call, each rejection reason and the retry count.

Example (abridged) for the payment scenario:

```
SEND TO:  Payments backend
CONTACT:  payments-oncall@shopnow.example   CHANNEL: #payments-oncall
DO THIS FIRST: Escalate now: page the Payments backend on-call (...) ...
SEEN BEFORE: INC-087, resolved by Payments backend.
TELL THE CUSTOMER: "We are very sorry for the trouble. We have escalated this as a priority ..."
```

### Using a real model

```bash
export LLM_PROVIDER=openai OPENAI_API_KEY=...   # key stays in the environment, never in files
incident-triage --file examples/sample-incidents.json --name payment-duplicate-charge --show-log
```

If the model's answer fails a check, the log shows the rejection and the retry. If it never passes,
the result is the manual-routing message.

## Google Sheets

Both the n8n workflow and the Python `sheets` data source expect one spreadsheet with two tabs.
**No sheet has been created for this repository**; create your own:

1. In Google Sheets create a spreadsheet (for example "ShopNow Support Data") with tabs named exactly
   `Team Directory` and `Incident History`.
2. Import `data/google_sheets/team_directory.csv` and `incident_history.csv` into the respective tabs
   (File > Import > Replace current sheet). Row 1 must stay as the header.

| Tab | Columns |
|---|---|
| Team Directory | `team_id`, `team`, `owns`, `typical_symptoms_reported`, `on_call_contact`, `escalation_channel`, `catch_all` (TRUE for the team that takes reports that are not production faults) |
| Incident History | `incident_id`, `symptoms_reported`, `resolving_team`, `root_cause`, `resolution` |

The assignment's own sample rows are included (`Payments backend`, `Catalog and search`, `INC-087`,
`INC-101`); the other teams and incidents are additions.

### n8n

1. Import `workflow/shopnow-incident-routing.n8n.json` (Workflows > Import from file).
2. Create credentials in n8n: *Google Sheets OAuth2* (n8n's own consent screen; no password or key is
   stored in this repo) and *OpenAI*. Assign them in `Read Team Directory`, `Read Incident History`,
   `Team Directory Tool`, `Incident History Tool` and `OpenAI Chat Model`.
3. Set the document to your sheet in the same four Google Sheets nodes.
4. Edit the values in `Incident Input` and run the workflow. Output is in `Final Output` (`summary`).

If you edit a Code node, change the file in `workflow/code/`, then run
`python scripts/build_workflow.py` so the export and the tests stay in sync.

### Python

```bash
pip install -e ".[sheets]"
export DATA_SOURCE=sheets GOOGLE_SHEET_ID=<id from the sheet URL>
# Either: service account. Share the sheet with the account's e-mail, keep the key file outside the repo
export GOOGLE_SERVICE_ACCOUNT_FILE=/secure/path/key.json
# Or: leave it empty and gspread starts its browser OAuth flow (needs an OAuth client file in
# ~/.config/gspread/credentials.json; the resulting token is stored there too, not in the repo)
incident-triage --file examples/sample-incidents.json --name search-empty-results
```

Troubleshooting:

| Symptom | Likely cause |
|---|---|
| `Google Sheets support needs the optional extra` | `pip install -e ".[sheets]"` |
| `WorksheetNotFound` | Tab names must be exactly `Team Directory` / `Incident History` |
| 403 / `PERMISSION_DENIED` | Sheet not shared with the service-account e-mail, or the Sheets/Drive API is not enabled |
| `Incident History references unknown teams` | `resolving_team` must equal a `team` value exactly |
| Validation error on a team row | Missing header or column, or an empty `team_id` |
| n8n: `UNKNOWN_TEAM` every time | The model is paraphrasing team names; check the Team Directory tool is connected and its tab name is correct |

## Tests

```bash
pytest                                  # 196 tests
ruff check . && ruff format --check .
python scripts/build_workflow.py --check
```

Coverage of the scenarios in the brief:

| Scenario | Test |
|---|---|
| Duplicate payment -> Payments backend; checkout after deployment -> Checkout platform; empty search -> Catalog and search | `test_scenarios.py::test_routes_to_expected_team_and_history` |
| High severity gets an urgent first action | `test_high_severity_gets_urgent_first_action` |
| Invalid team / fabricated incident ID -> failure and retry | `test_invalid_team_is_rejected_then_corrected`, `test_fabricated_incident_id_is_rejected_then_corrected` |
| Retry limit exhausted -> manual routing (exactly 3 model calls) | `test_retry_limit_exhausted_returns_manual_routing` |
| History match returns a real ID; no match returns `None` | `test_historical_match_returns_existing_incident_id`, `test_no_relevant_match_returns_none` |
| Unrelated symptoms do not call the history tool | `test_unrelated_symptoms_do_not_call_history_tool` |
| Contact details come from the directory, not the model | `test_contact_details_come_from_directory_not_the_model` |
| n8n Code nodes behave like the Python code | `test_workflow.py` |

The mock LLM is deterministic and always produces valid answers, so failure paths are exercised with a
scripted provider that returns deliberately bad answers.

## Limitations and next steps

- Matching is TF-IDF over a small curated vocabulary of synonyms. It is explainable and fine for
  tens of records; it will not catch paraphrases outside that vocabulary. Past a few hundred incidents
  or with free-form reports, embeddings would be the next step.
- Decision validation is rule-based (regex and thresholds). It catches the failure modes listed in the
  brief but cannot judge whether a first action is *sensible* for an unfamiliar incident type.
- Both Google Sheets tools in n8n return the whole tab. That is cheap for this data size; a larger
  sheet would need filtered lookups.
- The severity thresholds are judgment calls, not calibrated against real incident data.
- Retry feedback is plain text; there is no structured-output enforcement at the provider level.
