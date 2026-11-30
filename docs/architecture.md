# Architecture decisions

## Application and persistence

FastAPI hosts the service. Conversations, message history and bookings share the configured SQLite database. Connections are scoped to individual operations and closed after commit/rollback. SQLite deployment assumes one application instance backed by persistent storage.

## Deterministic knowledge and Gemini

Deterministic FAQ/package rules run first. Gemini is an optional fallback when configured, using official JSON knowledge and bounded recent history. Provider errors, malformed output, unknown questions and safety-sensitive intents fail closed to human handoff.

## Conversation control

Conversation mode is per international customer phone:
- `automatic`: the agent may generate and send an answer.
- `human`: inbound messages are recorded but no automatic answer is sent until explicitly resumed.

The shared `process_customer_message` operation is used by the internal draft endpoint and WhatsApp webhook. It reads mode/context and persists inbound text atomically, then checks human takeover again before storing an assistant response.

## Reservations and payment verification

Bookings are persisted in SQLite with a unique date/time slot constraint. New booking requests are `pending_payment`; local availability reflects only this database. Reservation requests, attempted confirmation and payment/comprobante reports are escalated to a human. The customer is explicitly told the request/payment awaits team verification. The bot never marks a reservation confirmed or treats a payment report as verified.

## WhatsApp Cloud API — test mode

`app/whatsapp.py` provides an HTTPX text sender and owner handoff notifications. `GET /webhook/whatsapp` validates the configured verify token; `POST /webhook/whatsapp` ignores `statuses` callbacks and processes inbound text using the shared conversation flow.

Normal automatic replies are sent to the customer. Human handoff alerts the configured owner and sends the customer an escalation/pending-verification message. Subsequent messages remain silent while the conversation is in human mode. HTTP/API failures return `False` and are logged rather than raised as unhandled exceptions.

This integration is for sandbox/testing only. Start with Meta's test number and authorized test recipients. Tokens and IDs are environment variables and must never be committed. Actual use requires external HTTPS webhook registration, message-event subscription, valid test credentials and end-to-end validation. Production number activation is a separate approval gate.

## Production boundaries

The repository code does not prove external credentials, webhook registration, sandbox delivery, persistent hosting, backups or production readiness. These must be validated independently before launch.
