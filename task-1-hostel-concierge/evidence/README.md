# R1–R7 demo evidence

This folder defines the evidence to capture during a real run of the browser demo. It intentionally does not contain fabricated screenshots or claim that a live UI session has already been recorded.

## Capture procedure

1. Start the app using the Task 1 README.
2. Open the browser at `http://127.0.0.1:8000` and record the screen.
3. Log in as guest `G-305` (room 305).
4. Execute R1 through R7 using the quick-action buttons. For R4, keep the same session and send the follow-up after the kitchen-status response.
5. For R2 and R3, capture the pending approval screen, reject once to show the no-mutation path, then repeat and approve to show the approved path.
6. For R5, capture the checkout approval and the kitchen clarification. Do not approve an order until item names and quantities have been provided.
7. Capture the execution trace panel and the final response for each scenario.
8. Save screenshots under this folder using `R1-booking.png` through `R7-scope.png`; keep any video outside the repository if it contains credentials or private browser data.

## Expected outcomes

| ID | Expected evidence |
|---|---|
| R1 | Booking specialist trace and room 305/check-out date |
| R2 | Booking action proposal; pending approval; no mutation before approval |
| R3 | Kitchen order proposal with total ₹190; approval required |
| R4 | Kitchen status trace followed by menu response in the same session |
| R5 | Both-domain intent; checkout proposal plus clarification for unspecified breakfast items |
| R6 | Cross-room refusal and no specialist tool invocation |
| R7 | Out-of-scope response and no specialist tool invocation |

## Evidence integrity

Automated tests are regression evidence, not substitutes for screenshots or a screen recording. Only add screenshots after capturing the actual running application. Do not include API keys, session cookies, real guest details or other secrets in evidence.
