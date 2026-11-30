# Black Ops AI

Agente de atención al cliente para Black Ops Paintball (Támesis, Antioquia, Colombia).

## Estado

Backend en desarrollo. Incluye:
- API FastAPI y endpoint de salud.
- Base de conocimiento estructurada en JSON y respuestas frecuentes deterministas.
- Estado persistente por conversación (automático / humano) en SQLite.
- Historial persistente de mensajes entrantes, borradores del agente y eventos de control humano.
- Controles para pausar y reactivar la IA por cliente.
- Pruebas automatizadas y contenedor Docker.

**Todavía no conecta WhatsApp ni envía mensajes.** Los borradores se guardan en el historial, pero el transporte real de mensajes se implementará en una fase posterior.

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

Abre:
- API: http://127.0.0.1:8000
- Documentación: http://127.0.0.1:8000/docs
- Salud: http://127.0.0.1:8000/health

## Persistencia

Por defecto, SQLite guarda los datos en `data/black_ops.sqlite3`. La ruta se configura con `DATABASE_PATH`. La carpeta `data/` está excluida de Git para evitar publicar datos de clientes.

Se conservan:
- El modo de cada conversación.
- Los mensajes de clientes.
- Los borradores preparados por el agente.
- Los eventos de pausa, reactivación y escalamiento.

La base debe residir en un volumen/disco persistente del proveedor de alojamiento. Si se despliega en un sistema de archivos efímero, los datos pueden perderse al reiniciar o redesplegar. SQLite está pensado para una sola instancia con almacenamiento persistente; antes de escalar a varias instancias habrá que migrar a una base de datos compartida.

## Endpoints

- `GET /health`: estado del proceso y almacenamiento.
- `GET /api/v1/business`: información pública del negocio.
- `POST /api/v1/messages/draft`: borrador independiente basado en la base de conocimiento.
- `POST /api/v1/conversations/{phone}/messages/draft`: registra el mensaje entrante y prepara respuesta solo si la IA está activa.
- `GET /api/v1/conversations/{phone}/state`: estado persistido de la conversación.
- `GET /api/v1/conversations/{phone}/messages?limit=50`: historial reciente.
- `POST /api/v1/conversations/{phone}/pause`: activa atención humana.
- `POST /api/v1/conversations/{phone}/resume`: reactiva atención automática.

Los endpoints de control e historial requieren `ADMIN_API_KEY` en producción. No se debe desplegar en producción sin configurar una clave robusta.

## Reglas operativas

1. No conectar aún el número principal de WhatsApp.
2. No enviar confirmaciones de reserva: una solicitud o un pago reportado no equivalen a pago verificado.
3. No inventar disponibilidad, precios promocionales ni condiciones que no estén en la base de conocimiento.
4. El sistema no está listo para producción hasta contar con almacenamiento persistente del hosting, autenticación, copias de seguridad, observabilidad y pruebas de extremo a extremo.
