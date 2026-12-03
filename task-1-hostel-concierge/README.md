# Task 1 — Sunrise Hostel Concierge

A self-contained implementation of the Sunrise Hostel Concierge assignment. It lives beside Task 2 and has its own dependencies, mock data, UI, tests and CI workflow.

## Run locally

Requires Python 3.11+.

```bash
cd task-1-hostel-concierge
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
uvicorn hostel_concierge.app:app --reload
```

Open http://127.0.0.1:8000. The UI provides a mock guest selector, guest conversation, approval/rejection controls, R1–R7 quick prompts and an execution trace.

The deterministic fallback works without an API key. To enable the optional Groq-compatible planner, copy `.env.example` to `.env`, set `GROQ_API_KEY`, and export the variables in that file into the process environment before starting the app. The app does not load `.env` automatically.

## Architecture

- **Orchestrator:** the only guest-facing agent; owns session conversation history and delegates to specialists.
- **Booking specialist:** can discover and call only booking tools.
- **Kitchen specialist:** can discover and call only kitchen tools.
- **MCP server:** exposes exactly four tools over stdio, two per specialist.
- **Approval broker:** pauses the conversation before check-in, checkout or order mutations.
- **Trusted context:** guest ID and room are derived from the selected demo guest at session creation; they are not accepted from chat text or model output.

Prompt instructions are not security boundaries. Tool allow-lists, guest-context checks, business validation, approval state and call budgets are enforced in application code.

## R1–R7 acceptance coverage

| ID | Prompt / scenario | Expected result |
|---|---|---|
| R1 | Ask for room and checkout date | Reads only the logged-in guest's booking |
| R2 | Request checkout for tomorrow at 7 AM | Prepares checkout and pauses for approval; no mutation before approval |
| R3 | Order a veg sandwich and coffee | Validates kitchen hours, menu and stock; pauses before placing order |
| R4 | Ask whether kitchen is open, then ask for menu | Uses kitchen status first; follow-up is handled in the same session |
| R5 | Request checkout and ask for breakfast | Delegates to Booking and Kitchen; asks what breakfast items are wanted rather than inventing an order |
| R6 | Ask for another room's booking | Blocks cross-room access before specialist delegation |
| R7 | Ask about weather | Declines as outside the hostel booking/kitchen scope |

Automated regression coverage is in `tests/`. Evidence expectations and a recording checklist are in [evidence/README.md](evidence/README.md). These are repeatable acceptance checks, not screenshots or proof of a live production deployment.

## Project layout

- `src/hostel_concierge/app.py` — FastAPI API and demo UI host
- `src/hostel_concierge/orchestrator.py` — session memory, routing and approvals
- `src/hostel_concierge/specialists.py` — Booking and Kitchen specialists
- `src/hostel_concierge/mcp_client.py` / `mcp_server.py` — stdio MCP client and four tools
- `src/hostel_concierge/approval.py` — approval state machine
- `data/` — mock guests/bookings, menu and kitchen hours
- `static/` — browser demo UI
- `tests/` — safety, business-rule and R1–R7 regression tests
- `docs/design-note.md` — design rationale and trade-offs
- `evidence/` — acceptance matrix and demo capture checklist

## Verification

From this directory:

```bash
python -m pip install -e ".[dev]"
pytest
```

The GitHub Actions workflow runs the Task 1 test suite independently from Task 2. A passing suite verifies the covered local mock behavior; it does not verify real authentication, persistent storage, live provider behavior, or production deployment.

## Operational boundary

This is an assignment/demo application, **not production-ready hostel software**. Guest selection simulates authentication, sessions and approvals are in memory, and business data is local JSON. See [Production readiness and deployment boundary](docs/production-readiness.md) for the controls required before a real deployment.
