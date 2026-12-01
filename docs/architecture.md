# Architecture decisions

## Application and persistence

FastAPI hosts the service. Conversations, message history and bookings share the configured SQLite database. Connections are scoped to individual operations and closed after commit/rollback. SQLite deployment assumes one application instance backed by persistent storage.

## Deterministic knowledge and Gemini

Deterministic FAQ/package rules run first. Gemini is an optional fallback when configured, using official JSON knowledge and bounded recent history. Provider errors, malformed output, unknown questions and safety-sensitive intents fail closed to human handoff.

## Conversation control

Conversation mode is per international customer phone:
- `automatic`: the agent may generate and send an answer.
- `human`: inbound messages are recorded but no automatic answer is sent until explicitly resumed.

The shared `process_customer_message` operation is used by the internal draft endpoint and Evolution webhook. It persists inbound text and reads mode/context in one database operation, then checks human takeover again before storing an assistant response.

## Reservations and payment verification

Bookings are persisted in SQLite with a unique date/time slot constraint. New booking requests are `pending_payment`; local availability reflects only this database. Reservation requests, attempted confirmation and payment/comprobante reports are escalated to a human. The customer is told the request/payment awaits team verification. The bot never marks a reservation confirmed or treats a payment report as verified.

## WhatsApp — Evolution API v2

`app/whatsapp.py` sends text using HTTPX POST to `{EVOLUTION_API_URL}/message/sendText/{EVOLUTION_INSTANCE_NAME}`, with the `apikey` header and JSON `number`/`text` body. Owner handoff alerts use the same sender.

`POST /webhook/evolution` processes `messages.upsert` payloads; `POST /webhook/whatsapp` is a compatibility alias. The handler ignores `data.key.fromMe=true`, group JIDs containing `@g.us`, unrelated events and unsupported messages. It extracts the phone from `data.key.remoteJid` and text from `data.message.conversation` or `data.message.extendedTextMessage.text`.

When `EVOLUTION_WEBHOOK_SECRET` is configured, it is checked against `x-evolution-secret` or query parameter `secret`. Without it, the webhook accepts requests without this additional check; network controls are recommended.

Automatic replies are sent only in automatic mode. Human handoff alerts the owner and replies to the customer; subsequent messages remain silent until resumed. HTTP failures return `False` and are logged.

Evolution API is self-hosted. Deployment, API security, WhatsApp session linkage, numeric pairing-code flow and persistent session storage are managed outside this backend. Reliability depends on the Evolution service, network and WhatsApp compatibility.

## Production boundaries

Repository tests do not prove external credentials, webhook registration, WhatsApp session linkage, persistent hosting, backups or production readiness. Validate these independently before launch.
