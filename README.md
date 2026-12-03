# ShopNow Incident Triage Agent

A workflow-driven incident triage application for ShopNow's front desk. It accepts a short incident report and produces a human-readable recommendation: the owning team, the first action to take, relevant incident history (when appropriate), and a customer-facing update.

The primary deliverable is an **importable n8n workflow**. A small Python implementation provides an offline reference path for development and automated testing; it is not a second production service.

## Assignment requirement reference

This repository implements both assignments from the *NAGP Agentic-AI Assignment | Band 3.2+* brief. Task 1 (Sunrise Hostel Concierge) is isolated under `task-1-hostel-concierge/`; Task 2 (Smart Incident Response Agent) remains the primary root-level n8n project. The two implementations have separate dependencies, data, documentation and test commands.

The root-level implementation is organized around the Task 2 requirements:

- Manual incident intake using the specified incident fields.
- Redaction of email addresses, phone numbers and long number/token-like strings before model processing.
- Derived severity and urgency context.
- An n8n AI Agent using Team Directory and Incident History Google Sheets tools.
- Output checks, a maximum of two retries, and manual-routing fallback.
- Decision validation and a concise human-readable final summary.
- An importable n8n workflow export and a short workflow demonstration.

The assignment brief is the source of the project's functional requirements and acceptance criteria.

## Task 1 — Sunrise Hostel Concierge\n\nTask 1 is a separate multi-agent demo with an orchestrator, Booking and Kitchen specialists, four MCP tools, disjoint specialist tool allow-lists, code-enforced approval for check-in/checkout/orders, trusted guest context, mock JSON datasets and a browser UI. See [Task 1 README](task-1-hostel-concierge/README.md) for setup, reference prompts and design notes. Run it independently from that folder; it does not share the Task 2 Python environment.\n\n## 1. Project at a glance

| Area | Implementation |
|---|---|
| Workflow orchestration | n8n workflow, exported as JSON |
| Agent runtime | n8n AI Agent node using the Groq Chat Model node |
| Model | `openai/gpt-oss-120b` through Groq's API |
| Agent tools | Google Sheets tools for Team Directory and Incident History |
| Operational rules | JavaScript Code nodes in the workflow |
| Reference/test implementation | Python 3.10+, Pydantic v2 |
| Automated checks | pytest, Ruff, Node.js parity/graph tests and GitHub Actions |
| Persistent operational data | Two tabs in a Google spreadsheet |

**Useful project links**

| Resource | Link | Purpose |
|---|---|---|
| GitHub repository | [incident-triage-agent](https://github.com/aranimondal/incident-triage-agent) | Source code, issues and project history |
| Live n8n workspace | [ShopNow incident assistant](https://aranimondal.app.n8n.cloud/assistant) | Hosted workflow workspace |
| Operational Google spreadsheet | [ShopNow incident-routing data](https://docs.google.com/spreadsheets/d/157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ/edit?gid=0#gid=0) | Team Directory and Incident History data |
| Workflow export | [`workflow/shopnow-incident-routing.n8n.json`](workflow/shopnow-incident-routing.n8n.json) | Importable n8n workflow JSON |
| Architecture documentation | [`docs/architecture.md`](docs/architecture.md) | Components, data flow and failure handling |
| Design decisions | [`docs/design-decisions.md`](docs/design-decisions.md) | Architecture rationale, alternatives and trade-offs |
| Groq API keys | [Groq Console](https://console.groq.com/keys) | Create and manage the model API key |
| Groq API setup | [Quickstart](https://console.groq.com/docs/quickstart) · [Security onboarding](https://console.groq.com/docs/production-readiness/security-onboarding) | Provider setup and credential security |

Spreadsheet ID: `157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ`. This is configuration metadata, not an authentication secret.

The links above identify the intended project environment; they are not credentials. The spreadsheet ID is configuration metadata, not an authentication secret. The exported workflow retains placeholders for n8n credential identifiers, so importing it does not automatically authenticate to Google or Groq. The Groq API key must be created by the operator and entered only in n8n's encrypted credential store.

## 2. Runtime architecture

The design keeps probabilistic reasoning in the agent and makes the acceptance criteria deterministic. The model proposes a decision; workflow code validates that proposal against the input and authoritative sheet data before a recommendation is shown.

```mermaid
flowchart TD
    A[Manual trigger and incident input] --> B[Redact sensitive text]
    B --> C[Derive severity and urgency]
    C --> D[Read Team Directory]
    D --> E[Read Incident History]
    E --> F[Build agent prompt]
    F --> G[Deterministic history-access gate]
    G --> H{History tool allowed?}
    H -->|Yes: production or ambiguous| I[Agent: Directory + History tools]
    H -->|No: clearly unrelated| J[Agent: Directory tool only]
    I --> K[Output checks]
    J --> K
    K -->|Pass| L[Decision validation]
    K -->|Fail| M[Retry controller]
    L -->|Pass| N[Final summary]
    L -->|Fail| M
    M -->|Attempts remain| F
    M -->|Retry budget exhausted| O[Manual-routing outcome]
```

### Workflow stages

| Stage | Responsibility | Enforcement |
|---|---|---|
| Intake | Collect `error_summary`, `specific_error`, `users_affected` and `minutes_since_start` | Input validation and redaction |
| Enrichment | Derive `severity_hint` and urgency from impact, keywords and elapsed time | Deterministic Code node |
| Data read | Load the team and incident rows used by the workflow | Google Sheets nodes |
| History access gate | Decide whether the agent is allowed to invoke the Incident History tool | Deterministic Code node and IF branch |
| Agent reasoning | Select one team, interpret prior incidents where available, and draft the first action/customer message | AI Agent with explicitly connected tools |
| Output checks | Check team membership, incident ID validity, severity floor and high-severity action constraints | Deterministic Code node |
| Decision validation | Check action specificity/proportionality, customer-message tone and internal-detail leakage | Deterministic Code node |
| Retry controller | Return validation reasons to the agent, within a fixed attempt budget | Deterministic Code node and IF branch |
| Final formatting | Render a plain-text front-desk summary and authoritative contact details | Deterministic Code node |

The workflow is intentionally a single logical agent rather than a multi-agent system. A planner/executor split would add model calls and orchestration without introducing another independent source of information for this scope.

### Conditional tool exposure

n8n connects tools to agent nodes statically. The export therefore contains two configurations of the same logical agent:

- **History-enabled configuration:** Team Directory and Incident History tools are connected. Production-related and ambiguous reports use this configuration.
- **No-history configuration:** only Team Directory is connected. The gate sends clearly unrelated office, facilities or personal reports here.

This is a workflow-level access restriction, not just an instruction in the system prompt. The gate is conservative: if a report is ambiguous, or it contains a production signal, the history tool remains available.

**Important distinction:** the separate `Read Incident History` Google Sheets node still reads the history tab on the main workflow path. That read supports deterministic incident-ID validation and final summary rendering. The gate controls whether the AI Agent can invoke the Incident History *tool*; it does not suppress the workflow's independent validation read.

## 3. Data model and authoritative sources

The agent must not invent teams, contacts or incident identifiers. The Google spreadsheet is the operational source of truth.

### Team Directory tab

Required headers:

| Column | Meaning |
|---|---|
| `team` | Canonical team name; exact value expected in the agent decision |
| `owns` | Systems or business areas owned by the team |
| `typical_symptoms_reported` | Symptoms commonly handled by the team |
| `on_call_contact` | Operational contact used in the final summary |
| `escalation_channel` | Team escalation channel |

The repository's sample dataset also includes `team_id` and `catch_all`. These support stable identifiers and a fallback team for unrelated or manually routed cases. `catch_all=TRUE` identifies the fallback row.

### Incident History tab

Required headers:

| Column | Meaning |
|---|---|
| `incident_id` | Canonical historical incident identifier |
| `symptoms_reported` | Symptoms recorded for the incident |
| `resolving_team` | Team that resolved it; should match a Team Directory `team` value |
| `root_cause` | Recorded cause |
| `resolution` | Recorded fix or resolution |

The two tabs must use the names shown above, including spaces and capitalization. Keep the first row as the header row. A history record's `resolving_team` should match a current team name exactly.

### Trust boundaries

- Team names and contacts are sourced from Team Directory; contacts in model output are not authoritative.
- An incident ID is accepted only if it exists in the loaded Incident History rows.
- The model cannot lower the derived severity hint.
- The customer-facing message must not expose internal incident IDs, email addresses or escalation-channel identifiers.
- The history tool is not exposed to the no-history agent configuration.
- The Python HTTP client reports provider HTTP status/type rather than echoing response bodies, which may contain request details.

These checks reduce the impact of hallucinated or malformed model output. They do not establish that the model's underlying team selection or operational judgement is always correct; a human remains responsible for real incident handling.

## 4. Decision contract and guardrails

The agent is expected to return one JSON decision object with these fields:

| Field | Contract |
|---|---|
| `incident_summary` | Concise description of the incident |
| `severity` | `low`, `medium` or `high`; not below the derived hint |
| `severity_justification` | Explanation of the assigned severity |
| `primary_team` | One exact team name from Team Directory |
| `first_action` | A concrete first operational step |
| `matched_incident_id` | `None` or an ID present in Incident History |
| `historical_learning` | Relevant cause/fix learning, or null |
| `customer_message` | Plain-language response without internal identifiers or contacts |
| `confidence` | `low`, `medium` or `high` |

The workflow applies two independent validation layers:

1. **Output checks:** schema/required fields, exact team membership, incident-ID existence, severity floor and the prohibition on monitor-only action for high severity.
2. **Decision validation:** concrete action, routing to the team/contact/channel for medium/high severity, urgent escalation for high severity, severity-appropriate customer tone, and no internal identifiers in customer text. When a historical ID is selected, the decision must state what the matched incident teaches.

The validators report violations; they do not silently rewrite the agent's answer. Rejection reasons are fed back to the agent so the next attempt can correct its own output.

### Retry and fallback semantics

The workflow allows **three total agent attempts**: the initial attempt plus at most two retries. Both validation layers consume the same retry budget. On a retry, the rejection reasons are added to the prompt and the flow passes through the history-access gate again. The final node exposes `retries_used` and `rejection_log`.

After the third rejected attempt, the workflow returns a manual-routing outcome. It does not continue retrying indefinitely. For high-severity cases, the fallback message explicitly says not to wait and uses the catch-all contact from the directory when one is configured.

## 5. Repository layout

| Path | Purpose |
|---|---|
| `workflow/shopnow-incident-routing.n8n.json` | Importable n8n workflow; generated artifact |
| `workflow/code/*.js` | Reviewable source for the workflow's Code nodes |
| `scripts/build_workflow.py` | Embeds Code-node source into the workflow export |
| `scripts/check_workflow.py` | Compares parsed workflow JSON with the generator output |
| `scripts/validate_n8n_export.js` | Optional validation against installed n8n node definitions |
| `src/incident_triage/` | Python reference pipeline, agent abstraction, tools and validators |
| `tests/` | Python tests and offline JavaScript/workflow graph tests |
| `tests/js/` | Node.js runners and exported-graph simulator |
| `data/google_sheets/` | CSV templates for the two spreadsheet tabs |
| `data/` | Local JSON datasets used by the Python reference implementation |
| `examples/` | Sample incident inputs |
| `docs/architecture.md` | Detailed component and data-flow notes |
| `docs/design-decisions.md` | Architectural rationale, rejected alternatives and trade-offs |

### Why the Python package exists

The Python package is not the n8n runtime and does not replace the workflow. It provides a repeatable offline execution path with a deterministic mock provider, making it possible to test routing scenarios, validation and retry behavior without n8n, Google OAuth or a live model call. The JavaScript Code-node logic is separately run and compared with the Python implementation by the test suite.

## 6. Deployment and configuration

### Prerequisites

- An n8n instance with compatible AI Agent, Google Sheets and Groq Chat Model nodes.
- A Google account with access to the operational spreadsheet.
- A Groq API key configured as an n8n credential.
- For the Python reference path: Python 3.10 or newer; Node.js 18 or newer for the n8n-related tests.

The workflow was authored against the node definitions documented in the repository's architecture notes. Confirm node compatibility in the target n8n instance before importing into a production workspace.

### Configure n8n

**Google Sheets**

1. Open the [ShopNow operational spreadsheet](https://docs.google.com/spreadsheets/d/157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ/edit?gid=0#gid=0). Its spreadsheet ID is `157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ`.
2. Confirm that it contains the two exact tab names: `Team Directory` and `Incident History`. Keep the required header rows and column names from Section 3.
3. In n8n, create a **Google Sheets OAuth2** credential and complete Google's consent flow using an account that has access to this spreadsheet.
4. Import `workflow/shopnow-incident-routing.n8n.json`. The export references the Google Sheets OAuth2 and Groq credentials configured in the project's n8n workspace. In that same workspace, n8n can resolve those saved credential references. If importing into a different n8n instance, create or select the corresponding Google Sheets and Groq credentials in that instance and reassign them to the nodes; credential IDs are instance-specific and are not portable. Set the spreadsheet document and matching tab in each Google Sheets node as needed.

**Groq model access**

1. Open [Groq Console → API Keys](https://console.groq.com/keys), select the appropriate Groq project, and create a dedicated key for this n8n integration. See the [Groq quickstart](https://console.groq.com/docs/quickstart).
2. In n8n, create a **Groq API** credential and paste the newly generated key into the credential form. Do not paste it into the workflow JSON, README, source files, GitHub issues/PRs, screenshots or commit messages. Do not reuse a personal or production key for a public portfolio/demo repository.
3. In `Groq Chat Model`, select that credential. The workflow model is `openai/gpt-oss-120b`; temperature is zero and the output-token limit is 1,024 in the export.
4. Keep the key in n8n's credential store. If it has already been exposed in chat, logs, screenshots or a repository, revoke it in the Groq Console and create a replacement before use.

**Run a smoke test**

1. Open `Incident Input`, enter a test report and execute the workflow manually.
2. Confirm the final summary, selected team/contact, history behavior, validation outcome and retry metadata in the execution view.
3. Verify both Google tabs are read successfully and the Groq model call succeeds. An imported workflow's visible links do not prove that credentials or document selections are configured.

The spreadsheet ID and n8n credential IDs are configuration identifiers, not authentication secrets. OAuth tokens, service-account private keys and Groq API keys are secrets and must never be committed. Credential IDs are specific to this n8n workspace; use the UI to map credentials when importing into another instance.

### Configure the Python reference implementation

Create an isolated environment and install the development dependencies:

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell
# .venv\\Scripts\\Activate.ps1

pip install -e ".[dev]"
```

Run the local mock scenarios:

```bash
incident-triage --file examples/sample-incidents.json --name payment-duplicate-charge --show-log
incident-triage --file examples/sample-incidents.json --name search-empty-results --show-log
incident-triage --file examples/sample-incidents.json --name unrelated-office-issue --show-log

python scripts/demo_retry.py
python scripts/demo_retry.py --recover
```

The default configuration is offline: `LLM_PROVIDER=mock` and `DATA_SOURCE=local`. For Groq in the Python reference path, set `LLM_PROVIDER=openai`, `LLM_MODEL=openai/gpt-oss-120b`, `OPENAI_BASE_URL=https://api.groq.com/openai/v1` and `OPENAI_API_KEY` to a locally supplied Groq key. This project uses the generic OpenAI-compatible adapter; `OPENAI_API_KEY` is the adapter's environment-variable name, even when its value is a Groq key. Never commit that value. For Google Sheets, install the optional extra with `pip install -e ".[sheets]"`, set `DATA_SOURCE=sheets` and `GOOGLE_SHEET_ID=157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ`, then configure either a service-account file path outside the repository or the interactive OAuth flow.

| Variable | Default | Used for |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock` for offline deterministic tests; `openai` for the OpenAI-compatible provider |
| `LLM_MODEL` | `gpt-4o-mini` | Model identifier sent to the configured endpoint |
| `OPENAI_API_KEY` | Empty | API credential for the Python OpenAI-compatible provider; read from environment only |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | API base URL; Groq-compatible endpoint: `https://api.groq.com/openai/v1` |
| `DATA_SOURCE` | `local` | `local` JSON files or `sheets` |
| `INCIDENT_TRIAGE_DATA_DIR` | Repository `data/` | Optional directory containing local JSON data |
| `GOOGLE_SHEET_ID` | Empty | Spreadsheet ID when `DATA_SOURCE=sheets`; project value: `157MdRHxYE6JXmcBi0ru1n5HF4C1ugwAXlUzfu229LIQ` |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | Empty | Optional service-account key file path outside the repository; empty selects interactive OAuth |

Never commit API keys, OAuth tokens, service-account JSON files, or local `.env` files. Do not paste secrets into workflow JSON, README examples, issues or pull requests. Use n8n's credential store for the deployed workflow.

## 7. Example test scenarios

The repository includes sample datasets and input scenarios. The following are useful manual acceptance checks against the n8n workflow:

| Scenario | Example report | Expected behavior to verify |
|---|---|---|
| Duplicate payment | Customers are being charged twice for one order after a payment timeout. | High severity; Payments backend should be considered; urgent escalation; history tool available |
| Empty search | Customers receive empty search results even when products are available. | Team selected from the directory; relevant historical record when the agent finds one |
| Checkout after deployment | Checkout shows an error after a deployment and customers cannot proceed from the cart. | High severity; Checkout platform should be considered; history tool available |
| Unrelated facilities issue | The coffee machine on the third floor is out of beans. | Clearly unrelated gate; no-history agent configuration; catch-all routing; no matched incident ID |

These are acceptance expectations, not claims that a live model has already produced those exact answers. Model-dependent team selection, tool calls and output quality require a live execution to observe.

## 8. Verification and evidence

The repository distinguishes static/unit/offline verification from live integration verification.

### Automated checks

Run locally:

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
python scripts/check_workflow.py
pytest
```

The CI workflow runs the same checks on Python 3.10 and 3.12, with Node.js 20 available for JavaScript-based tests.

| Check | What it establishes | What it does not establish |
|---|---|---|
| pytest | Python modules, reference pipeline, guardrails, scenarios and source behavior | Live n8n or real model quality |
| Ruff | Python lint and formatting compliance | Runtime integration correctness |
| `scripts/check_workflow.py` | Parsed exported JSON matches the current generator output | That n8n accepts or executes the export |
| Code-node parity tests | JavaScript Code-node behavior is compared with the Python reference for covered cases | Equivalence for untested inputs |
| Offline graph simulation | Exported graph wiring, IF branches, retry behavior and manual fallback for simulated node semantics | A real execution by n8n |
| Optional n8n node validation | Workflow node types, versions, parameters and connections against installed node definitions | Credential validity, account access or live execution |

The exact current test count should be taken from the latest CI run rather than hardcoded here.

### Manual integration checks still required

A successful offline suite is not proof of a production-ready integration. Before relying on this workflow operationally, perform and record:

- Import into the target n8n instance and resolve any version or node-parameter warnings.
- Verify Google OAuth and read access to both spreadsheet tabs.
- Verify the Groq credential and model access.
- Run at least one production-related incident and one clearly unrelated report; inspect which agent node executed and which tools were available.
- Exercise one deliberate validation failure to confirm the retry loop and manual-routing branch.
- Confirm the final contact and escalation channel match the live Team Directory.

The repository's existing verification notes state that live n8n execution, Google OAuth and a real LLM call have not been covered by the offline test suite. Do not represent them as passed until they are actually run.

## 9. Operational limits and known trade-offs

- **Model behavior:** deterministic checks constrain the output but do not prove the model will choose the right team or sensible action for every incident. Human review remains necessary.
- **History access classification:** the gate uses explicit office/facilities/personal indicators and production signals. Ambiguous cases retain access, favoring recall over suppressing relevant history.
- **History matching:** the agent's n8n tool behavior depends on the model. The Python reference uses TF-IDF and a small synonym table, which is suitable for the small sample dataset but not a large incident corpus.
- **Sheet scale:** the current sheet nodes return complete tabs. For materially larger datasets, introduce filtered lookup/query behavior and evaluate pagination and latency.
- **Severity thresholds:** thresholds are heuristic and have not been calibrated against a production incident dataset.
- **Rule-based decision validation:** it checks concrete patterns and leakage, not deep domain correctness for unfamiliar failure modes.
- **Provider limits:** Groq model availability, rate limits, quotas and free-tier terms can change. Check the current Groq console and documentation before planning throughput; do not rely on quota figures copied into this README.
- **Operational resilience:** this is a manually triggered workflow. Scheduling, alert ingestion, persistent audit storage, deduplication, SLA management and on-call paging integration are outside the current implementation.
- **Data governance:** the workflow redacts common email/phone/long-number/token-like patterns, but that is not a comprehensive DLP system. Review what incident text may be sent to the selected model provider and apply the organization's data-handling policy.

## 10. Troubleshooting

| Symptom | Likely cause / next check |
|---|---|
| `WorksheetNotFound` in Python | Tab name does not exactly match `Team Directory` or `Incident History` |
| Google Sheets 403 | Spreadsheet not shared with the authenticated principal, or required Google API access is not enabled |
| History row references unknown team | `resolving_team` does not exactly match a current Team Directory `team` value |
| `UNKNOWN_TEAM` rejection in n8n | Check the Team Directory tool connection, selected spreadsheet and exact team values |
| `UNKNOWN_INCIDENT_ID` rejection | Agent returned an ID not present in the data loaded by the workflow |
| Repeated retries | Inspect `rejection_log` and the output of both validation nodes; confirm the sheet rows and agent tool connections |
| Model authentication or rate-limit error | Verify the n8n Groq credential, model availability and current provider limits |
| Export parity check fails | Run `python scripts/build_workflow.py` after changing a file in `workflow/code/`, then rerun `python scripts/check_workflow.py` |

## 11. Editing and contribution workflow

The n8n JSON export is generated from the JavaScript sources. Make Code-node changes in `workflow/code/`, not only in the n8n editor, so the change remains reviewable and reproducible.

1. Update the relevant `workflow/code/*.js` file.
2. Regenerate the export with `python scripts/build_workflow.py`.
3. Run the Python tests, Ruff checks, workflow parity check and Node.js tests.
4. Update the architecture notes or this README when behavior, data contracts, setup or limitations change.
5. Review the exported JSON diff to confirm only the intended node code or graph structure changed.

If a node is edited in the n8n UI, copy the intended Code-node change back into its source file and regenerate the JSON export before committing.

## 12. Further design documentation

- [Architecture](docs/architecture.md) — component responsibilities, data flow, failure handling and retry design.
- [Design decisions](docs/design-decisions.md) — rationale for the single-agent approach, deterministic guardrails, technology choices and known trade-offs.
