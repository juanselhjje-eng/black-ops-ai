# Architecture decisions

## Initial boundary

The application core is a testable FastAPI service. WhatsApp transport is not connected yet.

## Knowledge and generative fallback

Deterministic package and FAQ rules run first. Gemini is an optional fallback only when configured; its system instruction includes the official business JSON and recent conversation history. Provider errors, invalid output, and requests requiring a person fail closed to human handoff.

## Conversation control

Conversation state is scoped by customer phone:
- automatic: the agent may prepare a response
- human: automation must not generate/send a response for that customer until explicitly resumed

Conversation state and history are persisted in SQLite. The human/automatic mode is checked before an assistant draft is persisted.

## Reservations

Bookings are stored in a separate SQLite table in the same configured database file. A UNIQUE(date, time_slot) constraint prevents two bookings occupying the same slot. Availability reports occupied slots and can check one requested time.

New booking requests start as `pending_payment`, not confirmed: the business policy says a reservation is only scheduled after the team verifies payment. The API does not claim real-world availability beyond its own stored bookings.

## WhatsApp transport and owner alerts

WhatsApp transport and owner notifications are not implemented yet. Do not connect the primary business number until the transport has been evaluated and explicitly approved.
