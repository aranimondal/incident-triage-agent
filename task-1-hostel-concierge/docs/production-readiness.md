# Production readiness assessment

## Current status

**Demo/assignment implementation — not approved for production use.**

The current application demonstrates orchestration, domain separation, MCP tool allow-lists, trusted guest context, business validation and approval-gated mock mutations. It deliberately does not claim to provide production authentication, durable workflows or operational resilience.

## Gaps that must be closed before production

| Area | Current demo behavior | Required production control |
|---|---|---|
| Authentication | Public guest selector chooses a mock identity | Integrate the hostel's OIDC/SSO or guest identity provider; verify identity server-side |
| Authorization | Session context binds a guest ID and room in process memory | Enforce tenant/guest/room authorization on every API and MCP operation; use opaque server-side session references |
| Session lifecycle | In-memory, no expiry or revocation | Durable session store, idle/absolute expiry, logout and revocation |
| Approval | In-memory pending proposal; UI is a demo decision surface | Persist immutable proposal, actor, timestamp, expiry and decision audit; require authenticated approver and CSRF protection |
| Data | Local JSON files; direct file mutation | Transactional database, schema migrations, concurrency control and backups |
| Order integrity | Stock checked when proposed and checked again before decrement | Atomic reservation/decrement transaction; idempotency key and duplicate-submit protection |
| Booking integrity | State validated when proposal is created | Revalidate current booking state within the same transaction that applies the approved transition |
| API security | No rate limiting, CSRF strategy or production headers | Rate limits, request-size limits, secure cookies, CSRF protection, TLS, security headers and abuse monitoring |
| MCP boundary | stdio server launched locally; allow-lists in specialist clients | Authenticate MCP callers, validate tool arguments at the server, isolate process/network permissions and audit calls |
| Secrets | Environment variables | Secret manager, rotation, least privilege and redaction from logs |
| Observability | UI trace is an in-memory list | Structured logs, correlation IDs, metrics, distributed traces and alerting without logging sensitive guest data |
| Reliability | Synchronous local calls and in-memory approvals | Timeouts, bounded retries with backoff, durable queue/workflow for approvals and graceful dependency failure |
| Privacy | Mock data only | Data minimization, retention/deletion policy, encryption at rest/in transit and access audit |
| Deployment | Local Uvicorn development server | Hardened ASGI deployment, reverse proxy, health/readiness probes, pinned dependencies, vulnerability scanning and rollback plan |

## Release gates

Do not connect this demo to real guest or payment data until all of the following are completed and independently reviewed:

1. Replace guest selection with verified authentication and server-side authorization.
2. Move booking, inventory, sessions and approvals to transactional persistent stores.
3. Make approval consumption and business mutation atomic and idempotent.
4. Add security controls, secrets management, audit logging and privacy/retention policy.
5. Add integration, concurrency, failure-injection and authorization tests against production-like dependencies.
6. Complete threat modeling and security review, including prompt injection and MCP tool abuse.
7. Deploy to a non-production environment, execute end-to-end tests, and document rollback and incident response.

## Verification statement

The CI suite covers deterministic behavior against local mock data. It does not establish security certification, availability, scalability, correctness under concurrent requests, or successful integration with a real identity provider, database, kitchen POS or booking platform.
