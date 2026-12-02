# incident-triage-agent

A Smart Incident Response Agent for ShopNow's front desk, built as an **n8n workflow**. Given a
plain-language incident report it tells a non-technical agent **which team should handle it** and
**what to do first**. Team names and contacts come only from a Team Directory sheet, and past
incident IDs only from an Incident History sheet, both in Google Sheets.

## Why n8n is the primary implementation

The assignment (Task 2) asks for an n8n workflow with an importable JSON export, an AI Agent node with
two Google Sheets tools, a redaction Code node, output checks with a bounded retry, and a decision
validation step. All of that lives in one file:

**`workflow/shopnow-incident-routing.n8n.json`**

The Code-node bodies are kept as readable files in `workflow/code/*.js`; `scripts/build_workflow.py`
embeds them into the export, and CI fails if the two drift apart.

## Role of the other code in this repository

| Part | Role | Is it the assignment deliverable? |
|---|---|---|
| `workflow/` | The n8n workflow and its Code-node sources | **Yes** |
| `src/incident_triage/` (Python) | Offline reference implementation of the same pipeline with a deterministic mock LLM. It is the test oracle: the n8n Code nodes are compared against it, and routing scenarios that need a model can run without credentials | No |
| `tests/`, `scripts/` | Tests, export generator, offline export validator, controlled retry demo | Supporting |

No Java service is included. The reasoning is in [docs/design-decisions.md](docs/design-decisions.md).

## How the workflow runs

```
Manual Trigger -> Incident Input -> Redact Sensitive Text -> Derive Severity and Urgency
   -> Read Team Directory -> Read Incident History -> Build Agent Prompt -> Classify History Lookup
   -> IF: history required? -> Incident Routing Agent (Team Directory + Incident History tools)
                         -> Incident Routing Agent (No History) (Team Directory tool only)
   -> Output Checks -> Decision Validation -> Final Output
        any failure -> Retry or Manual Routing -> Retry Allowed?
              yes (max 2 retries) -> back to Build Agent Prompt, with the rejection reasons
              no                  -> Final Output (manual-routing message)
```

1. **Input and redaction.** Four fields (`error_summary`, `specific_error`, `users_affected`,
   `minutes_since_start`) are validated; emails, phone numbers, long numbers and token-like strings are
   masked before the agent sees them.
2. **Enrichment.** `severity_hint` and `urgency` are derived (thresholds in
   [docs/design-decisions.md](docs/design-decisions.md)).
3. **History-tool gate and agent.** A deterministic Code node disables the Incident History tool only for clearly unrelated office/facilities/personal reports. Ambiguous and production-related reports retain history access. The workflow routes to one of two configurations of the same logical agent: one with both tools, or one with only Team Directory. Both return the same internal decision contract. The separate `Read Incident History` sheet node remains available to deterministic ID validation and final summary rendering; it is not an AI-agent tool call.
4. **Output Checks (Code).** Exact team name from the directory; incident ID is `None` or exists in the
   history; severity not below the hint; no monitor-only action for high severity.
5. **Decision Validation (Code, rule-based).** Action is concrete and proportionate to severity;
   customer message tone matches urgency; no incident IDs or contacts in customer text.
6. **Bounded retry.** Either failure returns its reasons to the agent. Initial attempt plus two retries,
   then a manual-routing message. `Final Output` exposes `retries_used` and `rejection_log`.
7. **Final Output.** Plain-text summary. Contact and channel are looked up in the directory by exact
   team name; nothing the model wrote is used for contacts.

More: [docs/architecture.md](docs/architecture.md).

## Setup: Google Sheets

**No Google Sheet has been created or connected by this repository.** Create your own:

1. In Google Sheets create a spreadsheet (for example "ShopNow Support Data") with two tabs named
   exactly `Team Directory` and `Incident History`.
2. Import `data/google_sheets/team_directory.csv` into `Team Directory` and
   `data/google_sheets/incident_history.csv` into `Incident History` (File > Import > *Replace current
   sheet*). Row 1 must remain the header.

| Tab | Columns | Notes |
|---|---|---|
| Team Directory | `team_id`, `team`, `owns`, `typical_symptoms_reported`, `on_call_contact`, `escalation_channel`, `catch_all` | `team` is the exact name the agent must return. `team_id` and `catch_all` are additions to the assignment's five columns and are optional. `catch_all` = `TRUE` marks the team for non-production reports and the manual-routing fallback contact |
| Incident History | `incident_id`, `symptoms_reported`, `resolving_team`, `root_cause`, `resolution` | `resolving_team` should equal a `team` value |

The assignment's own two-team sheet works unchanged (covered by tests). The agent and the Code nodes
read whatever is in the sheet; no team names, e-mails or incident IDs are hardcoded in the workflow logic.

## Setup: n8n

Tested against the node definitions of n8n 2.49.x (`n8n-nodes-base` 2.49.8, `@n8n/n8n-nodes-langchain`
2.49.8). Any n8n version that has the AI Agent node, Google Sheets v4.5 and Groq Chat Model v1 should
open it.

1. **Import:** Workflows > *Import from file* > `workflow/shopnow-incident-routing.n8n.json`.
2. **Google credential (manual step, needs your Google consent):** Credentials > *Google Sheets OAuth2
   API*, follow n8n's *Sign in with Google* flow. (Self-hosted n8n additionally needs your own Google Cloud
   OAuth client id/secret with the Google Sheets and Drive APIs enabled.) No password or key goes into this
   repository.
3. **Model credential (free):** create a key at console.groq.com (no payment method; do not upgrade the
   plan), then in n8n Credentials > *Groq API* paste it. The workflow uses Groq's `openai/gpt-oss-120b`
   (see [Model and free-tier limits](#model-and-free-tier-limits)).
4. **Assign them** in `Read Team Directory`, `Read Incident History`, `Team Directory Tool`,
   `Incident History Tool` (Google) and `Groq Chat Model` (Groq). Select your spreadsheet as the
   *Document* in the same four Google nodes; the tab (*Sheet*) is already set by name.
5. **Run:** open `Incident Input`, set the fields, *Execute workflow*. The result is the `summary` field of
   `Final Output`; `retries_used` and `rejection_log` show the guardrail activity.

### Scenarios to run

Set these in `Incident Input`. The *expected* column is what a competent model should produce given the
sample sheet; routing by the model has **not** been observed in n8n (see Verification).

| Scenario | error_summary | users | min | Expected |
|---|---|---|---|---|
| Duplicate payment | Customers are being charged twice for one order after a payment timeout. | 150 | 20 | HIGH, Payments backend, INC-087, urgent escalation |
| Empty search | Customers receive empty search results even when products are available. | 40 | 45 | MEDIUM, Catalog and search, INC-094 |
| Checkout after deploy | Checkout page shows an error after this morning's deployment and customers cannot proceed from the cart. | 300 | 15 | HIGH, Checkout platform, INC-112 |
| Unrelated | The coffee machine on the third floor is out of beans. | 0 | 5 | LOW, Customer support, no history lookup, `None` |

To watch the guardrails act, rename a team in the sheet so the model's answer stops matching, or use the
Python demo below.

## Model and free-tier limits

Selected: **Groq, `openai/gpt-oss-120b`** via n8n's *Groq Chat Model* node. Reasons: a free plan with no
payment method, tool calling support, and an n8n node that needs only an API key. Limits on Groq's free plan
as published at https://console.groq.com/docs/rate-limits (checked 2026-11-29; they change, re-check): 30
requests/min, 1,000 requests/day, **8,000 tokens/min**, 200,000 tokens/day. Free-plan Llama 3.3 70B was retired
on 2026-08-16, so it is not used. Upgrading the plan is the only way to incur cost; nothing here requires it.

Practical consequence: one workflow run (three model calls with the system prompt and both sheet tabs) is
roughly 4-5K tokens, so wait about a minute between runs and expect HTTP 429 if you retry quickly. The
workflow turns a model failure into a retry/manual-routing outcome rather than crashing.
`openai/gpt-oss-20b` has the same limits and is cheaper per call but less reliable at tool use. Gemini's
free tier was not chosen: published limits conflicted and free-tier prompts may be used by Google to improve
its products. Whether gpt-oss-120b drives this workflow's tool calls reliably is **unverified**: no live run
has been made.

## Verification status

Done, and reproducible with the commands in [Tests](#tests):

- The Python reference implementation runs all scenarios with the mock LLM.
- **Export vs real node definitions:** `scripts/validate_n8n_export.js` loads the actual `n8n-nodes-base`
  node classes (If, Set, Code, Manual Trigger, Google Sheets and its Tool variant) and checks every node's
  type, version and parameters, plus all connections. The AI Agent and Groq Chat Model nodes are checked
  only by name and version because their dependency tree could not be installed here.
- **Graph execution:** `tests/test_workflow_graph.py` runs the *exported JSON* through a small offline
  executor: wiring, IF branches, the retry loop, `$runIndex`, `$('Node')` lookups, retry exhaustion and manual
  routing, with sheets and the agent stubbed. This is not n8n.
- Each Code node is also run under Node.js and compared with the Python implementation.

**Not done:**

- The workflow has **not been imported into or executed by a running n8n instance**. Docker was not
  available in the build environment and installing n8n there did not complete.
- No Google spreadsheet was created or connected and no Google OAuth flow was performed.
- No real LLM call was made, from n8n or from Python. The behaviours that depend on the model (which team it
  picks, whether it calls the history tool, whether it respects the output format) are therefore unobserved.
- The OpenAI-compatible client in Python (usable with Groq's endpoint) is unit-tested against a fake transport only.

## Python reference implementation

Needs Python 3.10+; Node.js 18+ for the n8n-related tests.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

incident-triage --file examples/sample-incidents.json --name payment-duplicate-charge --show-log
incident-triage --file examples/sample-incidents.json --name search-empty-results --show-log
incident-triage --file examples/sample-incidents.json --name unrelated-office-issue --show-log
python scripts/demo_retry.py              # stand-in model keeps naming an invalid team -> manual routing
python scripts/demo_retry.py --recover    # corrects itself on the second attempt
```

Exit codes: `0` routed, `2` invalid input/configuration, `3` manual routing required.

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock` (deterministic) or `openai` (any OpenAI-compatible endpoint, e.g. Groq) |
| `LLM_MODEL`, `OPENAI_API_KEY`, `OPENAI_BASE_URL` | `gpt-4o-mini`, empty, OpenAI URL (Groq: `https://api.groq.com/openai/v1`, model `openai/gpt-oss-120b`) | Only for `openai`; the key is read from the environment only |
| `DATA_SOURCE` | `local` | `local` (`data/*.json`) or `sheets` (the same two tabs as above) |
| `GOOGLE_SHEET_ID`, `GOOGLE_SERVICE_ACCOUNT_FILE` | empty | For `sheets` (`pip install -e ".[sheets]"`). Keep any key file outside the repo; empty key file uses gspread's browser OAuth |

Troubleshooting (Sheets): `WorksheetNotFound` means a tab name differs; 403 means the sheet is not shared
with the service account or the Sheets/Drive API is off; `Incident History references unknown teams` means
a `resolving_team` does not match a `team` exactly. In n8n, repeated `UNKNOWN_TEAM` rejections usually mean
the Team Directory tool is not connected to the right tab.

## Tests

```bash
pytest                                   # 212 tests
ruff check . && ruff format --check .
python scripts/build_workflow.py --check # export matches workflow/code
```

Optional offline validation against the real node definitions:

```bash
npm install n8n-workflow@2.49.6 lodash   # plus any modules Node reports as missing
npm pack n8n-nodes-base@2.49.8 && tar xzf n8n-nodes-base-2.49.8.tgz
N8N_NODES_BASE=$PWD/package node scripts/validate_n8n_export.js
```

| Required scenario | Where |
|---|---|
| Duplicate payment, checkout after deployment, empty search route to the right team | `test_scenarios.py` (mock LLM) |
| High severity -> urgent action | `test_scenarios.py`, `test_checks.py`, `test_workflow_graph.py` |
| Invalid team, fabricated incident ID -> rejection and retry | `test_scenarios.py` and, through the export, `test_workflow_graph.py` |
| Failed validation then successful retry | both files |
| Retry exhaustion -> manual routing after exactly 3 attempts | both files |
| History match returns a real ID; no match returns `None` | `test_scenarios.py` (Python), `test_workflow_graph.py` (rendering) |
| Unrelated report does not call the history tool | `test_workflow_graph.py` verifies routing to the no-history agent; `test_scenarios.py` covers the Python mock |
| Contact details come from the directory, forged ones ignored | both files |

## Limitations and manual steps still required

- Everything under "Not done" above; live execution needs your Google consent and a free Groq key.
- The deterministic history gate uses conservative office/facilities/personal indicators. Ambiguous reports keep history access. Expand the indicator set only when a new clearly unrelated category is required; avoid broad keyword exclusions that could hide production incidents.
- The separate `Read Incident History` node still reads the sheet for deterministic incident-ID validation and final historical-detail rendering. The gate controls whether the AI Agent has the history tool, not this validation read.
- History matching in the agent is whatever the model does with the sheet rows. The Python reference
  uses TF-IDF over a small synonym table, which is good for tens of records, not thousands.
- Both sheet tools return the whole tab. Fine here; a large sheet would need filtered lookups.
- Severity thresholds are judgment calls, not calibrated on real data.
- Decision validation is rule-based; it cannot judge whether a first action is sensible for an unfamiliar
  kind of incident.
