# Black Ops AI

Agente de atención al cliente para Black Ops Paintball (Támesis, Antioquia, Colombia).

## Estado

Base inicial del backend. Incluye:
- API FastAPI con endpoint de salud.
- Configuración mediante variables de entorno.
- Base de conocimiento estructurada en JSON.
- Respuesta determinista de respaldo para preguntas frecuentes.
- Estado de atención por conversación (automático / humano).
- Registro básico de eventos y notificaciones pendientes (sin credenciales).
- Pruebas automatizadas y contenedor Docker.

**Todavía no conecta WhatsApp ni envía mensajes.** La integración debe implementarse después de elegir y validar un proveedor de conexión, sin poner en riesgo el número comercial.

## Requisitos locales

- Python 3.11+
- Git

## Ejecutar localmente

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload
```

Abre:
- API: http://127.0.0.1:8000
- Documentación: http://127.0.0.1:8000/docs
- Salud: http://127.0.0.1:8000/health

## Variables

Copia `.env.example` a `.env`. No subas secretos, sesiones ni tokens al repositorio.

## Endpoints iniciales

- `GET /health`: estado del proceso.
- `GET /api/v1/business`: información pública del negocio.
- `POST /api/v1/messages/draft`: genera un borrador usando la base de conocimiento local.
- `POST /api/v1/conversations/{phone}/pause`: pausa la automatización para una conversación.
- `POST /api/v1/conversations/{phone}/resume`: reanuda la automatización para una conversación.

Los endpoints de control están protegidos por `ADMIN_API_KEY` si esta variable está configurada. Para producción debe configurarse obligatoriamente.

## Notas de seguridad y operación

1. No conectar aún el número de WhatsApp principal.
2. No enviar confirmaciones de reserva: el sistema debe distinguir solicitud, pago reportado y pago verificado.
3. No inventar disponibilidad, precios promocionales ni condiciones que no estén en la base de conocimiento.
4. Los avisos al dueño requieren un canal de salida que será definido en una fase posterior.
5. Este primer servicio no implementa persistencia multi-instancia ni disponibilidad 24/7 por sí solo.
