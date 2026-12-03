# Design decisions

## n8n is the product; Python is the test oracle

The brief asks for an n8n workflow with a JSON export, so the export is the deliverable and all
runtime logic that matters (redaction, enrichment, output checks, decision validation, retry bound,
final formatting) lives in its Code nodes. Those are written once as `.js` files in `workflow/code/`
and embedded by `scripts/build_workflow.py`.

The Python package is kept for one reason: it is the only way to exercise the pipeline, including
model-dependent routing scenarios, with no n8n instance, Google account or API key. It is a
reference implementation, not an alternative product. Its value depends on it not drifting, so the
suite runs every Code node under Node.js and compares results with Python on the same inputs
(`tests/test_workflow.py`), and runs the exported graph itself through an offline executor
(`tests/test_workflow_graph.py`). If the Python side stopped earning its keep, the right move would be
to delete it and keep the JS-level tests, not to grow it.

## Java / Spring Boot / Quarkus: evaluated, not introduced

A Java 21 service would have to take over a responsibility that n8n does not already cover. Going
through the pipeline:

| Responsibility | Where it is now | Would Java help? |
|---|---|---|
| Intake validation, redaction, enrichment | ~60 lines of JS in Code nodes | No: moving it behind an HTTP call adds a network hop and a second runtime for no capability gain |
| Team/history lookup | Google Sheets nodes, as the brief requires | No: the brief asks for Sheets tools in n8n |
| Guardrails and decision validation | Code nodes, mirrored and tested against Python | A Java copy would be a third implementation of the same rules |
| LLM calls | n8n AI Agent node | No |

The one place a service genuinely adds value is when there is a requirement n8n handles badly:
a shared, typed validation API used by several callers, or heavy data processing. Nothing in this
assignment needs that. Adding a Spring Boot or Quarkus service would also mean the demo needs a JVM
or Docker, a REST contract to explain, and more surface to keep consistent, in a short assignment
video. So no Java was added. If this were to become a real service, the natural split is a Spring
Boot (or Quarkus) validation service that n8n calls from one HTTP Request node, replacing the two
validation Code nodes and the Python reference at once, rather than living alongside them.

## Technology

- **Python 3.10+ and Pydantic v2.** Pydantic gives the input and output contracts and readable
  validation errors. Nothing else is a runtime dependency; the OpenAI-compatible client uses
  `urllib`, so there is no SDK to pin.
- **Provider-neutral LLM interface.** `LLMProvider.chat(messages, tools)` uses the OpenAI message and
  tool format, which most gateways accept. A deterministic `MockProvider` implements the same
  interface so tests, CI and the demo need no API key.
- **Google Sheets behind a `DataSource` protocol.** `LocalJsonSource` is used by default and in tests;
  `GoogleSheetsSource` (gspread, optional extra) is selected by `DATA_SOURCE=sheets`. The agent and
  tools never know which is in use. The shared spreadsheet ID is non-secret configuration; OAuth
  tokens and service-account private keys are never read from or stored in the repository. The n8n
  export uses the spreadsheet ID but leaves Google credential references as placeholders.
- **pytest, ruff, GitHub Actions.** CI also runs `scripts/build_workflow.py --check` so a stale
  export fails the build.

## One logical agent, conditionally available history tool

Routing needs two lookups that depend on each other (which team owns this; has it happened before),
and a decision that uses both. One logical tool-using agent is enough; a planner/executor split or a
multi-agent design would add model calls without adding information. n8n wires tools statically, so the
export contains two mutually exclusive configurations of the same agent: the production/ambiguous
configuration has Team Directory and Incident History; the clearly-unrelated configuration has only
Team Directory. A deterministic pre-agent Code node disables history access only for explicit
office/facilities/personal indicators, unless production-related terms are also present. Ambiguous
reports retain history access. This enforces the assignment's no-history-tool success case in the
workflow graph instead of relying only on a system-prompt instruction.

The separate `Read Incident History` Google Sheets node remains on the main path because the
post-agent Code nodes independently validate any returned incident ID and render the matched
incident's root cause/resolution. That sheet read is distinct from exposing the Incident History
Tool to the agent; the deterministic gate controls the latter.

## Model choice: Groq Chat Model

The n8n workflow uses Groq's `openai/gpt-oss-120b` through the native Groq Chat Model node. The model
supports the tool-using agent design used here. Provider pricing, model availability, rate limits and
quotas can change, so deployment decisions must be based on the current [Groq model catalogue](https://console.groq.com/docs/models)
and [rate-limit documentation](https://console.groq.com/docs/rate-limits), not a quota figure frozen in
source control. The prompt is kept focused, incident text is redacted before model invocation, and
validation is implemented in code rather than a second model call. The model is configured in one
node, so changing providers does not require changing the routing and validation logic.

The project spreadsheet ID is documented as non-secret configuration. The Groq API key is a secret:
it belongs in the n8n credential store (or a local environment/secret manager for the Python reference),
never in source code, workflow exports, README files, screenshots, pull requests or Git history. The
Python reference uses its OpenAI-compatible adapter with the Groq base URL; this is why its environment
variable is named `OPENAI_API_KEY` even when the supplied value is a Groq key.

## Why deterministic guardrails

Every check in the brief is decidable from the text and the authoritative data: exact team name,
existence of an incident id, a severity floor, a monitor-only phrase. Doing this in code makes the
result reproducible and testable, costs no extra model call, and cannot be talked out of by a prompt.
The model is the part that is allowed to be wrong; the checks are what make that safe.

Contact details are not a field in the model's output schema. After validation the pipeline
looks the team up in the directory by exact name and copies the contact from there. A model that
invents or alters a contact has no effect on the output.

## Why decision validation is rule-based

The brief allows either another LLM call or simple logic. The criteria here are proportionality of
action to severity, tone versus urgency, and concreteness. Each can be expressed as a small set of
checks (escalation verb plus urgency word for high severity, apology plus priority wording, no
alarmist wording for low/medium, action names the team/contact/channel, no incident ids or contacts
in customer text). A second model would add latency and non-determinism. The cost is that rules
cannot judge whether an action is *sensible* for a type of incident they have not seen; that is
listed as a limitation.

The validator never rewrites. A failure is returned to the agent through the same retry loop as the
output checks, so every change is the model's own, visible in the log.

## Severity and urgency thresholds

`severity_hint` is derived, not guessed:

| Rule | Reason |
|---|---|
| 100+ customers affected -> high; 10-99 -> medium; fewer -> low | Order-of-magnitude bands a front desk can estimate; 100 is a plausible "many customers" line for a mid-size shop |
| +1 level if the text mentions charges, payment, checkout, refund, outage, security | Money and checkout failures cost more per affected user |
| +1 level if unresolved for 60+ minutes | Time without a fix raises impact; capped at high |
| urgency: under 15 min `new`, under 120 `ongoing`, otherwise `prolonged` | 15 minutes is a typical alerting window; 2 hours is where an incident usually warrants a bridge call |

These are judgment calls and are not calibrated against real data. If a reporter supplies a
severity (Python CLI `--severity`), that value is used and the source is logged as `provided`.

## Historical matching

TF-IDF cosine similarity over lower-cased, stop-word-filtered tokens with a small synonym table
("twice"/"double" -> `duplicate`, "empty"/"nothing" -> `none`, and so on). Generic fault words
("error", "broken", "issue") are dropped because they matched unrelated reports (a broken coffee
machine looked like a shop fault). A match needs a score of at least 0.30; on the sample data
genuine matches score 0.51 or more and the nearest non-matches 0.28 or less. Every result includes
the shared terms so a score can be explained.

Embeddings or a vector database were not used: with a handful of rows they add a service and an
API dependency, and the matches would be harder to explain.

## Team data choices

The brief's two sample teams (`Payments backend`, `Catalog and search`) and two incidents (`INC-087`,
`INC-101`) are kept verbatim. Three teams (Checkout platform, Order management, Customer support)
and four incidents were added so the required scenarios are distinguishable:
checkout-after-deployment must not collapse into the payment team. `Customer support` is flagged
`catch_all` and receives reports that are not production faults.

## Validating the export without a running n8n

A full n8n install did not complete in the build environment and Docker was unavailable. Two checks
stand in for an import, and neither claims to be one:

- `scripts/validate_n8n_export.js` instantiates the real node classes from `n8n-nodes-base` and runs
  n8n's own parameter resolution and issue detection over each node, and checks connections. It proved
  its worth as a negative test: a corrupted copy (bad version, unknown type, dangling connection) is
  rejected with specific messages.
- `tests/js/simulate_workflow.js` executes the export's graph for the node types it uses. It exists
  because the riskiest part of the workflow is the retry loop (`$runIndex`, `$('Node')` lookups, IF
  branches), which unit tests of individual Code nodes cannot cover. It reimplements only the minimum
  semantics, so a pass here is evidence about the wiring, not a guarantee about n8n.

## Retry visibility in n8n

`Retry or Manual Routing` appends one line per rejection to `rejection_log`, carried through
`Build Agent Prompt` into `Final Output`, together with `retries_used`. This satisfies the requirement
that retry count and rejection reasons are visible in execution data without adding a logging service.

## Trade-offs

- The n8n agent's Google Sheets tools return the whole tab. Fine at this size; unfiltered at scale.
- The retry loop reuses the conversation, which saves tool calls but grows the prompt slightly per retry.
- Mock mode proves the pipeline and guardrails, not model quality. Real-model behaviour is only
  checked through a fake transport in tests.
- The n8n export is generated from `.js` files rather than hand-edited JSON, so editing a Code node
  in the n8n UI means copying the change back into `workflow/code/`.
