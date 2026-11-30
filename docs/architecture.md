# Architecture decisions

## Initial boundary

The first milestone is a testable application core, not a production WhatsApp connection.

## WhatsApp transport

Candidate transports (OpenClaw, Hermes, or another connector) must be evaluated before implementation. Unofficial WhatsApp Web integrations can be disconnected and may put the business number at risk. The primary number must not be linked until a controlled test and explicit go-ahead.

## Conversation control

Conversation state is scoped by customer phone:
- automatic: agent may prepare/respond (when a transport is connected)
- human: automation must not send messages

The current store is in-memory and is only suitable for local development. It must be replaced with persistent storage before deployment with multiple workers or production traffic.

## Reservations

The project must not claim that a reservation is confirmed until payment has been verified by staff. Real-time availability and booking writes are not implemented yet.

## Owner alerts

The owner notification channel is not implemented yet. Avoid sending unsolicited WhatsApp messages through an unverified channel. Store events and add the approved channel in a separate milestone.
