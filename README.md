# Black Ops AI

Agente de atención al cliente para Black Ops Paintball (Támesis, Antioquia, Colombia).

## Estado actual

Backend FastAPI en fase de pruebas controladas. El repositorio incluye:

- Base de conocimiento oficial en JSON y respuestas deterministas para preguntas frecuentes y paquetes.
- Gemini opcional como respaldo cuando las reglas deterministas no resuelven la consulta.
- Conversaciones e historial persistentes en SQLite, con control por cliente `automatic` / `human`.
- Reservas SQLite con bloqueo atómico de horarios duplicados. Las solicitudes comienzan como `pending_payment`.
- Adaptador de WhatsApp Cloud API con webhook entrante y envío HTTPX.
- Alertas al propietario cuando se necesita intervención humana, se solicita reservar o se reporta un pago.
- Pruebas pytest, incluyendo mocks HTTP; las pruebas no contactan servidores reales.

**WhatsApp está implementado en modo de prueba/sandbox, no habilitado para producción.** Configura y valida primero el número de prueba proporcionado por Meta y los destinatarios de prueba permitidos en ese entorno. No conectes el número comercial principal hasta completar pruebas de extremo a extremo y aprobar expresamente el cambio.

## Reglas operativas críticas

1. La IA respeta el estado por conversación: si está en modo `human`, no envía respuestas automáticas hasta que el equipo reactive el modo automático.
2. Solicitar una reserva, intentar confirmarla o reportar un comprobante/pago siempre activa intervención humana.
3. Ninguna reserva se confirma automáticamente. El cliente recibe que la solicitud o pago queda **pendiente de verificación**; solo el equipo puede validar el pago y confirmar.
4. Los eventos de estado de WhatsApp (entregado/leído) y los mensajes no textuales se ignoran para evitar bucles.
5. No se inventan precios, promociones, disponibilidad ni políticas que no estén en la base oficial.

## Requisitos y ejecución local

- Python 3.11+
- Git

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload
```

Documentación API: http://127.0.0.1:8000/docs  
Salud: http://127.0.0.1:8000/health

## Configuración

Copia `.env.example` a `.env`. Variables principales:

| Variable | Uso |
|---|---|
| `DATABASE_PATH` | Ruta del archivo SQLite persistente |
| `ADMIN_API_KEY` | Clave de administración; obligatoria en producción |
| `GEMINI_API_KEY` | Opcional; habilita el fallback Gemini |
| `GEMINI_MODEL` | Modelo Gemini, por defecto `gemini-2.5-flash` |
| `WHATSAPP_VERIFY_TOKEN` | Secreto elegido para verificar el webhook |
| `WHATSAPP_ACCESS_TOKEN` | Token de acceso Cloud API del entorno de prueba |
| `WHATSAPP_PHONE_NUMBER_ID` | ID del número de prueba del entorno Meta |
| `WHATSAPP_API_VERSION` | Versión Graph API, por defecto `v22.0` |
| `OWNER_WHATSAPP_PHONE` | Número del propietario autorizado para recibir alertas |

Para las primeras pruebas, usa únicamente el número de prueba de Meta y teléfonos destinatarios agregados como permitidos en el entorno de prueba. No publiques tokens ni los guardes en Git.

## Webhook WhatsApp

- `GET /webhook/whatsapp`: verificación del challenge mediante `WHATSAPP_VERIFY_TOKEN`.
- `POST /webhook/whatsapp`: procesa mensajes entrantes de texto, ignora notificaciones `statuses` y envía la respuesta si la conversación sigue en modo automático.

La URL del webhook debe ser públicamente accesible por HTTPS en el entorno de prueba. Configurar credenciales, registrar la URL y habilitar la suscripción al evento de mensajes en el panel externo son pasos de despliegue; no se simulan ni se consideran completados por el código.

## Endpoints principales

- `GET /api/v1/business`: información pública del negocio.
- `POST /api/v1/messages/draft`: borrador independiente.
- `POST /api/v1/conversations/{phone}/messages/draft`: flujo interno protegido.
- `GET /api/v1/conversations/{phone}/state` y `/messages`: estado e historial protegidos.
- `POST /api/v1/conversations/{phone}/pause` y `/resume`: control humano/automático.
- `GET /bookings/availability`: horarios ocupados/disponibles en el registro local.
- `POST /bookings`: registra solicitud pendiente de pago.
- `GET /bookings`: listado protegido.

## SQLite y alojamiento

Por defecto, SQLite guarda los datos en `data/black_ops.sqlite3`. La carpeta `data/` está excluida de Git. En alojamiento debe usarse un disco persistente; un sistema de archivos efímero puede perder datos al reiniciar. La arquitectura actual está pensada para una sola instancia con SQLite.

## Pruebas

```bash
pip install -r requirements.txt
pytest -q
```

Las pruebas de WhatsApp mockean HTTPX: verifican el formato de las solicitudes sin enviar mensajes reales ni requerir credenciales externas.

## Límites antes de producción

El proyecto aún requiere prueba manual de extremo a extremo con el sandbox, configuración real del webhook, persistencia y copias de seguridad del hosting, revisión de seguridad/privacidad y aprobación expresa antes de usar el número principal.