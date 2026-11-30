# Black Ops AI — implementation roadmap

## Milestone 1 — Core foundation
- [x] FastAPI application scaffold
- [x] Business knowledge JSON
- [x] Deterministic FAQ responses
- [x] Human handoff intent detection
- [x] Conversation pause/resume
- [x] Tests and CI workflow
- [x] CI green on latest audited commit
- [x] Explicit SQLite connection lifecycle and rollback/close handling
- [x] Atomic read-context plus persist-inbound customer turn
- [x] Reject invalid APP_ENV values instead of silently falling back
- [x] Require a 32-character admin key in production
- [x] Reject blank and oversized inbound messages
- [x] Validate international phone identifiers
- [x] Recheck human takeover atomically before persisting AI drafts
- [x] Map SQLite busy/storage failures to controlled API errors
- [x] Check SQLite integrity in health endpoint

## Milestone 2 — Reliable conversation memory
- [x] Persistent SQLite conversation state
- [x] Persistent message/event history
- [x] Protected conversation state and history endpoints
- [x] Bounded recent context retrieval
- [x] Context-aware follow-up for clearly referenced package questions
- [ ] Owner notification queue
- [x] Fail-closed admin authentication and minimum production key length
- [ ] Rate limiting and request abuse controls
- [ ] Retention, deletion and privacy controls
- [ ] Persistent hosting disk and backups

## Milestone 3 — AI provider
- [x] Add optional Google GenAI SDK dependency and Gemini configuration
- [x] Add grounded Gemini fallback after deterministic rules
- [x] Mock Gemini fallback and escalation in pytest
- [ ] Select an inference provider compatible with the zero-cost requirement
- [ ] Add provider abstraction, timeouts and graceful fallback
- [ ] Grounded answer policy and handoff rules
- [ ] Bounded context integration for model responses
- [ ] Regression tests for hallucinations and Spanish variants

## Milestone 4 — WhatsApp transport
- [x] Implement official WhatsApp Cloud API transport (credentials and Meta-side setup remain deployment tasks)
- [x] Build inbound/outbound WhatsApp Cloud API adapter using HTTPX
- [x] Implement GET webhook challenge verification
- [x] Implement POST webhook inbound text processing through shared atomic conversation flow
- [x] Ignore status callbacks and non-text events to prevent reply loops
- [x] Pause automatic replies per customer after human handoff
- [x] Add mocked Graph API tests for outbound customer replies
- [x] Keep integration in sandbox/test mode and document test-number-first policy
- [ ] Complete manual end-to-end tests with Meta test number and allowed recipients
- [ ] Human takeover from the same business number, if technically supported
- [ ] Verify reconnect, session persistence and operating constraints
- [ ] Connect production number only after explicit approval

## Milestone 5 — Owner notifications
- [x] Use WhatsApp Cloud API for owner notifications
- [x] Notify owner on human handoff and unknown/unanswered customer questions
- [x] Notify owner on booking requests and reported payment/comprobante
- [ ] Notify on verified booking state changes

## Milestone 6 — Reservations
- [x] Implement SQLite bookings table with unique date/time slot constraint
- [x] Add availability, create, and protected list endpoints
- [x] Test duplicate booking conflicts and clean SQLite connection lifecycle
- [ ] Implement full reservation data model and payment state machine
- [ ] Prevent duplicate bookings
- [ ] Never claim availability without a live source
- [x] Enforce human verification for booking/payment intent; never auto-confirm
- [ ] Implement staff-verified payment transition to scheduled
- [ ] Add cancellation, expiry and audit flows

## Production gates

The project is not production-ready until CI is green, persistent hosting storage and backups are configured, authentication and privacy controls are reviewed, and provider/WhatsApp end-to-end tests pass.
