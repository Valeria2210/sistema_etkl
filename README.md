# Elite Retail Hub

Plataforma retail unificada: CRM, fidelidad, POS e inventario, BI con lenguaje natural, marketing automatizado, seguridad antifraude y motor de IA (segmentación RFM + KMeans, riesgo de abandono, recomendaciones y detección de anomalías), todo sobre una base de datos común.

**Stack:** Django 5 + DRF · React 18 (Vite + Tailwind) · SQLite · django-q2 · OpenAI (con reserva local) · Docker

## Arrancar en localhost

```bash
docker compose up --build   # o docker compose up -d
```

| Servicio | URL |
|---|---|
| Frontend React | http://localhost:5173 |
| API Django | http://localhost:8000/api/ |
| Salud del sistema | http://localhost:8000/api/health/ |
| Admin Django | http://localhost:8000/admin/ |

Servicios de Docker:
- `backend`: API de Django; aplica las migraciones al arrancar.
- `worker`: `qcluster` de django-q2 (marketing automático, copias de seguridad, reposición y reentrenamiento de la IA).
- `frontend`: servidor de desarrollo de Vite con hot reload (`/api` → backend).

La base SQLite vive en el volumen `sqlite_data`.

## Credenciales de demostración

| Usuario | Contraseña | Rol | Acceso |
|---|---|---|---|
| `admin` | `Admin12345!` | Admin | Todo + `/admin/` |
| `gerente` | `Gerente12345!` | Gerente | Caja, inventario, panel, campañas, alertas, clientes |
| `cajero` | `Cajero12345!` | Cajero | Caja (POS) |
| `marketing` | `Marketing12345!` | Marketing | Campañas, panel |
| `cliente` | `Cliente12345!` | Cliente | Fidelidad + asistente (vinculado a "Demo 001 Retail") |

Las claves pueden cambiarse con las variables `*_PASSWORD` del `.env`.

## Datos

- 100 000 clientes reales importados de `backend/data_import/datos.xlsx` con `import_customers` (normalización de email/teléfono y deduplicación).
- 500 clientes + 5 tiendas + 200 productos + 1 500 ventas sintéticas con `seed_demo` (no toca las fichas reales).
- El modelo de riesgo se entrena con `train_models`; las tareas diarias se activan con `schedule_jobs`.

## IA (OpenAI)

La clave va en `.env` → `OPENAI_API_KEY` y el modelo en `OPENAI_MODEL` (este proyecto usa `gpt-6-luna`). El adaptador prueba modelos de reserva si el configurado no está disponible, y si no hay clave válida el asistente, el BI y las campañas siguen funcionando con lógica local. Nunca pongas la clave en el frontend ni la compartas en el chat.

## Comandos útiles

```bash
docker compose exec backend python manage.py seed_demo
docker compose exec backend python manage.py train_models
docker compose exec backend python manage.py schedule_jobs
docker compose exec backend python -m pytest
docker compose exec backend python manage.py backup_db
docker compose down            # detener
docker compose down -v         # detener y BORRAR la base de datos
```

## Fases del plan

| Fase | Estado |
|---|---|
| 0 Preparación (Docker, Django, React, JWT) | ✅ |
| 1 Núcleo de datos, roles y CRUD (admin + API) | ✅ |
| 2 POS, inventario, reabastecimiento y devoluciones | ✅ |
| 3 CRM 360°, fidelidad, niveles, retos y puntos | ✅ |
| 4 IA: segmentación, churn, recomendaciones, forecast | ✅ |
| 5 BI con preguntas en lenguaje natural | ✅ |
| 6 Marketing: audiencias, A/B, atribución y ROI simulado | ✅ |
| 7 Seguridad: reglas + IsolationForest, bloqueo, auditoría | ✅ |
| 8 Asistente virtual (LLM → herramientas → ticket humano) y opiniones | ✅ |
| 9 Pruebas (pytest) y despliegue | ✅ pruebas locales; el despliegue en AWS queda documentado |

Notas de alcance: los envíos de campañas (email/SMS/WhatsApp) se registran como enviados de forma simulada; la IA funciona sin clave mediante lógica local.

## Capas de innovación

- **Precios dinámicos por tienda** (`GET/POST /api/inventory/pricing/?tienda=`): markdown en sobrestock/sin demanda, recargo en escasez; se aplica como `price_override` por tienda sin tocar el catálogo global.
- **Oferta 1:1 y coaching del cajero** (`/api/ai/offer/<cliente>/`): el POS muestra el guion de venta según nivel, riesgo y siguiente oferta.
- **Fraude con aprendizaje continuo**: las alertas que el gerente bloquea/descarta reentrenan una regresión (`train_fraud`) que se mezcla con las reglas.
- **Agente autónomo** (`/api/agent/`): propone campañas, reposiciones y liquidaciones cada día; el gerente aprueba o rechaza.
- **Notificaciones** (`/api/notifications/`): insignia en la barra con alertas, propuestas, pedidos y tickets pendientes.
- **Voz para todos los roles** (Web Speech API): dictar en el asistente (cliente), en la pregunta de BI (gerente/marketing), en el buscador de cliente (caja) y en interacciones CRM.
- **Gemelo digital** (`POST /api/analytics/simulate/`): proyección de demanda/ingresos ante un cambio de precio.
- **Explicabilidad**: recomendaciones, churn y alertas devuelven sus razones.
- **Métricas de calidad** (`/api/analytics/metrics/`): precisión del churn y error del forecast (MAPE).
- **PWA**: `manifest.webmanifest` instalable; el carrito aparcado se recupera desde cualquier dispositivo vía `/api/sales/cart/`.
