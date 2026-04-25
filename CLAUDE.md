# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Stack

- **Backend:** Django 6 + Django Ninja (REST/OpenAPI) + django-ninja-jwt
- **Frontend:** SvelteKit 2 + Svelte 5 (runes mode) + TypeScript + Bootstrap 5 / Sveltestrap
- **Database:** SQLite (dev); swap to PostgreSQL/MySQL for production
- **Auth:** JWT access tokens (15 min) + refresh tokens (7 days, rotating)

## Commands

### Backend
```bash
cd backend
source .venv/bin/activate
python manage.py migrate
python manage.py runserver          # http://localhost:8000
python manage.py check              # Django system checks
python manage.py test accounts      # Run accounts app tests
python manage.py test accounts.tests.MyTestCase  # Run a single test class
```

### Frontend
```bash
cd frontend
npm run dev        # http://localhost:5173
npm run build
npm run check      # TypeScript + Svelte type checking
npm run lint       # Prettier + ESLint (check only)
npm run format     # Auto-format
```

API docs (Swagger UI): `http://localhost:8000/api/docs`

## Architecture

### Backend layout
- `backend/backend/` — project config: `settings.py`, `urls.py` (routes `/api/` and `/admin/`)
- `backend/api.py` — central `NinjaExtraAPI` instance; registers JWT controller and all app controllers here
- `backend/accounts/` — auth module: `api.py` (AuthController with `/auth/register`, `/auth/me`), `schemas.py` (Pydantic: RegisterSchema, UserSchema)

Adding a new Django app: create the app, add an `api.py` with a `ControllerBase` subclass, register it in `backend/api.py`.

### Frontend layout
- `src/lib/api/client.ts` — low-level `HTTPClient`; throws `APIError` on non-2xx
- `src/lib/api/auth.ts` — typed wrappers: `login`, `register`, `me`, `refresh`
- `src/lib/stores/auth.svelte.ts` — `AuthStore` (Svelte 5 runes); persists tokens to `localStorage`, exposes `login`, `register`, `logout`, `refresh`
- `src/lib/config.ts` — reads `PUBLIC_API_URL` and `PUBLIC_ALLOW_REGISTRATION` from env
- `src/routes/` — file-based routing; `+layout.svelte` initializes auth state and renders navbar

### Auth flow
Login/register → `authApi` → Django Ninja endpoint → JWT token pair → stored in `AuthStore` → attached as `Authorization: Bearer <token>` on subsequent requests via `HTTPClient`.

## Docker

The app runs as a single container: Django serves both the REST API and the SvelteKit SPA.

```bash
docker build -t webapp .
docker run -p 8000:8000 \
  -e SECRET_KEY=changeme \
  -e ALLOWED_HOSTS=localhost \
  -e ALLOW_REGISTRATION=False \
  webapp

# Or with docker-compose:
docker compose up --build
```

**Build flow:** Node (stage 1) builds the SvelteKit static files → Python image (stage 2) runs Django. The frontend `build/` directory is copied to `/app/frontend_build/` and served by whitenoise from the root URL. Django's catch-all view (`urls.py`) serves `index.html` for SPA routes. Django admin static files are served at `/static/` (collected on startup).

**`ALLOW_REGISTRATION`** (default `False`) is read by Django at runtime and exposed via `GET /api/config` so the frontend can show/hide the Register link without a rebuild.

## Environment

Copy `.env.example` to `.env` in the repo root. Key variables:
- `SECRET_KEY` — Django secret key
- `DEBUG` — `True` in dev, `False` in prod
- `ALLOW_REGISTRATION` — set to `False` to disable public sign-up
- `CORS_ALLOWED_ORIGINS` — add frontend origin in production

In Docker the frontend API URL is hardcoded to `/api` (same origin); the Vite dev server proxies `/api` → `http://localhost:8000` locally so no env var is needed in dev either.

## Code conventions

- Frontend uses **Svelte 5 runes** (`$state`, `$derived`, `$effect`) — do not use legacy stores or `writable()`
- Svelte files are forced into runes mode globally via `svelte.config.js`
- Prettier: tabs, single quotes, 100-char line width (configured in `frontend/.prettierrc`)
- German locale and `Europe/Berlin` timezone are set in Django settings