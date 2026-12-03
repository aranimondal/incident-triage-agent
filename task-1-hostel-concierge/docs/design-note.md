# Design note — Sunrise Hostel Concierge

## Context and goals

The concierge has two bounded business domains: guest bookings and kitchen operations. Booking reads are low risk, while check-in/check-out and order placement change state and therefore require explicit approval. The system must keep one guest-facing conversation, route work to the right domain, and prevent a guest from using natural-language instructions to access another room.

## Architecture

The Orchestrator is the only component that owns conversation history and speaks to the guest. It delegates domain work to Booking and Kitchen specialists. Each specialist discovers tools through an MCP client and has a disjoint allow-list: Booking can call only booking tools; Kitchen can call only kitchen tools. The MCP server exposes four operations: read own booking, prepare booking action, read menu/hours, and prepare order.

The application creates a trusted GuestContext when a demo guest starts a session. Specialist calls receive this context from application code; the model and chat text cannot select a guest ID or room. The MCP server independently checks booking identity against the stored record. This is defense in depth rather than relying on prompt wording.

## Approval and state changes

Specialists prepare proposals; they do not mutate data. The Orchestrator pauses the conversation with a pending approval ID. The approval broker binds the decision to the session and proposal. Only an approved proposal is consumed and passed to the mutation function. Rejection does not execute the operation. Kitchen stock is checked again at execution time to detect changes made after the proposal was prepared.

## Failure behavior

Missing booking/action/order details are clarified instead of guessed. Invalid booking transitions, closed-kitchen requests and unavailable stock produce explicit errors. Cross-room requests are blocked before delegation. Out-of-scope requests are declined. Model-provider errors fall back to deterministic routing so provider availability does not weaken the application-side authorization and business checks.

## Trade-offs

The deterministic fallback makes the demo reproducible and usable without credentials, but it is intentionally narrower than a natural-language production planner. The optional model chooses delegation; it does not own identity, authorization, business validation or state mutation. MCP stdio clients are started per call for isolation and simplicity; a production deployment would likely use managed long-lived MCP connections.

## Scope boundary

This implementation uses mock guest records, JSON files, an in-memory session store and a guest selector instead of an identity provider. It demonstrates the requested boundaries and approval flow but is not a production service. Production requirements are listed separately in `production-readiness.md`.
