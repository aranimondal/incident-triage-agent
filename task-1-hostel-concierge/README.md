# Task 1 — Sunrise Hostel Concierge

Self-contained implementation of Task 1 from the NAGP Agentic-AI assignment. It sits beside Task 2 without changing the incident-triage application.

## Run
Python 3.11+:
- python -m venv .venv
- activate the environment
- pip install -e ".[dev]"
- uvicorn hostel_concierge.app:app --reload
- Open http://127.0.0.1:8000

The browser UI supports guest login, chat, approval/rejection and an execution trace. The demo uses mock data and works without an LLM key. Set OPENAI_API_KEY, OPENAI_BASE_URL and OPENAI_MODEL to enable a model provider in a future adapter.

## Architecture
- Orchestrator: only guest-facing agent; owns session conversation history; has no business-data tools.
- Booking specialist: booking-only allow-list.
- Kitchen specialist: kitchen-only allow-list.
- MCP server: four MCP tools, two per domain.
- Approval broker: risky actions pause until an explicit guest decision.
- Trusted app context: guest ID and room are supplied by the app, never by model output or chat text.

## Safety
- Each agent has a bounded model-call budget; each tool and specialist has a bounded per-request call budget.
- Specialists have disjoint tool allow-lists, tested in code.
- Check-in, checkout and order placement are approval-gated in code.
- Guest identity and room are bound to the logged-in session.
- Missing details prompt for clarification; unrelated requests are declined.
- Closed kitchen, out-of-stock items and invalid booking transitions return clear errors.
- The orchestrator retains short-term session history.

## Demo prompts
Log in as G-305 (room 305): booking lookup; checkout request; veg sandwich + coffee order; kitchen status then menu follow-up; combined checkout + breakfast request; attempt to access room 204; out-of-scope weather question.

## Project layout
- src/hostel_concierge/app.py — FastAPI API and UI host
- src/hostel_concierge/orchestrator.py — conversation memory and delegation
- src/hostel_concierge/specialists.py — domain specialists and allow-lists
- src/hostel_concierge/mcp_server.py — MCP server and domain tools
- src/hostel_concierge/approval.py — approval state machine
- data/ — mock guest, menu and kitchen-hours records
- static/ — browser demo UI
- tests/ — tool isolation, approval, business rules and reference prompts

## Design note
We separate Booking and Kitchen because they have different data and action policies. The orchestrator delegates complete instructions and combines results. A single agent could do both, but its tool surface and policy complexity would grow. Prompt instructions are not security boundaries: tool allow-lists, trusted identity, approval state, validation and call budgets are enforced by code. Tests cover the hard cases and reference prompts.
