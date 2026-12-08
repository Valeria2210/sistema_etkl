# Despliegue en AWS

El proyecto está preparado para producción con `docker-compose.prod.yml`:
`web` (nginx sirve el build de React y proxyea `/api`, `/admin`, `/static`) + `backend` (gunicorn) + `worker` (django-q2).

## Opción A — EC2 con Docker (la más simple)

1. **EC2**: instancia Ubuntu 22.04 `t3.medium` (2 vCPU / 4 GB), disco 30 GB.
   - Grupo de seguridad: abre `80` (HTTP) y `22` (SSH). Opcional `443` para HTTPS.
2. En la instancia:
   ```bash
   sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
   sudo usermod -aG docker $USER && newgrp docker
   git clone <tu-repo> sistema_etkl && cd sistema_etkl
   ```
3. Crea el `.env` de producción:
   ```bash
   cp .env.example .env
   ```
   Edita:
   ```
   DJANGO_SECRET_KEY=<larga y aleatoria>
   DJANGO_DEBUG=False
   DJANGO_ALLOWED_HOSTS=<ip-publica-o-dominio>,backend
   CORS_ALLOWED_ORIGINS=http://<ip-publica-o-dominio>
   CSRF_TRUSTED_ORIGINS=http://<ip-publica-o-dominio>
   OPENAI_API_KEY=<tu clave>
   ```
4. Construye y levanta:
   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   ```
5. Datos de demo (opcional):
   ```bash
   docker compose -f docker-compose.prod.yml exec backend python manage.py seed_demo
   docker compose -f docker-compose.prod.yml exec backend python manage.py train_models
   docker compose -f docker-compose.prod.yml exec backend python manage.py schedule_jobs
   ```
6. App disponible en `http://<ip-publica>` · Admin en `http://<ip-publica>/admin/`.

**Clientes reales**: para llevar el Excel, copia el `backend/data_import/` al servidor y ejecuta
`docker compose -f docker-compose.prod.yml exec backend python manage.py import_customers /app/data_import/datos.xlsx`.
La ruta debe existir dentro del contenedor (en prod el código va copiado en la imagen: añade `data_import/` al build o súbela al volumen).

## Instancia de demostración con 1 GiB de RAM

En una `t3.micro`, utiliza `docker-compose.micro.yml` junto con la configuración
de producción. Limita Gunicorn a un proceso con dos hilos y django-q2 a un
proceso de trabajo. También limita los hilos de las librerías numéricas.
La instancia necesita memoria de intercambio; el despliegue del 8 de diciembre
de 2026 utiliza 3 GiB de swap. Esta configuración está destinada a demostraciones
con poca concurrencia.

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.micro.yml build backend
docker compose -f docker-compose.prod.yml -f docker-compose.micro.yml build web
docker tag elite-retail-hub-prod-backend elite-retail-hub-prod-worker
docker compose -f docker-compose.prod.yml -f docker-compose.micro.yml up -d --no-build
```

Usa ambos archivos también al ejecutar posteriores actualizaciones.
El despliegue de `Elite 360 Solutions` está en `/home/ubuntu/elite360`,
en la instancia `i-0cfdeb5a3fd31704a`, con IP pública `18.118.33.27`.
Las contraseñas están únicamente en el `.env` del servidor.
El acceso actual utiliza HTTP y `DJANGO_SECURE_COOKIES=False`.

En una base nueva, importa primero el Excel y ejecuta después `seed_demo`,
para que los identificadores de los clientes de demostración no coincidan
con los del maestro importado. El Excel se transfiere por SSH y se copia
temporalmente al contenedor; no se incluye en Git ni en la imagen.

## Opción B — Con RDS Postgres (recomendado si crece)

1. RDS → PostgreSQL `db.t3.micro` (free tier), red pública o misma VPC.
2. En `.env`: `DATABASE_URL=postgres://usuario:clave@<endpoint-rds>:5432/retail`
3. El `docker-compose.prod.yml` ya monta `env_file` en backend y worker — no hay que cambiar nada más. Las migraciones corren solas al arrancar (`RUN_MIGRATIONS=1`).

## HTTPS (opcional, recomendado)

- Dominio → Elastic IP o ALB con certificado ACM; o Caddy/Traefik delante de `web`.
- Con HTTPS activo pon `DJANGO_SECURE_COOKIES=True` y `DJANGO_HSTS=True`.

## Notas

- **SQLite en producción** funciona para la demo (WAL + volumen EBS), pero para múltiples instancias usa RDS (`DATABASE_URL`).
- El **worker** comparte la misma base; con RDS django-q2 funciona igual sobre el ORM.
- Estáticos del admin: `collectstatic` corre en el entrypoint y whitenoise los sirve.
- No subas el `.env` al repo; en AWS usa Secrets Manager o variables de entorno del task/host.
