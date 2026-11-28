# Design decisions

## Two deliverables, one design

The brief asks for an n8n workflow with a JSON export, so the export is the primary deliverable. A
workflow alone is hard to test, so the same pipeline is also implemented in Python. The Code-node
logic is written once as `.js` files; the test suite runs those files under Node.js against the
Python implementation on identical inputs. That is how the two are kept from drifting.

The alternative was Python only. I rejected it because the brief explicitly requires an n8n export
and the Google Sheets tool nodes. The alternative of n8n only was rejected because there would be no
fast, offline way to test the guardrails or to run a reviewer-friendly demo without credentials.

## Technology

- **Python 3.10+ and Pydantic v2.** Pydantic gives the input and output contracts and readable
  validation errors. Nothing else is a runtime dependency; the OpenAI-compatible client uses
  `urllib`, so there is no SDK to pin.
- **Provider-neutral LLM interface.** `LLMProvider.chat(messages, tools)` uses the OpenAI message and
  tool format, which most gateways accept. A deterministic `MockProvider` implements the same
  interface so tests, CI and the demo need no API key.
- **Google Sheets behind a `DataSource` protocol.** `LocalJsonSource` is used by default and in tests;
  `GoogleSheetsSource` (gspread, optional extra) is selected by `DATA_SOURCE=sheets`. The agent and
  tools never know which is in use. Credentials are never read from the repository.
- **pytest, ruff, GitHub Actions.** CI also runs `scripts/build_workflow.py --check` so a stale
  export fails the build.

## One agent, two tools

Routing needs two lookups that depend on each other (which team owns this; has it happened before),
and a decision that uses both. One tool-using agent is enough. A planner/executor split or a
multi-agent design would add model calls without adding information. The incident-history tool is
described as conditional so the agent skips it for clearly unrelated reports, which keeps cost down
and avoids spurious "matches".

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

## Trade-offs

- The n8n agent's Google Sheets tools return the whole tab. Fine at this size; unfiltered at scale.
- The retry loop reuses the conversation, which saves tool calls but grows the prompt slightly per retry.
- Mock mode proves the pipeline and guardrails, not model quality. Real-model behaviour is only
  checked through a fake transport in tests.
- The n8n export is generated from `.js` files rather than hand-edited JSON, so editing a Code node
  in the n8n UI means copying the change back into `workflow/code/`.
