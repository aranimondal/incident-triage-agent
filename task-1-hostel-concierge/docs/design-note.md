# Design note — Sunrise Hostel Concierge

## Context and goals

The concierge covers two business areas: guest bookings and kitchen operations. A guest should be able to use one conversation for both, without the booking flow gaining access to kitchen operations or vice versa.

The risk is not the same for every request. Reading a guest's own booking or checking the menu is read-only. Check-in, check-out and placing an order change application state, so those operations must stop for explicit guest approval before anything is mutated. A second guest must never be able to use a room number in chat to read or change somebody else's booking.

The design is intentionally split around those boundaries. It is a small demo backed by local JSON data, not an attempt to model a complete hostel platform.

## 1. Why an orchestrator and two specialists?

The Orchestrator owns the guest conversation: session history, request routing, pending approval state and the final response. Booking and Kitchen specialists own the domain-specific work. This keeps booking rules and kitchen rules separate, and makes each specialist's tool surface smaller than a single general-purpose agent with access to every operation.

The split is useful for more than code organization. A booking specialist has no reason to call an order-placement tool, and a kitchen specialist has no reason to read or change a booking. The tool allow-lists make that separation explicit and enforceable (see `specialists.py`).

### Where delegation happens

Delegation is in `Orchestrator.handle()` in `src/hostel_concierge/orchestrator.py`.

After the request has passed the session identity check and the early cross-room/out-of-scope/clarification checks, the orchestrator obtains a plan. It reads the plan's `booking_task` and `kitchen_task` fields, then invokes the corresponding registered specialist:

- `self.specialist_tools.call("booking_specialist", booking_task, ctx)`
- `self.specialist_tools.call("kitchen_specialist", kitchen_task, ctx)`

The registration and invocation boundary is in `specialist_tools.py`. The registry only exposes the two named specialists. The specialists themselves are implemented in `specialists.py`.

The optional planner can help classify a natural-language request, but it does not get to choose the guest identity or directly execute a booking/order mutation. If the model is unavailable, the orchestrator uses its deterministic routing path. This keeps the demo usable without provider credentials, with a narrower intent classifier.

### Would one agent have been enough?

For a demo this size, yes: one agent with carefully designed tools could implement the same user-visible flows. The two-specialist design is a deliberate boundary, not a claim that multiple agents are inherently more capable.

I chose the split because the assignment has two distinct domains and different operational rules. Separate specialists give each domain a small tool allow-list and make accidental cross-domain calls easier to reject and test. The trade-off is additional orchestration and coordination code. If this were a larger service, the same separation could be implemented with ordinary domain services rather than agent-like components; the important property is the enforced boundary, not the agent label.

## 2. How tool access and approval are enforced

Prompts are useful for steering an agent, but they are not an authorization boundary. A model can misclassify a request, ignore an instruction, or produce an unexpected tool call. The application therefore treats model output as an intent proposal and applies identity, tool-access, business-rule and approval checks in code.

### Guest identity is application-owned

The app creates a `GuestContext` from the selected demo guest in `context.py`. It is a frozen value containing the guest ID and room. The context is passed to the specialist from application code; the model does not get to supply a replacement guest ID or room.

The orchestrator also binds a session to the context on first use. `Orchestrator.session()` rejects a later request that tries to use the same session ID with a different context. Before delegation, `Orchestrator.handle()` blocks an explicit request for a different room.

There is a second check at the data boundary. `get_own_booking()` and `request_booking_action()` in `mcp_server.py` verify that the supplied guest ID and room match the stored booking. This is intentional defense in depth: even if a caller reaches the MCP operation with an inconsistent context, the server rejects it.

### Specialists have disjoint tool allow-lists

In `specialists.py`:

- `BOOKING_TOOLS` contains `booking_get_own_booking` and `booking_request_action`.
- `KITCHEN_TOOLS` contains `kitchen_get_menu_and_hours` and `kitchen_submit_order`.

Each specialist constructs its MCP client with its own allow-list. `BaseSpecialist.call_tool()` checks the requested tool against that list before making the client call. The MCP client also receives the allow-list, so the restriction is not just descriptive prompt text.

The four MCP operations are registered in `mcp_server.py`. Domain operations also validate their inputs: booking transitions are checked against the guest's current booking status, and order preparation checks kitchen opening hours, menu membership and available stock.

### State changes use a proposal/approval/execute sequence

A specialist does not directly perform a check-in, check-out or order placement. It asks the MCP server to prepare a proposal. The orchestrator then calls `pause()`, which creates a pending record through `ApprovalBroker.request()` and returns an approval ID to the UI. While an approval is pending, further chat input is paused.

The broker in `approval.py` binds that approval ID to the session, guest, room and proposed action. A decision must refer to the matching session and a still-pending approval. On approval, the orchestrator must call `consume_approved()`; that method rejects anything that is not in the approved state. Only then does `execute_approved_action()` apply the state change.

A rejection records the rejected state and returns without calling the mutation function. The API test also checks that an approval cannot be replayed. For kitchen orders, stock is checked again during execution because it may have changed between proposal preparation and approval.

This gives the application a clear boundary: the model may help decide which domain operation to propose, but it cannot authorize that operation or bypass the mutation gate.

## 3. How the hard cases are tested

The tests are split between the reference conversation scenarios, lower-level safety/business rules and API behavior. The aim is to check observable outcomes as well as the fact that a tool was or was not called.

### Reference scenarios (R1–R7)

`tests/test_reference_prompts.py` exercises the seven reference flows:

| Scenario | What the test checks |
| --- | --- |
| R1 — booking read | Returns the guest's room and checkout date, and records the own-booking MCP tool in the trace. |
| R2 — checkout | Produces a pending approval, keeps the conversation paused while it is pending, and completes only after approval. |
| R3 — kitchen order | Prepares the sandwich/coffee order, returns the expected total and pauses for approval rather than placing it immediately. |
| R4 — follow-up memory | Handles a kitchen-status question followed by a menu question in the same session. |
| R5 — checkout and breakfast readiness | Requests booking approval while asking the guest what breakfast they want; it does not submit an unspecified kitchen order. |
| R6 — cross-room access | Rejects a request for another room before any tool is called; the trace is empty. |
| R7 — out-of-scope request | Declines a weather request without calling a specialist tool; the trace is empty. |

R5 is deliberately a clarification case, not a combined booking-and-order transaction: the guest has not specified any breakfast items. The test verifies that no kitchen order submission is made from that incomplete request.

### Lower-level safety and business-rule tests

The other tests check the enforcement points directly:

- `tests/test_safety.py` verifies that the Booking and Kitchen tool sets are disjoint, that each specialist rejects the other domain's tool, that a cross-room request is blocked, and that approval/rejection has the expected effect.
- `tests/test_business_rules.py` verifies guest-to-room binding at the MCP server, prevents check-in for a guest whose booking is not in the booked state, and rejects an out-of-stock item.
- `tests/test_api.py` verifies that unknown guests/sessions cannot use the API and that an approval decision cannot be replayed after it has already been decided.

Together, these tests cover the main failure paths in this demo: wrong identity/room, wrong domain tool, invalid booking transition, unavailable stock, missing approval, rejected approval, replayed approval, missing details and out-of-scope intent.

The tests are automated checks of the local implementation. They do not replace a live demo of the browser flow, nor do they prove production identity integration or multi-user persistence.

## Trade-offs and current limits

The deterministic fallback makes the demo reproducible and usable without an LLM provider key, but it understands a narrower set of phrases than a production planner. The model, when configured, is used for planning; the application retains control of identity, allow-lists, business validation, approval state and mutations.

MCP stdio clients are created for specialist calls for isolation and simplicity. A production deployment would likely keep managed connections alive and use persistent storage for sessions and approvals.

The current orchestrator pauses on the first approval proposal it receives. It does not implement a transaction coordinator for two independent approval proposals produced in the same turn. The R5 reference prompt does not require that behavior because the breakfast request is intentionally underspecified and is clarified instead of submitted. Supporting multiple state-changing intents in one turn would need explicit proposal aggregation and a clear all-or-nothing or separate-approval policy.

## Scope boundary

This implementation uses mock guest records, JSON files, an in-memory session store and a guest selector instead of a real identity provider. It demonstrates routing, tool isolation, room-level checks and approval gating, but it is not a production service. Production requirements and follow-up work are listed separately in `production-readiness.md`.
