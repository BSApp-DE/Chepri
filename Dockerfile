# Stage 1: Build SvelteKit frontend
FROM node:26-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

# Stage 2: Django backend (serves API + built frontend)
FROM python:3.15-slim
WORKDIR /app

# Debian-Sicherheitsupdates einspielen: das Basis-Image hinkt den Fixes oft hinterher (z. B.
# shadow-utils/login.defs/passwd, Trivy-Fund). Bei jedem Build neu, Paketlisten danach entfernt.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
# pip/setuptools stammen veraltet aus dem Basis-Image (setuptools CVE-2025-47273, pip vendort
# eigene Paketkopien); zur Laufzeit werden sie nicht gebraucht. Nach dem requirements-Install
# entfernen statt upgraden (verkleinert zudem die Angriffsfläche).
RUN pip install --no-cache-dir -r requirements.txt \
    && pip uninstall -y pip setuptools wheel

COPY backend/ .
COPY --from=frontend-builder /frontend/build/ /app/frontend_build/

ENV PYTHONUNBUFFERED=1
ENV FRONTEND_BUILD_DIR=/app/frontend_build
ENV DJANGO_SETTINGS_MODULE=backend.settings

EXPOSE 8000

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Run as non-root (Trivy DS-0002). Writable: SQLite DB and its journal (data; SQLITE_PATH),
# collectstatic output (staticfiles) and avatar/logo uploads (media; mount a volume there).
RUN useradd --system --uid 10001 --user-group --no-create-home chepri \
    && mkdir -p /app/data /app/media /app/staticfiles \
    && chown -R chepri:chepri /app
USER chepri

ENTRYPOINT ["/entrypoint.sh"]