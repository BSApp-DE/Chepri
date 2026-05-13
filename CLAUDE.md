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
- `backend/accounts/` — auth module: `api.py` (AuthController with `/auth/register`, `/auth/me`, `/auth/profile`, `/auth/change-password`), `schemas.py` (Pydantic: RegisterSchema, UserSchema)
- `backend/user_management/` — user/group management: `api.py` (UserController at `/users`, GroupController at `/groups`), `schemas.py`

**New Django app convention:** When adding a new top-level `/api/` resource, create a new Django app (`__init__.py`, `schemas.py`, `api.py`), register its controller in `backend/api.py`. `apps.py` is optional — only needed for signals or custom `ready()` hooks.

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

## RBAC / Berechtigungen

Django's eingebautes Groups-&-Permissions-System wird genutzt. Gruppen und Rechte werden über `/api/auth/me` ans Frontend geliefert.

### Backend
- Gruppen und Rechte im Django Admin verwalten (`/admin/`)
- Permissions haben das Format `app_label.codename` (z.B. `accounts.view_report`)
- `user.get_all_permissions()` gibt alle Rechte inkl. Gruppenrechte zurück
- API-Endpoints per Decorator absichern:
  ```python
  from ninja_jwt.authentication import JWTAuth
  from ninja_extra import route
  # Nur eingeloggte User:
  @route.get('/data', auth=JWTAuth())
  # Nur Staff:
  def my_view(self, request):
      if not request.user.is_staff:
          raise HttpError(403, 'Forbidden')
  ```

### Backend-Endpoints

**accounts:**
- `PATCH /api/auth/profile` — E-Mail ändern (JWTAuth)
- `POST /api/auth/change-password` — Passwort ändern (JWTAuth, benötigt `current_password`)

**user_management:**
- `GET /api/users` — alle User auflisten (`auth.view_user` oder is_staff)
- `POST /api/users` — User anlegen (`auth.add_user` oder is_staff)
- `PATCH /api/users/{id}` — User bearbeiten: `is_staff`, `is_active`, `groups` (IDs) (`auth.change_user` oder is_staff)
- `DELETE /api/users/{id}` — User löschen, eigener Account nicht löschbar (`auth.delete_user` oder is_staff)
- `GET /api/groups` — alle Rollen auflisten inkl. Berechtigungen (`auth.view_group` oder is_staff)
- `POST /api/groups` — Rolle anlegen mit Berechtigungen (`auth.add_group` oder is_staff)
- `PATCH /api/groups/{id}` — Rolle bearbeiten: Name + Berechtigungen (`auth.change_group` oder is_staff)
- `DELETE /api/groups/{id}` — Rolle löschen (`auth.delete_group` oder is_staff)
- `GET /api/permissions` — alle vergabbaren Berechtigungen auflisten (`auth.add_group` oder `auth.change_group` oder is_staff); interne Apps (admin, contenttypes, sessions) werden gefiltert

### Frontend-Seiten
- `/profile` — E-Mail + Passwort ändern, Gruppen anzeigen
- `/admin` — Benutzerverwaltung (Tabelle + Edit-Modal), Gruppenübersicht; nur sichtbar/zugänglich wenn Admin-Recht

### Frontend-Store
- `auth.hasPermission('app.codename')` — prüft ein einzelnes Recht
- `auth.hasGroup('Gruppenname')` — prüft Gruppenmitgliedschaft
- `auth.user.is_staff` — prüft Django-Staff-Flag

**Template-Level Guard** (`src/lib/components/PermGuard.svelte`):
```svelte
<!-- Inhalt nur bei Berechtigung anzeigen -->
<PermGuard permission="accounts.view_report">
  <ReportTable />
</PermGuard>

<!-- Mit Fallback -->
<PermGuard group="Redakteure" fallback={noAccessSnippet}>
  <EditButton />
</PermGuard>
```

**Routen-Guard** (in `+page.svelte` oder `+layout.svelte`):
```svelte
import { goto } from '$app/navigation';
import { auth } from '$lib/stores/auth.svelte';

$effect(() => {
  if (auth.initialized && !auth.hasPermission('myapp.view_dashboard')) {
    goto('/');
  }
});
```

## Working with Claude Code

- Whenever a conversation surfaces information useful for this file (stack decisions, conventions, workflow details, architecture clarifications), update `CLAUDE.md` immediately without waiting to be asked.

## Internationalisierung (i18n)

- Bibliothek: **svelte-i18n** (Runtime-basiert, Svelte Store `$_`)
- Sprachen: **DE** und **EN** (leicht erweiterbar)
- Übersetzungsdateien: `frontend/src/lib/i18n/en.json` und `de.json`
- Setup-Modul: `frontend/src/lib/i18n/index.ts` — `setupI18n()` wird in `+layout.ts` (nicht `.svelte`) aufgerufen, danach `await waitLocale()` um Hydration-Fehler zu vermeiden
- Sprachpersistenz: `localStorage` (`locale`-Key), wird in `setupI18n()` wiederhergestellt
- Kein URL-Routing (`/de/`, `/en/`) — Sprachumschalter (DE | EN) sitzt in der Navbar
- Fehlermeldungen: Translation Keys statt fester Strings; API-Detail-Meldungen vom Backend werden direkt angezeigt (kein Frontend-i18n)
- Neue Übersetzungen immer in **beide** JSON-Dateien eintragen

## Frontend component conventions

- **Sveltestrap first**: Use Sveltestrap components (`Navbar`, `Button`, `Card`, `Alert`, `Form`, `Spinner`, …) — never plain HTML if a Sveltestrap equivalent exists
- **Bootstrap utilities**: Use Bootstrap utility classes (`d-flex`, `w-100`, `text-muted`, `mt-3`, …) for layout and spacing
- **Custom CSS only as last resort**: `<style>` blocks only for things Bootstrap cannot express (e.g. `min-height: calc(100vh - 56px)`)
- **Bootstrap Icons**: Use Sveltestrap `<Icon name="…" />` (requires `bootstrap-icons` package, already installed)
- **Reusable components** live in `src/lib/components/`:
  - `FormField.svelte` — `FormGroup` + `Label` + icon-prefixed `input.form-control`; props: `id`, `label`, `type`, `value` (bindable), `placeholder`, `required`, `autocomplete`, `icon`
  - `AuthCard.svelte` — centered Card layout for login/register; prop: `title`, snippet: `children`
  - `PermGuard.svelte` — renders children only if permission/group check passes; props: `permission`, `group`, snippet: `fallback`

## Code conventions

- Frontend uses **Svelte 5 runes** (`$state`, `$derived`, `$effect`) — do not use legacy stores or `writable()`
- Svelte files are forced into runes mode globally via `svelte.config.js`
- Prettier: tabs, single quotes, 100-char line width (configured in `frontend/.prettierrc`)
- German locale and `Europe/Berlin` timezone are set in Django settings