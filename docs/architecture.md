# Architecture decisions

## Application and persistence

The application is a FastAPI service. Conversation state, message history, and bookings share the configured SQLite database file. SQLite connections are scoped to each operation and closed after commit or rollback.

## Knowledge and generative fallback

Deterministic package and FAQ rules run first. Gemini is an optional fallback only when configured; its system instruction includes the official business JSON and recent conversation history. Provider errors, invalid output, and requests requiring a person fail closed to human handoff.

## Conversation control

Conversation state is scoped by the customer's international phone number:
- `automatic`: the agent may prepare and send a response
- `human`: automation must not send another response until an authorized operator resumes the conversation

The shared `process_customer_message` flow atomically reads the conversation mode/context and persists the inbound customer message. It is used by both the protected internal draft endpoint and the WhatsApp webhook. Assistant messages are persisted only after an atomic recheck that human takeover is still inactive.

## WhatsApp Cloud API

`app/whatsapp.py` contains the outbound HTTPX client for Meta Graph API and the owner handoff alert helper. The webhook endpoints are:
- `GET /webhook/whatsapp`: validates the configured verification token and returns the challenge as plain text
- `POST /webhook/whatsapp`: ignores delivery/read status callbacks and processes inbound text messages through the same conversation flow as the internal API

For a normal automatic turn, the reply is sent to the customer. For a handoff, the conversation is switched to human mode, the owner is alerted, and the customer receives the escalation message. Subsequent inbound messages are stored but not answered automatically while human mode remains active. Non-text events are ignored.

Outbound requests require the WhatsApp access token and phone-number ID. HTTP/API failures are logged and reported as `False`, not raised as unhandled exceptions. Configure webhook verification token, access token, phone-number ID, API version, and owner phone through environment variables.

## Reservations

Bookings are stored in a separate SQLite table in the same configured database file. A UNIQUE(date, time_slot) constraint prevents two bookings occupying the same slot. Availability reports occupied slots and can check one requested time.

New booking requests start as `pending_payment`, not confirmed: the business policy says a reservation is only scheduled after the team verifies payment. The API does not claim real-world availability beyond its own stored bookings.

## Operational boundaries

The webhook and outbound client implement the Cloud API transport, but production operation still requires valid Meta app/phone-number credentials, a publicly reachable HTTPS webhook, configured webhook subscriptions, and end-to-end verification with the business number. Test with a controlled number before production traffic. The code does not claim that credentials or external Meta configuration have been completed.
