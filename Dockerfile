# Stage 1: Build SvelteKit frontend
FROM node:24-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

# Stage 2: Django backend (serves API + built frontend)
FROM python:3.14-slim
WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .
COPY --from=frontend-builder /frontend/build/ /app/frontend_build/

ENV PYTHONUNBUFFERED=1
ENV FRONTEND_BUILD_DIR=/app/frontend_build
ENV DJANGO_SETTINGS_MODULE=backend.settings

EXPOSE 8000

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]