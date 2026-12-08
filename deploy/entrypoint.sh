#!/bin/sh
# Applique les migrations, puis démarre l'API.
#
# Un seul processus uvicorn, à dessein : la file de tâches et les appels au
# modèle sont asynchrones, un processus suffit largement au MVP et le VPS
# (4 Go, partagé avec Bhoa) n'a pas de mémoire à offrir à des copies.
set -e

alembic upgrade head

if [ "${APP_ENV:-dev}" = "dev" ]; then
  exec uvicorn bering.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir bering
fi

exec uvicorn bering.main:app --host 0.0.0.0 --port 8000 \
  --proxy-headers --forwarded-allow-ips="*" --no-server-header
