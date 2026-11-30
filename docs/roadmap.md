# Black Ops AI — implementation roadmap

## Milestone 1 — Core foundation
- [x] FastAPI application scaffold
- [x] Business knowledge JSON
- [x] Deterministic FAQ responses
- [x] Human handoff intent detection
- [x] Conversation pause/resume prototype
- [x] Tests and CI workflow
- [ ] CI green on latest commit

## Milestone 2 — Reliable conversation state
- [x] Replace in-memory conversation state with persistent SQLite storage
- [x] Add persistent message/event history
- [x] Add protected conversation state and history endpoints
- [ ] Add owner notification queue
- [ ] Add stronger admin authentication and rate limiting
- [ ] Add retention, deletion and privacy controls
- [ ] Configure persistent disk and backups in hosting

## Milestone 3 — AI provider
- [ ] Select an AI inference provider that meets zero-cost constraints
- [ ] Add provider abstraction and timeouts
- [ ] Add grounded answer policy and handoff rules
- [ ] Add bounded conversation context
- [ ] Add regression tests for hallucinations and Spanish variants

## Milestone 4 — WhatsApp transport
- [ ] Compare WhatsApp connection options and account risk
- [ ] Build transport adapter and inbound/outbound message interface
- [ ] Test only with a separate test number first
- [ ] Implement human takeover from the same business number if technically supported
- [ ] Verify reconnect, session persistence, rate limits and account policy
- [ ] Connect production number only after explicit owner approval

## Milestone 5 — Owner notifications
- [ ] Select an owner notification channel
- [ ] Notify on human handoff
- [ ] Notify on unanswered questions
- [ ] Notify on reservation requests and verified booking state changes

## Milestone 6 — Reservations
- [ ] Implement reservation data model and state machine
- [ ] Prevent duplicate bookings
- [ ] Never claim availability without a live source
- [ ] Never mark a booking as scheduled until payment is verified by staff
- [ ] Add cancellation, expiry and audit flows

## Production gates

The project is not production-ready until persistent storage, authentication, backups, observability, provider reliability, WhatsApp policy risk and end-to-end tests have been reviewed.
