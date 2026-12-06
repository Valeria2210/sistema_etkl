#!/bin/sh
set -e

# Solo el servicio "backend" aplica migraciones; el worker espera a que existan.
if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  python manage.py migrate --noinput
  python manage.py collectstatic --noinput
  python manage.py create_initial_users
fi

exec "$@"
