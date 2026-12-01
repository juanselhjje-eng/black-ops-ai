# Black Ops AI

Agente de atención al cliente para Black Ops Paintball (Támesis, Antioquia, Colombia).

## Estado actual

Backend FastAPI en fase de pruebas controladas. Incluye base de conocimiento oficial, respuestas deterministas, Gemini opcional, conversaciones e historial SQLite, reservas con bloqueo atómico y control por cliente `automatic` / `human`.

WhatsApp se integra mediante **Evolution API v2 autoalojada**. Debes desplegar y asegurar tu propia instancia y vincular una sesión de WhatsApp desde Evolution API. La vinculación por código numérico se administra en Evolution API; no la realiza este backend.

## Reglas operativas críticas

1. En modo `human`, el agente no responde automáticamente hasta que el equipo reactive la conversación.
2. Solicitudes de reserva, intentos de confirmación y reportes de pago/comprobante siempre escalan a un humano.
3. Ninguna reserva se confirma automáticamente: queda pendiente de verificación hasta que el equipo valide el pago y confirme.
4. Se ignoran mensajes propios (`fromMe=true`), grupos (`@g.us`), eventos distintos de `messages.upsert` y mensajes no textuales.
5. No se inventan precios, promociones ni disponibilidad.

## Requisitos y ejecución local

- Python 3.11+
- Evolution API v2 accesible desde el backend y una sesión de WhatsApp vinculada.

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload
```

Salud: http://127.0.0.1:8000/health

## Configuración

| Variable | Uso |
|---|---|
| `DATABASE_PATH` | Ruta SQLite persistente |
| `ADMIN_API_KEY` | Clave de administración; obligatoria en producción |
| `GEMINI_API_KEY` | Opcional; fallback Gemini |
| `GEMINI_MODEL` | Modelo Gemini |
| `EVOLUTION_API_URL` | URL base Evolution API v2, sin barra final |
| `EVOLUTION_API_KEY` | API key de Evolution API |
| `EVOLUTION_INSTANCE_NAME` | Instancia; por defecto `blackops` |
| `EVOLUTION_WEBHOOK_SECRET` | Secreto opcional en `x-evolution-secret` o query `secret` |
| `OWNER_WHATSAPP_PHONE` | Número del propietario con código de país |

No publiques secretos en Git. En una red Docker compartida puedes usar, por ejemplo, `http://evolution-api:8080`; entre hosts usa una URL HTTPS alcanzable desde el backend.

## Webhook Evolution API v2

Configura en Evolution API:

- URL: `https://TU-DOMINIO/webhook/evolution`
- Evento: `messages.upsert`
- Método: POST con payload JSON estándar de Evolution API v2.
- Si configuras `EVOLUTION_WEBHOOK_SECRET`, envíalo en el header `x-evolution-secret` o query param `secret`.

`POST /webhook/whatsapp` se conserva como alias compatible. Se admite texto desde `data.message.conversation` o `data.message.extendedTextMessage.text`. Las respuestas y escalaciones usan el flujo persistente común; las alertas al propietario no confirman reservas.

## Endpoints principales

- `GET /api/v1/business`
- `POST /api/v1/messages/draft`
- `POST /api/v1/conversations/{phone}/messages/draft`
- `GET /api/v1/conversations/{phone}/state` y `/messages`
- `POST /api/v1/conversations/{phone}/pause` y `/resume`
- `GET /bookings/availability`, `POST /bookings`, `GET /bookings`

## SQLite y pruebas

SQLite usa `data/black_ops.sqlite3`; en hosting monta almacenamiento persistente. La arquitectura está pensada para una sola instancia.

Ejecuta `pytest -q`. Las pruebas mockean HTTPX y no envían mensajes reales.

## Antes de producción

Valida el vínculo de WhatsApp, HTTPS, autenticación del webhook, persistencia, copias de seguridad, seguridad de Evolution API, privacidad y recuperación de sesión. La disponibilidad depende de tu infraestructura y de la compatibilidad vigente de WhatsApp.
