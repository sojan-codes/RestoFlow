# Two images from one file: "app" runs Django, the worker and the scheduler, and "proxy" is
# Caddy with the built frontend. Build from the project folder:
#   docker compose -f deploy/compose.yaml build

FROM node:24-alpine AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY deploy/Caddyfile /deploy/Caddyfile
RUN npm run build

FROM caddy:2-alpine AS proxy
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=frontend /src/dist /srv/frontend

FROM python:3.14-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_SETTINGS_MODULE=config.settings.prod
WORKDIR /app
COPY backend/requirements/base.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
# The app never runs as root, and can write only to its two folders for files.
RUN useradd --uid 10001 --no-create-home app \
  && mkdir -p /files/public /files/private && chown -R app /files && chmod 700 /files/private
USER app
EXPOSE 8000
# Quiet about requests: the proxy logs each of them already, as JSON and without secrets.
CMD ["daphne", "--verbosity", "0", "--bind", "0.0.0.0", "--port", "8000", "--no-server-name", "config.asgi:application"]
