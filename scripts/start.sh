#!/bin/sh
# Arranque del contenedor: migraciones, admin inicial (opcional) y servidor.
set -e

alembic upgrade head

# Crea o promueve el admin solo si ambas variables existen (es idempotente).
if [ -n "$ADMIN_EMAIL" ] && [ -n "$ADMIN_PASSWORD" ]; then
  python -m scripts.create_admin
fi

# Render (y otros hostings) asignan el puerto en $PORT; en local se usa 8000.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
  --proxy-headers --forwarded-allow-ips "*"
