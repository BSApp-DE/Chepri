# AGENTS.md

This file provides guidance to OpenCode when working with code in this repository.

## Stack

- **Backend:** Python 3.15 + Django 6.1 + Django Ninja 1.7 (REST/OpenAPI) + django-ninja-jwt 5.4
- **Frontend:** SvelteKit 3 + Svelte 5 (runes mode) + TypeScript + Bootstrap 5 / Sveltestrap
- **Database:** SQLite (dev); swap to PostgreSQL/MySQL for production
- **Auth:** JWT access tokens (15 min) + refresh tokens (7 days, rotating)
- **Versions-Pins:** `django-ninja` bleibt < 1.8, solange `django-ninja-extra` (0.31.7) mit 1.8 inkompatibel ist (OpenAPI-Schema → 500). TypeScript bleibt auf 6.x, bis `typescript-eslint`, `svelte-check` und `@sveltejs/kit` TS 7 unterstützen. `svelte-i18n` bekommt per npm-`overrides` ein aktuelles `esbuild` (Audit-Fix).

## Commands

### Backend
```bash
cd backend
source .venv/bin/activate
python manage.py migrate
python manage.py runserver          # http://localhost:8000
python manage.py check              # Django system checks
python manage.py check --deploy     # Production hardening checks (needs DEBUG=False + prod env; must pass)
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
- `backend/users/` — custom `User` model (UUID `sub`, profile fields), avatar upload/serving
- `backend/user_management/` — user/group management: `api.py` (UserController at `/users`, GroupController at `/groups`), `schemas.py`

**New Django app convention:** When adding a new top-level `/api/` resource, create a new Django app (`__init__.py`, `schemas.py`, `api.py`), register its controller in `backend/api.py`. `apps.py` is optional — only needed for signals or custom `ready()` hooks.

### Frontend layout
- SvelteKit 3 config (adapter, compilerOptions) lives **in `vite.config.ts`** via the `sveltekit({...})` plugin options — there is no `svelte.config.js` anymore
- `src/lib/...` imports use the **`#lib`** alias (Kit 3 standard, declared in `package.json` `imports` + `tsconfig.json` `paths`); `$lib` and `$app/environment` no longer exist (`$lib` → `#lib`, `$app/environment` → `$app/env`)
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
docker build -t chepri .
docker run -p 8000:8000 \
  -e SECRET_KEY=changeme \
  -e ALLOWED_HOSTS=localhost \
  -e ALLOW_REGISTRATION=False \
  chepri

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
- `ENABLE_DJANGO_ADMIN` — mounts `/django-admin/` only if `True` (default `False` → 404)
- `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` — strictly from env, no wildcard defaults
- `SECURE_SSL_REDIRECT` (default `True`), `SECURE_PROXY_SSL_HEADER` (e.g. `HTTP_X_FORWARDED_PROTO,https`) — only active when `DEBUG=False`
- `MEDIA_ROOT` — avatar storage (default `backend/media`, outside static root)
- `CORS_ALLOWED_ORIGINS` — add frontend origin in production

In Docker the frontend API URL is hardcoded to `/api` (same origin); the Vite dev server proxies `/api` → `http://localhost:8000` locally so no env var is needed in dev either.

## MFA (Multi-Faktor-Authentifizierung)

MFA ist für alle Benutzer verpflichtend. Der Login-Ablauf ist zweistufig:

1. `POST /api/auth/login` – Credentials prüfen → 6-stelligen PIN per E-Mail senden (oder TOTP wenn konfiguriert) → gibt `{mfa_token, method}` zurück
2. `POST /api/auth/mfa/verify` – PIN/TOTP prüfen → gibt JWT-Tokens zurück

**Methoden:**
- **E-Mail (Standard):** 6-stelliger Code, 5 min gültig, wird per E-Mail gesendet
- **TOTP:** Authenticator-App (z.B. Google Authenticator). Einrichten über `/profile` (QR-Code-Scan)

**DEV:** E-Mails werden in der Konsole ausgegeben (`EMAIL_BACKEND = console.EmailBackend` wenn `DEBUG=True`)

**Django Admin** (`/django-admin/`): Login ebenfalls zweistufig – Credentials → MFA-PIN-Formular im Admin-Stil → Session

**Backend-Modelle (`accounts`):**
- `MFAConfig` – TOTP-Secret pro User (OneToOne)
- `MFAChallenge` – temporäre PIN/TOTP-Challenge (Token ↔ User, method, expires_at)

**TOTP-Endpoints:**
- `POST /api/auth/totp/setup` – Secret generieren, QR-URI zurückgeben
- `POST /api/auth/totp/confirm` – TOTP aktivieren (PIN bestätigen)
- `DELETE /api/auth/totp` – TOTP deaktivieren (fällt auf E-Mail zurück)

**Frontend:**
- `auth.login(username, password)` → setzt `auth.mfaPending = true` + `auth.mfaMethod`
- `auth.verifyMfa(pin)` → schließt Login ab, speichert Tokens
- TOTP-Setup in `/profile` integriert (QR-Code via `qrcode` npm-Paket)

**Env-Variablen (Produktion):**
- `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`
- `DEFAULT_FROM_EMAIL` (default: `noreply@chepri.local`)
- `MFA_APP_NAME` (Name in der Authenticator-App, default: `Chepri`)

## RBAC / Berechtigungen

Django's eingebautes Groups-&-Permissions-System wird genutzt. Gruppen und Rechte werden über `/api/auth/me` ans Frontend geliefert.

### Backend
- Gruppen und Rechte im Django Admin verwalten (`/django-admin/`)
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

## Internationalisierung (i18n)

- Bibliothek: **svelte-i18n** (Runtime-basiert, Svelte Store `$_`)
- Sprachen: **DE** und **EN** (leicht erweiterbar)
- Übersetzungsdateien: `frontend/src/lib/i18n/en.json` und `de.json`
- Setup-Modul: `frontend/src/lib/i18n/index.ts` — `setupI18n()` wird in `+layout.ts` (nicht `.svelte`) aufgerufen, danach `await waitLocale()` um Hydration-Fehler zu vermeiden
- Sprachpersistenz: `localStorage` (`locale`-Key), wird in `setupI18n()` wiederhergestellt
- Kein URL-Routing (`/de/`, `/en/`) — Sprachumschalter (DE | EN) sitzt in der Navbar
- Fehlermeldungen: Translation Keys statt fester Strings; API-Detail-Meldungen vom Backend werden direkt angezeigt (kein Frontend-i18n)
- Neue Übersetzungen immer in **beide** JSON-Dateien eintragen

### i18n-Pflichtregeln — NIEMALS verletzen

> **Kein einziger benutzer-sichtbarer Text darf hart im Code stehen.**

Was übersetzt werden muss:
- Alle sichtbaren Labels, Überschriften, Buttons, Fehlermeldungen, Erfolgsmeldungen
- Alle `placeholder`-Attribute (auch Passwort-Masken wie `"••••••••"` und `"000000"`)
- Alle `alt`-Attribute bei funktionalen Bildern (z.B. QR-Code)
- Alle `aria-label`-/`title`-Attribute, die als Text sichtbar oder vorgelesen werden
- Alle `confirm()`-Dialoge
- Interpolierte Strings mit Zahlen oder Namen

Was **nicht** übersetzt werden muss:
- Produktname (`Chepri`) in der Navbar-Brand
- Reine Unicode-Füllzeichen als visuelle Indikatoren (`—`, `…`) ohne Sinngehalt
- Klassen, IDs, `autocomplete`-Werte, technische HTML-Attribute

Muster:
```svelte
<!-- FALSCH -->
<Button>Speichern</Button>
<input placeholder="••••••••" />
<span>{count} Berechtigungen</span>

<!-- RICHTIG -->
<Button>{$_('admin.save')}</Button>
<input placeholder={$_('profile.password_placeholder')} />
<span>{$_('admin.permissions_count', { values: { count } })}</span>
```

Neuen Text hinzufügen:
1. Key in `en.json` **und** `de.json` eintragen — niemals nur in eine Datei
2. Namensschema: `seite.schlüssel` (z.B. `admin.permissions_count`)
3. Interpolation: `"{count} Berechtigungen"` mit `{ values: { count } }`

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

## Security Rules (non-negotiable)

Diese Regeln gelten für JEDEN generierten Code ohne Ausnahme. Bei Unsicherheit
lieber nachfragen als eine unsichere Implementierung vorschlagen.

- **Kein Raw-SQL** — ausschließlich Django ORM oder parametrisierte Queries
- **Keine Secrets im Code** — SECRET_KEY, Passwörter, API-Keys gehören in `.env`, nie in den Code oder Kommentare
- **Jeder neue API-Endpoint** braucht explizit `auth=JWTAuth()` — niemals vergessen
- **Berechtigungsprüfung** vor jedem Datenzugriff — `is_staff` oder Permission-Check
- **Pydantic-Schemas** für alle Benutzereingaben auf Django-Seite — keine ungefilterten Daten
- **CORS** nie auf `*` setzen — nur explizite Origins in `CORS_ALLOWED_ORIGINS`
- **MFA-Pflicht** darf nicht umgangen werden — kein Endpoint darf den MFA-Schritt überspringen
- **IDOR verhindern** — bei Objektzugriffen immer prüfen ob der anfragende User der Eigentümer ist
- **`DEBUG=True`** niemals in produktionsrelevantem Code vorschlagen
- **Passwörter** nur mit Django's `make_password` / `check_password` — niemals selbst hashen

Nach jeder Implementierung: Rufe den @security Subagenten auf um die Änderungen zu prüfen.

## Custom User-Modell & Avatar (Issue #2)

- `AUTH_USER_MODEL = 'users.User'` (`backend/users/`, `AbstractUser`). Immer `get_user_model()` bzw. `settings.AUTH_USER_MODEL` verwenden, nie `django.contrib.auth.models.User`.
- Felder: `sub` (UUID, unveränderlich, `editable=False`, OIDC-`sub`, in keinem Schema änderbar), `display_name`, `locale` (`de`/`en`), `avatar`, plus `first_name`/`last_name`/`email`.
- E-Mail ist case-insensitiv eindeutig (`UniqueConstraint(Lower('email'))`, leere E-Mails ausgenommen); Code prüft mit `email__iexact`.
- Migrationen wurden bei Einführung neu aufgesetzt; ein bestehendes Dev-`db.sqlite3` muss gelöscht werden.
- `/api/auth/me` liefert `sub`, Profilfelder und `avatar_url`.
- **Avatar:** `POST`/`DELETE /api/me/avatar` (JWT), `GET /api/users/{sub}/avatar` (öffentlich). Regeln (`users/avatar.py`): max. 2 MB (Middleware prüft `Content-Length` vorab, danach begrenztes Lesen), Typ per Inhalt (Pillow `verify()`), nur JPEG/PNG/WebP (kein SVG/GIF/animiert), max. 4096×4096 (`MAX_IMAGE_PIXELS`), Re-Encode zu 256×256-WebP (Center-Crop) ohne Metadaten, zufälliger Dateiname `uuid4().hex.webp`. Auslieferung nur über die View mit `image/webp`, `nosniff`, `inline`, Cache-Header.
- `MEDIA_ROOT` (Env `MEDIA_ROOT`, Default `backend/media`) liegt außerhalb von Static-/Whitenoise-Root; in Docker auf ein Volume legen.
- Tests: `DEBUG=True python manage.py test users`

## Branch-Workflow

- `main` ist geschützt: kein direkter Push, Änderungen nur per Pull Request.
- `DEV` ist der Arbeits-Branch. Tickets werden auf `DEV` umgesetzt (bei Bedarf kurzlebige Feature-Branches von `DEV`).
- Nach jedem abgeschlossenen Feature: Pull Request `DEV` → `main` (`gh pr create --base main --head DEV`).

## Issue-Tracker

- Issues liegen auf **GitHub** (`BSApp-DE/Chepri`) und werden **ausschließlich über die GitHub CLI `gh`** gelesen und bearbeitet (kein Codeberg/Forgejo-MCP).
- Lesen: `gh issue list`, `gh issue view <nr> --comments`
- Anlegen/Kommentieren: `gh issue create --body-file <datei> --label …`, `gh issue comment <nr> --body-file <datei>`
- Labels: Features `AI-GEN` + `FEATURE`; Security-Funde `security` + `AI-GEN` + Schweregrad
- **README.md pflegen:** Jede Ticket-Umsetzung aktualisiert `README.md` (Features, Setup, Env-Variablen, Befehle, Projektstruktur).
- **Review-Label:** Nach abgeschlossener Implementierung eines Tickets wird das Label `IN REVIEW` gesetzt (`gh issue edit <nr> --add-label "IN REVIEW"`). Das Issue bleibt offen, bis der Nutzer es nach dem Review schließt.

## Working with OpenCode

- Whenever a conversation surfaces information useful for this file, update `AGENTS.md` immediately without waiting to be asked.
- **Fachliche Informationen** (Domänenregeln, Berechnungslogik, Exportformate, Prozessbeschreibungen) gehören in **[fachlichkeit.md](fachlichkeit.md)** — dort automatisch ergänzen, sobald sie im Chat auftauchen.
- **Planung vor Umsetzung:** Vor jeder Implementierung zuerst kurz und knapp erklären, wie die Umsetzung geplant ist. Erst nach ausdrücklicher Genehmigung beginnen.
- **Security-Review nach jeder Umsetzung:** Nach dem Implementieren eines Features den @security Subagenten aufrufen oder `/security-check` ausführen — vor dem git commit.

## Security-Baseline (Issue #1)

- `SECRET_KEY` ist bei `DEBUG=False` Pflicht; fehlend oder bekannter Platzhalter → `ImproperlyConfigured`.
- Passwörter: Argon2 (PBKDF2 nur zum Verifizieren/Upgrade beim Login), Mindestlänge 12.
- Cookies: `chepri_session` (HttpOnly, Lax, Secure in Prod), `chepri_csrftoken` (JS-lesbar für SPA-Header).
- Header (Prod): HSTS, nosniff, Referrer-Policy, X-Frame-Options DENY, COOP same-origin, CSP (`SECURE_CSP`), Permissions-Policy (`backend/middleware.py`, WebAuthn bleibt erlaubt).
- CSP: kein `unsafe-inline`; das Inline-Bootstrap-Script des SPA-Builds wird in `spa_index` (`backend/urls.py`) per SHA-256-Hash erlaubt. `form-action` muss später OIDC-Redirect-URIs erlauben.
- `check --deploy`: W021 (HSTS-Preload) ist bewusst silenced (Preload ist praktisch irreversibel).
- Tests: `DEBUG=True python manage.py test backend`
