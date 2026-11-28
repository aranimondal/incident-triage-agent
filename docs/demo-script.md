# Demo plan (3-5 minutes)

Everything below is run live; nothing is pre-recorded. The commands use the deterministic mock
provider, so the output is reproducible without credentials. To show a real model, export
`LLM_PROVIDER=openai` and `OPENAI_API_KEY` first (that path is not covered by the tests).

Setup once, before recording:

```bash
pip install -e ".[dev]"
```

## Demo 1: payment incident (about 1.5 min)

```bash
incident-triage --file examples/sample-incidents.json --name payment-duplicate-charge --show-log
```

Say: "A front-desk agent reports that customers are charged twice after a payment timeout, high
severity, 150 customers. Intake accepts it and redacts anything sensitive. In the log you can see the
agent call the Team Directory tool, then the Incident History tool, because this may have happened
before. It matches INC-087, which Payments backend resolved by fixing duplicate-request handling and
refunding affected customers. So the recommendation is Payments backend. The contact and channel come
from the directory, not from the model. The first action is an immediate escalation that mentions the
INC-087 fix, so the front desk asks the team to confirm refunds. Both validation stages passed on the
first attempt, and the customer message apologises and says it is a priority."

Point at: the two `tool_call` lines, `output_checks: passed`, `decision_validation: passed`, `INC-087`,
`payments-oncall@shopnow.example`.

## Demo 2: search incident (about 1.5 min)

```bash
incident-triage --file examples/sample-incidents.json --name search-empty-results --show-log
```

Say: "Different symptoms: search returns nothing even though products are in stock, medium severity.
The agent picks Catalog and search and matches INC-094, a stale search index. The action is a ticket
and an email rather than a page, and the customer message is calmer. Same code, but a different team,
contact, action and tone."

Optional contrast, an unrelated report where the history tool is not called:

```bash
incident-triage --file examples/sample-incidents.json --name unrelated-office-issue --show-log
```

Say: "The directory finds no production owner, so the agent never calls the history tool and the
report goes to the catch-all team."

## Guardrail failure and bounded retry (about 1 min)

Controlled demo (real pipeline and guardrails, stand-in model that keeps naming a team that does not
exist):

```bash
python scripts/demo_retry.py              # never corrects itself -> manual routing
python scripts/demo_retry.py --recover    # corrects itself on the second attempt
```

Say: "The model answers 'Billing Wizards', which is not in the directory. The output check rejects it
and sends the reason back. After the initial attempt and two retries, exactly three model calls, it
stops and tells the front desk to route manually. With `--recover` the second answer passes."

The same behaviour as automated tests:

```bash
pytest tests/test_scenarios.py -v -k "invalid_team or fabricated or retry_limit"
```

## n8n workflow (about 1 min; needs your own credentials)

1. Import `workflow/shopnow-incident-routing.n8n.json`, assign the Google Sheets and OpenAI credentials
   and your sheet (see the README).
2. Open `Incident Input` and show the four form fields. Run the workflow.
3. Open the AI Agent execution to show the two sheet tools being called, then `Output Checks`,
   `Decision Validation` and `Final Output`.
4. Change `error_summary` to "Search shows no results although products are in stock", run again, and
   show that the team and action change.

## Closing line

"Team and contact come from the directory, history IDs are checked against the real history, high
severity cannot be downgraded to monitoring, and anything that keeps failing ends in a clear
manual-routing message after at most two retries."
