# AGENTS.md

This file provides guidance to OpenCode when working with code in this repository.

## Stack

- **Backend:** Python 3.15 + Django 6.1 + Django Ninja 1.7 (REST/OpenAPI) + django-allauth 65 (Session-Cookie + CSRF, Headless)
- **Frontend:** SvelteKit 3 + Svelte 5 (runes mode) + TypeScript + Bootstrap 5 / Sveltestrap
- **Database:** SQLite (dev); swap to PostgreSQL/MySQL for production
- **Auth:** django-allauth headless (Session-Cookie 12 h + CSRF), kein JWT; MFA Pflicht (TOTP/Passkey)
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
- `backend/api.py` — central `NinjaExtraAPI` instance; registers all app controllers (default auth: `session_auth`) here
- `backend/accounts/` — auth module: `api.py` (AuthController with `/auth/me`, `/auth/profile`), `adapters.py` (AccountAdapter/MFAAdapter), `auth.py` (`session_auth`), `schemas.py` (Pydantic: RegisterSchema, UserSchema)
- `backend/users/` — custom `User` model (UUID `sub`, profile fields), avatar upload/serving
- `backend/apps_registry/` — App-Verwaltung (Clients, Gruppenbeschränkung, App-Rollen, Owner, Logo), siehe Abschnitt App-Verwaltung
- `backend/audit/` — Audit-Log (append-only) + Sicherheits-Mails, siehe Abschnitt Audit-Log
- `backend/oidc/` — OIDC-Provider-Adapter (`adapter.py`: Claims, Zugriffs-Hook) + Tests; Policy-Middleware in `backend/middleware.py`
- `backend/user_management/` — user/group management: `api.py` (UserController `/users`, GroupController `/groups`, PermissionController), `perms.py`, `schemas.py`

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
Login/Signup/MFA → allauth headless (`/api/_allauth/browser/v1/…`) → Session-Cookie (HttpOnly) → CSRF-Header `X-CSRFToken` auf unsicheren Methoden → Ninja-Endpoints mit `session_auth` (siehe Abschnitt Authentifizierung & MFA). Frontend-Anbindung folgt in separatem Ticket.

## Docker

The app runs as a single container: Django serves both the REST API and the SvelteKit SPA.

```bash
docker build -t chepri .
docker run -p 8000:8000 \
  -e SECRET_KEY=changeme \
  -e ALLOWED_HOSTS=localhost \
  -e ALLOW_REGISTRATION=True \
  chepri

# Or with docker-compose:
docker compose up --build
```

**Build flow:** Node (stage 1) builds the SvelteKit static files → Python image (stage 2) runs Django. The frontend `build/` directory is copied to `/app/frontend_build/` and served by whitenoise from the root URL. Django's catch-all view (`urls.py`) serves `index.html` for SPA routes. Django admin static files are served at `/static/` (collected on startup).

**`ALLOW_REGISTRATION`** (default `True` since Issue #40 – `False` is the kill switch) is read by Django at runtime and exposed via `GET /api/config` so the frontend can show/hide the Register link without a rebuild.

## Environment

Copy `.env.example` to `.env` in the repo root. Key variables:
- `SECRET_KEY` — Django secret key
- `DEBUG` — `True` in dev, `False` in prod
- `ALLOW_REGISTRATION` — default `True` (registration open); `False` = kill switch
- `ENABLE_DJANGO_ADMIN` — mounts `/django-admin/` only if `True` (default `False` → 404)
- `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` — strictly from env, no wildcard defaults
- `SECURE_SSL_REDIRECT` (default `True`), `SECURE_PROXY_SSL_HEADER` (e.g. `HTTP_X_FORWARDED_PROTO,https`) — only active when `DEBUG=False`
- `MEDIA_ROOT` — avatar storage (default `backend/media`, outside static root)
- `CORS_ALLOWED_ORIGINS` — add frontend origin in production
- `TRUSTED_PROXY_COUNT` — Anzahl vertrauenswürdiger Reverse-Proxys vor Django (Default `0` = `X-Forwarded-For` wird ignoriert); bestimmt die Client-IP für Rate-Limits und Audit-Log
- `CHEPRI_ISSUER`, `OIDC_PRIVATE_KEYS_FILE` | `OIDC_PRIVATE_KEY` — OIDC-Provider (Pflicht bei `DEBUG=False`, siehe Abschnitt OpenID Connect Provider)

In Docker the frontend API URL is hardcoded to `/api` (same origin); the Vite dev server proxies `/api` → `http://localhost:8000` locally so no env var is needed in dev either.

## Authentifizierung & MFA (django-allauth, Issue #3)

allauth (`account`, `mfa`, `usersessions`, `headless`) ist das einzige Auth-Fundament. JWT und das frühere selbstgebaute MFA (`MFAConfig`, `MFAChallenge`, `/auth/login`, `/auth/mfa/verify`, `/auth/totp/*`, MFA-Admin-Site) sind entfernt. **Es gibt keine Tokens im Browser**: Session-Cookie `chepri_session` (HttpOnly) + CSRF-Header `X-CSRFToken` (Cookie `chepri_csrftoken`).

**Headless-API** (same-origin, nur Client `browser`, `HEADLESS_ONLY=True`): `/api/_allauth/browser/v1/…`
- `auth/signup`, `auth/email/verify` (E-Mail-Code, Pflicht), `auth/login`, `auth/session` (GET/DELETE = Logout), `auth/password/request|reset`
- `auth/2fa/authenticate`, `auth/reauthenticate`, `auth/webauthn/login|signup|authenticate`
- `account/authenticators/totp`, `…/recovery-codes`, `…/webauthn`, `account/password/change`, `account/email`
- `HEADLESS_FRONTEND_URLS`: `/verify-email/{key}`, `/reset-password/{key}`, `/signup`

**Regeln (`settings.py`, `accounts/adapters.py`, `accounts/auth.py`):**
- Login mit E-Mail oder Benutzername; `ACCOUNT_EMAIL_VERIFICATION=mandatory` per Code; `ACCOUNT_PREVENT_ENUMERATION=True`; `ACCOUNT_REAUTHENTICATION_REQUIRED=True`.
- Registrierung standardmäßig offen (`ALLOW_REGISTRATION`, Default `True`; `False` = Notaus, geprüft in `AccountAdapter.is_open_for_signup`); `GET /api/config` liefert denselben Wert. Der CI-Smoke-Test startet bewusst mit `False` (prüft den Notaus).
- MFA: TOTP, WebAuthn/Passkeys (User Verification **required**, RP-ID aus `WEBAUTHN_RP_ID`), Recovery-Codes (nur einmal anzeigen); `MFA_TRUST_ENABLED=False`.
- **MFA ist Pflicht:** Passwort-Login ohne eingerichteten Faktor wird mit 403 `mfa_required` abgelehnt (Ausnahme: frisch registrierter Nutzer darf einmal eine Session starten, um einen Faktor einzurichten). Solange kein Faktor existiert, lehnt `session_auth` alle geschützten `/api/*`-Endpoints ab; nur `GET /api/auth/me` (liefert `mfa_enabled`) geht.
- Sessions: 12 h (`SESSION_COOKIE_AGE`), nicht beim Schließen verwerfen, Session-Key rotiert beim Login (allauth), `usersessions` mit `USERSESSIONS_TRACK_ACTIVITY=True`.
- Rate-Limits (`ACCOUNT_RATE_LIMITS`): login 10/min/IP · login_failed 5/5 min je IP und je Key · signup 20/min/IP · reset_password 20/min/IP + 5/min/Key · reset_password_from_key 20/min/IP · confirm_email 1/3 min/Key · change_password 5/min/User · manage_email 10/min/User · reauthenticate 10/5 min/User. Braucht einen geteilten Cache (bei mehreren Workern Redis/DB-Cache konfigurieren).
- **DEV:** E-Mails (Codes) landen in der Konsole (`DEBUG=True`).

**Env:** `WEBAUTHN_RP_ID` (Default `localhost`; in Produktion die registrierbare Domain, z.B. `chepri.example.com`), `ALLOW_REGISTRATION`, `EMAIL_*`, `DEFAULT_FROM_EMAIL`.

**Frontend:** Die UI-Migration (Session-Cookie-Client statt JWT) ist ein separates Ticket; der alte Frontend-Login ist bis dahin defekt.

## OpenID Connect Provider (Issue #10)

`allauth.idp.oidc` (`pip: django-allauth[idp-oidc]`; zusätzlich `requests`, weil allauth es unbedingt importiert) ist der OIDC-Provider; URLs liegen im Root (`backend/urls.py`, **vor** dem SPA-Catch-all): `/.well-known/openid-configuration`, `/.well-known/jwks.json`, `/identity/o/authorize|logout`, `/identity/o/api/token|userinfo|revoke|introspect`.

- **Clients** werden über die App-Verwaltungs-API (`/api/apps`) oder im Django-Admin angelegt (Modell `allauth_idp_oidc.Client`); DCR, CIMD und Device-Flow sind aus (Device-Endpunkte → 404).
- **Settings (`settings.py`):** JWT-Access-Tokens 900 s, ID-Token 300 s, Auth-Code 60 s, rotierende Refresh-Tokens (30 Tage absolut ab Ausgabe/Rotation), Scopes `openid profile email groups roles offline_access`, Introspection nur confidential (`client_secret_basic|post`, kein Cross-Client). `LOGIN_URL=/login` → Authorize leitet anonyme Nutzer auf `/login?next=<authorize-url>`; das Frontend folgt Backend-Pfaden (`/identity/`, `/.well-known/`) per Full-Page-Navigation (`utils/next.ts: followNext`).
- **Policy (`backend/middleware.py: OIDCAuthorizeHardeningMiddleware`):** `response_type=code` Pflicht, PKCE **S256 für alle Clients** (allauth erzwingt es nur für public Clients), `plain`/implicit/hybrid → 400, Token-Endpoint nur `authorization_code` + `refresh_token`, Zugriffs-Hook `ChepriOIDCAdapter.is_user_allowed` (aktive Nutzer + Gruppenbeschränkung der App). Fehler werden lokal gerendert, nie an eine ungeprüfte `redirect_uri` geschickt. Nach Consent-/Logout-POST wird die Origin der von allauth validierten Redirect-URI **nur für diese Response** in die CSP `form-action` aufgenommen.
- **Claims (`oidc/adapter.py`):** `sub` = `User.sub` (UUID); `profile`: `name` (display_name), `given_name`, `family_name`, `preferred_username` (E-Mail), `picture` (absolute Avatar-URL), `locale`; `email`: `email`, `email_verified`; `groups`: Gruppennamen; `roles`: App-Rollen für diesen Client (`get_app_roles`, direkt + via Gruppe).
- **Env:** `CHEPRI_ISSUER` (Pflicht bei `DEBUG=False`, `https://…`, ohne Slash am Ende), `OIDC_PRIVATE_KEYS_FILE` (JSON-Liste, bevorzugt; als Secret mounten) oder `OIDC_PRIVATE_KEY` (einzelnes PEM, `\n` erlaubt). Ohne Key startet Prod nicht. DEV: Key wird automatisch in `backend/.oidc-dev-key.pem` (git-ignoriert) erzeugt.
- **Signing-Key erzeugen (RSA 3072; allauth signiert ausschließlich RS256):**
  ```bash
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out oidc-key.pem
  python - <<'PY'   # → oidc-keys.json
  import json, datetime
  print(json.dumps([{"pem": open("oidc-key.pem").read(), "issued_at": datetime.datetime.now(datetime.UTC).isoformat()}]))
  PY
  ```
- **Key-Rotation:** neuen Key erzeugen und mit neuerem `issued_at` (optional `not_before` in der Zukunft = vorab in der JWKS veröffentlicht) **zusätzlich** in `OIDC_PRIVATE_KEYS_FILE` aufnehmen; es signiert immer der zuletzt ausgestellte, bereits aktive Key. Den alten Key mit `expires_at` (≥ Access-Token-Lebensdauer + JWKS-Cache `3600 s` nach dem Wechsel) versehen und danach entfernen. Getestet in `oidc/tests.py`.
- **Offene Punkte (Follow-up-Issue):** Refresh-Grace-Window/Familien-Widerruf bei Reuse (allauth löscht das alte Token bei Rotation, kein Hook) und `typ: at+jwt` im Access-Token-Header (allauth setzt `JWT`, kein Hook).
- Tests: `DEBUG=True python manage.py test oidc` (Discovery, JWKS, Code+PKCE, Token, Userinfo, Refresh, Revocation, Introspection, Logout, Policy, Key-Rotation).
- **Integrationsanleitung (Issue #19):** `docs/integration.md` (DE) – Registrierung, Claims, Authlib-Login, BFF + verschlüsseltes Refresh-Token, Background-Refresh, Back-Channel-Receiver, RFC-9068-Validierung, RP-Logout, SvelteKit, Security-Checkliste. Bei Änderungen am Provider-Verhalten mitpflegen.

## App-Verwaltung (Issue #11)

App `backend/apps_registry/`: `ClientProfile` (OneToOne → allauth `Client`: `display_name`, `description`, `launch_url`, `logo`, `show_in_portal`, `restrict_to_groups`, `owners`, `offline_grace_hours`, `backchannel_logout_uri`), `AppRole`, `AppRoleAssignment` (DB-Check: genau ein Ziel user **oder** group). Permission `apps_registry.manage_all_clients` (Daten-Migration legt Gruppe `Chepri-Admins` an). `perms.can_manage(user, profile)` = Permission oder Owner; **jeder** Endpoint prüft es (`get_profile`), Unberechtigte und unbekannte IDs bekommen einheitlich 404 (kein ID-Orakel); Admin-only-Aktionen → 403. `{id}` = allauth-Client-ID (String).

- `GET/POST /api/apps` (POST nur Admin; Antwort enthält `client_secret` **einmalig**, bei public `null`), `GET/PATCH/DELETE /api/apps/{id}` (DELETE nur Admin)
- `POST /api/apps/{id}/rotate-secret` (Secret einmalig, gehasht gespeichert; nur confidential; Audit-Log `chepri.audit`)
- `PUT …/redirect-uris`, `PUT …/post-logout-redirect-uris` — exakt, https (`http://localhost` nur bei `DEBUG`), keine Wildcards/Fragmente/Userinfo/Whitespace, max. 20 (`validators.py`)
- `PUT …/owners` (nur Admin), `PUT …/access-groups` (leer = alle aktiven Nutzer)
- `GET/POST …/roles`, `PATCH/DELETE …/roles/{role_id}`, `PUT …/roles/{role_id}/assignments` (`user_ids`, `group_ids`; Rolle immer über die App gescopt)
- `POST/DELETE …/logo`, `GET …/logo` (öffentlich): gemeinsame Pipeline `users/avatar.py: process_image` (max. 1 MB, nur JPEG/PNG/WebP, Re-Encode WebP, max. 512 px, kein Crop, zufälliger Name; Upload-Limit in `AvatarUploadLimitMiddleware`)
- Clients werden serverseitig hart konfiguriert (Scopes, Grants `authorization_code`+`refresh_token`, Response-Type `code`, keine Wildcards, Consent an).
- **OIDC-Anbindung:** `ChepriOIDCAdapter.is_user_allowed` erzwingt `restrict_to_groups` (Authorize-GET; zusätzlich Refresh-Grant in `OIDCAuthorizeHardeningMiddleware` → `invalid_grant`); `roles`-Claim = direkte + Gruppen-Rollen nur für den anfragenden Client.
- Tests: `DEBUG=True python manage.py test apps_registry`

## RBAC / Berechtigungen

Django's eingebautes Groups-&-Permissions-System wird genutzt. Gruppen und Rechte werden über `/api/auth/me` ans Frontend geliefert.

### Backend
- Gruppen und Rechte in der Chepri-Admin-Oberfläche (`/admin/groups`) oder im Django Admin (`/django-admin/`) verwalten
- Permissions haben das Format `app_label.codename` (z.B. `accounts.view_report`)
- `user.get_all_permissions()` gibt alle Rechte inkl. Gruppenrechte zurück
- API-Endpoints per Decorator absichern:
  ```python
  from accounts.auth import session_auth
  from ninja_extra import route
  # Nur eingeloggte User:
  @route.get('/data', auth=session_auth)
  # Nur Staff:
  def my_view(self, request):
      if not request.user.is_staff:
          raise HttpError(403, 'Forbidden')
  ```

### Backend-Endpoints

**accounts:**
- `GET /api/auth/me` — aktueller User inkl. `mfa_enabled` (Session, auch ohne MFA)
- `PATCH /api/auth/profile` — Anzeigename, Vor-/Nachname, Sprache (session_auth); E-Mail/Passwort ändern über allauth headless (`account/email`, `account/password/change`)

**user_management** (`backend/user_management/`, Issue #13; Rechte = Django-Permission **oder** Mitglied in `Chepri-Admins`, `is_staff` zählt nicht; Permissions heißen wegen Custom-User `users.view_user|add_user|change_user|delete_user`, Gruppen `auth.*_group`; `perms.py`):
- `GET /api/users?q=&page=&page_size=&group=` — paginiert (max. 100), Suche über E-Mail/Username/Namen; Antwort mit `sub` (keine numerische ID), `email_verified`, Gruppen, `mfa_methods`, `last_login`, `app_roles` (direkt + via Gruppe)
- `POST /api/users` — Nutzer ohne Passwort anlegen (E-Mail, Name, Sprache, Gruppen); Einladung = Passwort-setzen-Link per E-Mail (`request_password_reset`)
- `GET/PATCH/DELETE /api/users/{sub}` — PATCH: Namen, Sprache, `is_active`, `groups`
- `POST /api/users/{sub}/deactivate` — `is_active=False`, beendet alle `usersessions`-Sitzungen, löscht alle OIDC-Tokens (Access-JWTs leben bis zu 900 s weiter, Refresh ist sofort weg)
- `POST /api/users/{sub}/reset-mfa` — löscht alle Authenticators + Sitzungen; verlangt frische Admin-Reauth (`did_recently_reauthenticate`), sonst 401 `{"detail":"reauth_required","flows":[…]}` (Frontend: `adminApi.resetMfa` + `reauth.guarded`); Audit-Log `chepri.audit`
- `POST /api/users/{sub}/resend-verification` — sendet die Einladung (Passwort-Link) erneut; die E-Mail-Code-Verifizierung ist an die Browser-Session der Person gebunden und läuft beim nächsten Login automatisch
- Schutz: nie sich selbst deaktivieren/löschen/MFA zurücksetzen; letzter aktiver Chepri-Admin nicht entfernbar (`last_admin`); Mitgliedschaft in `Chepri-Admins` und die Gruppe selbst (kein Löschen/Umbenennen) nur durch Chepri-Admins
- `GET/POST /api/groups`, `PATCH/DELETE /api/groups/{id}`, `GET/PUT /api/groups/{id}/members` (`user_subs`)
- `GET /api/permissions` — nur zuweisbare Rechte (`users.*_user`, `auth.*_group`, `apps_registry.manage_all_clients`); allauth/oidc/Session-Interna werden nicht ausgeliefert
- Tests: `DEBUG=True python manage.py test user_management`

### Frontend-Seiten
- `/profile` — E-Mail + Passwort ändern, Gruppen anzeigen
- `/admin/users` (Tabelle mit Avatar, E-Mail+Verifiziert-Badge, Gruppen, MFA, Letzter Login, Suche, Pagination; Edit-Modal mit Profil, Gruppen, App-Rollen und bestätigten Aktionen Deaktivieren / MFA zurücksetzen / Einladung erneut senden / Löschen), `/admin/groups` (Gruppen anlegen/bearbeiten/löschen, Rechte, Mitglieder); `/admin` leitet um; Sichtbarkeit über `utils/adminAccess.ts: can()` (Permission oder `Chepri-Admins`)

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
- **Jeder neue API-Endpoint** braucht `auth=session_auth` oder strenger (Default der API); `auth=None` nur bewusst für öffentliche Endpoints (Allowlist-Test in `accounts/tests.py`) — niemals vergessen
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
- **Avatar:** `POST`/`DELETE /api/me/avatar` (Session), `GET /api/users/{sub}/avatar` (öffentlich). Regeln (`users/avatar.py`): max. 2 MB (Middleware prüft `Content-Length` vorab, danach begrenztes Lesen), Typ per Inhalt (Pillow `verify()`), nur JPEG/PNG/WebP (kein SVG/GIF/animiert), max. 4096×4096 (`MAX_IMAGE_PIXELS`), Re-Encode zu 256×256-WebP (Center-Crop) ohne Metadaten, zufälliger Dateiname `uuid4().hex.webp`. Auslieferung nur über die View mit `image/webp`, `nosniff`, `inline`, Cache-Header.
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
- CSP: kein `unsafe-inline`; das Inline-Bootstrap-Script des SPA-Builds wird in `spa_index` (`backend/urls.py`) per SHA-256-Hash erlaubt. `form-action` wird für OIDC-Redirects pro Response erweitert (siehe Abschnitt OpenID Connect Provider).
- `check --deploy`: W021 (HSTS-Preload) ist bewusst silenced (Preload ist praktisch irreversibel).
- Tests: `DEBUG=True python manage.py test backend`
- Tests Auth: `DEBUG=True python manage.py test accounts`

## Audit-Log & Sicherheits-Mails (Issue #16)

- `backend/audit/`: `AuditEvent` (UUID, `timestamp`, `actor`/`subject_user` FK **ohne DB-Constraint** + `actor_sub`/`subject_sub` (überleben Nutzerlöschung), `event_type` (TextChoices), `client` FK, `ip`, `user_agent` ≤ 255, `data` JSON). **Append-only:** `save()` auf bestehende Zeile, `delete()` sowie QuerySet-`update/delete/bulk_update` werfen `AppendOnlyError`; Admin read-only; einziger Löschpfad `python manage.py prune_audit --days N` (Default 365, `AuditQuerySet.prune_before`). DB-Trigger-Schutz (z.B. PostgreSQL `BEFORE UPDATE OR DELETE` + eigene DB-Rolle für den Prune-Job) ist optional und nicht eingerichtet.
- Schreiben ausschließlich über `audit.service.record(event_type, request, actor=, subject=, client=, **data)`; wirft nie in den Request-Flow. `sanitize()` verwirft Schlüssel mit `password|code|secret|token|otp|credential|pem` und kürzt Werte (200 Zeichen). Keine Secrets/Codes/Passwörter/Tokens in `data` (Tests).
- **IP:** nur über allauth `get_client_ip`; `X-Forwarded-For` wird nur mit `TRUSTED_PROXY_COUNT` > 0 (→ `ALLAUTH_TRUSTED_PROXY_COUNT`, Default 0) ausgewertet.
- **Erfassung:** allauth-Signale in `audit/signals.py` (login/logout/signup, E-Mail verifiziert/geändert, Passwort geändert/gesetzt/reset, Authenticator hinzugefügt/entfernt, Recovery-Codes neu erzeugt/benutzt, MFA Erfolg/Fehler inkl. E-Mail-Code); Login-Fehlschlag über `AccountAdapter.authentication_failed` (Zugangsdaten werden nie gespeichert, Konto nur verknüpft wenn vorhanden); OIDC-Autorisierung, Refresh verweigert, Token-Widerruf und Session-Widerruf (`DELETE …/auth/sessions`) über `audit/hooks.py`, aufgerufen in `OIDCAuthorizeHardeningMiddleware`; Admin-Aktionen (Nutzer, Gruppen, Apps, Secret-Rotation, Owner/Gruppen/Rollen) direkt in `user_management/api.py` und `apps_registry/api.py`.
- **Sicherheits-Mails** (`audit/notifications.py`, Template `templates/audit/mail/security.txt`, DE/EN je `user.locale`, Kataloge in `locale/de`, ohne Links): neues Gerät (Fingerprint IP+UA-Hash `data.fp`, nicht in den letzten 90 Tagen unter `login_success` gesehen; erster Login überhaupt löst keine Mail aus), Passwort geändert/gesetzt/reset, E-Mail geändert (an die **alte** Adresse), Authenticator hinzugefügt/entfernt, Recovery-Codes neu erzeugt/benutzt.
- Endpoints: `GET /api/me/audit` (nur eigene Ereignisse als `subject`, paginiert, Filter `event_type`), `GET /api/audit` (nur Chepri-Admins, sonst 403; Filter `user` (sub), `event_type`, `client`, `date_from`, `date_to`; `page_size` ≤ 100).
- Tests: `DEBUG=True python manage.py test audit` (+ `oidc.tests.AuditTests`).
