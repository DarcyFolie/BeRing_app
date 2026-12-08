# Une seule image, deux cibles : `prod` (dépendances du lock, code figé dans
# l'image, utilisateur sans droits) et `dev` (outillage de test en plus, code
# monté par docker compose).
FROM python:3.12-slim AS prod

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
RUN useradd --create-home --uid 10001 bering

COPY requirements.lock ./
RUN pip install -r requirements.lock

COPY alembic.ini ./
COPY migrations ./migrations
COPY bering ./bering
COPY deploy/entrypoint.sh ./deploy/entrypoint.sh

USER bering
EXPOSE 8000
CMD ["sh", "deploy/entrypoint.sh"]

FROM prod AS dev
USER root
COPY requirements-dev.txt ./
RUN pip install -r requirements-dev.txt
USER bering
