# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Stack

- **Backend:** Python 3.15 + Django 6.1 + Django Ninja 1.7 (REST/OpenAPI) + django-allauth 65 (Session-Cookie + CSRF, Headless)
- **Frontend:** SvelteKit 3 + Svelte 5 (runes mode) + TypeScript + Bootstrap 5 / Sveltestrap
- **Database:** SQLite (dev/tests); PostgreSQL 18 in Produktion (`POSTGRES_HOST` gesetzt → `settings.DATABASES`). CI testet beide.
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
- `backend/mailing/` — Mail-Fundament, siehe Abschnitt Mail-Fundament
- `backend/audit/` — Audit-Log (append-only) + Sicherheits-Mails, siehe Abschnitt Audit-Log
- `backend/signup_protection/` — Registrierungsschutz (ALTCHA, Limits, Bereinigung), siehe Abschnitt Registrierungsschutz
- `backend/oidc/` — OIDC-Provider-Adapter (`adapter.py`: Claims, Zugriffs-Hook) + Tests; Policy-Middleware in `backend/middleware.py`
- `backend/user_management/` — user/group management: `api.py` (UserController `/users`, GroupController `/groups`, PermissionController), `perms.py`, `schemas.py`

**New Django app convention:** When adding a new top-level `/api/` resource, create a new Django app (`__init__.py`, `schemas.py`, `api.py`), register its controller in `backend/api.py`. `apps.py` is optional — only needed for signals or custom `ready()` hooks.

### Frontend layout
- `src/lib/api/client.ts` — `apiClient` (wirft `APIError` bei non-2xx) und `rawRequest`; `credentials: 'same-origin'`, `X-CSRFToken` (Cookie `chepri_csrftoken`) bei unsicheren Methoden, keine Tokens
- `src/lib/api/allauth.ts` — typisierte Wrapper für allauth headless (`/api/_allauth/browser/v1`); Ergebnis als Discriminated Union `AuthResult` (`authenticated`/`pending`/`reauth_required`/`invalid`/…); `errorKey()` mappt allauth-Fehlercodes auf i18n-Keys (`auth_error.*`)
- `src/lib/api/auth.ts` — `me()` (`/api/auth/me`) + `User`-Typ
- `src/lib/stores/auth.svelte.ts` — `AuthStore` (Runes): `user`, `initialized`, `pendingFlow`; Init über `GET /session`; löscht Alt-Keys `access_token`/`refresh_token`; `login`, `signup`, `submitCode`, `logout`, `refreshUser`
- `src/lib/config.ts` — reads `PUBLIC_API_URL` and `PUBLIC_ALLOW_REGISTRATION` from env
- `src/routes/` — file-based routing; `+layout.svelte` initializes auth state and renders navbar

### Auth flow
Login/Signup/MFA → allauth headless (`/api/_allauth/browser/v1/…`) → Session-Cookie (HttpOnly) → CSRF-Header `X-CSRFToken` auf unsicheren Methoden → Ninja-Endpoints mit `session_auth` (siehe Abschnitt Authentifizierung & MFA). Frontend-Anbindung: Issue #5 (erledigt).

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

**pip entfernt:** nach dem requirements-Install deinstalliert das Dockerfile `pip setuptools wheel` (veraltet im Basis-Image, setuptools CVE-2025-47273; Trivy-Image-Scan) – im Container gibt es daher kein `pip`.

**apt-Upgrade:** das Dockerfile führt vor dem requirements-Install `apt-get upgrade` aus (Debian-Sicherheitsfixes, die im `python:3.15-slim`-Basis-Image noch fehlen, z. B. shadow-utils/`login.defs`/`passwd`); Paketlisten werden danach entfernt. Der tägliche Trivy-Scan baut nicht neu – das Image `:latest` wird erst durch einen neuen Build auf `main` aktualisiert.

**Non-root:** das Image läuft als User `chepri` (UID 10001, Trivy DS-0002); `/app` (SQLite-DB, `staticfiles`, `media`) gehört ihm – Volumes (z. B. `media`) werden beim ersten Start aus dem Image-Verzeichnis mit diesem Besitzer befüllt; bind-gemountete Pfade müssen für UID 10001 beschreibbar sein.

**Build flow:** Node (stage 1) builds the SvelteKit static files → Python image (stage 2) runs Django. The frontend `build/` directory is copied to `/app/frontend_build/` and served by whitenoise from the root URL. Django's catch-all view (`urls.py`) serves `index.html` for SPA routes. Django admin static files are served at `/static/` (collected on startup).

**Produktion (Komodo):** `deploy/komodo/` – `compose.yaml` (Image von ghcr.io – kein Build, PostgreSQL 18 im internen Netz, Bind-Mounts unter `/srv/chepri/{postgres,media,backups,secrets}`), `stack.toml`, `prepare-host.sh` (Verzeichnisse + OIDC-Key), `backup.sh` (pg_dump + Medien lokal, verschlüsselt per restic nach S3; Zugang in `/etc/chepri-backup.env`, Vorlage `backup-s3.env.example`), Anleitung `README.md`. Container mit SQLite (Root-`docker-compose.yml`) legen die DB per `SQLITE_PATH` in ein gemountetes Verzeichnis, nie als Datei-/Volume-Mount auf `db.sqlite3`.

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
- Login und Signup nur mit E-Mail (`ACCOUNT_LOGIN_METHODS={'email'}`, `ACCOUNT_SIGNUP_FIELDS=['email*','password1*']`); das Modellfeld `username` bleibt (AbstractUser) und wird von allauth automatisch eindeutig erzeugt, UI zeigt `display_name` bzw. E-Mail; `ACCOUNT_EMAIL_VERIFICATION=mandatory` per Code; `ACCOUNT_PREVENT_ENUMERATION=True`; `ACCOUNT_REAUTHENTICATION_REQUIRED=True`.
- Registrierung standardmäßig offen (`ALLOW_REGISTRATION`, Default `True`; `False` = Notaus, geprüft in `AccountAdapter.is_open_for_signup`); `GET /api/config` liefert denselben Wert. Der CI-Smoke-Test startet bewusst mit `False` (prüft den Notaus).
- MFA: TOTP, WebAuthn/Passkeys (User Verification **required**, RP-ID aus `WEBAUTHN_RP_ID`), Recovery-Codes (nur einmal anzeigen); `MFA_TRUST_ENABLED=False`.
- **MFA ist Pflicht (Issue #4):** Nutzer mit TOTP/WebAuthn durchlaufen die allauth-MFA-Stage (Recovery-Codes zählen dort mit) und bekommen nie einen E-Mail-Code. Nutzer **ohne** TOTP/WebAuthn müssen nach dem Passwort einen E-Mail-Code eingeben (allauth „Login by Code“-Stage, `ACCOUNT_LOGIN_BY_CODE_ENABLED/REQUIRED=True`, Timeout 180 s, max. 3 Versuche, kein Trust). `AccountAdapter.is_login_by_code_required` entscheidet pro Nutzer (`ACCOUNT_LOGIN_BY_CODE_REQUIRED` allein kennt nur bool/Methoden-Set); Code und E-Mail-Verifizierung gehen **immer** an die Primär-Adresse (`is_login_by_code_required` setzt `login.email` auf sie – allauth nähme sonst die im Formular eingegebene, ggf. unverifizierte Nebenadresse oder `User.email`); ohne verifizierte Primär-Adresse läuft deren Verifizierung, ohne Primär-Zeile gilt eine verifizierte Adresse mit Code, nie Passwort allein. Tests: `accounts.tests.LoginEmailPinningTests`. Login nur mit Code und Reauth per Code sind gesperrt (`BlockStandaloneCodeLoginMiddleware`: `auth/code/request`, `auth/reauthenticate/code/request` → 404). Nach abgeschlossener Stage setzt `post_login` das Session-Flag `chepri_email_code_2fa`; `session_auth` und `mfa_enabled` (`accounts/auth.py: has_second_factor`) akzeptieren TOTP/WebAuthn/Recovery **oder** dieses Flag (+ `code`-Authentication-Record). Ausnahme: frisch registrierter Nutzer darf einmal ohne Code eine Session starten, um einen Faktor einzurichten; solange lehnt `session_auth` alle geschützten `/api/*`-Endpoints ab, nur `GET /api/auth/me` geht.
- **Session-Nachweis (Issue #29):** `session_auth`/`mfa_enabled` (`accounts/auth.py: has_second_factor` = `session_passed_second_factor`) prüfen das Session-Flag `chepri_2fa_passed`, nicht die *Einrichtung* eines Faktors. Gesetzt wird es nur in `AccountAdapter.post_login` (nach allen allauth-Stages; `mfa`-/`code`-Authentication-Record bzw. Signup mit verifizierter E-Mail). Logins an allauth vorbei (Django-Admin-Formular) erzeugen es nie. **Django-Admin:** `accounts/admin_site.py` (`ChepriAdminSite`, in `AccountsConfig.ready()` installiert) wertet nie Zugangsdaten aus – `/django-admin/login/` leitet auf `/login?next=/django-admin/…` (Session ohne Nachweis wird vorher beendet), `has_permission` verlangt den Nachweis; Frontend folgt `/django-admin/` per Full-Page-Navigation (`BACKEND_PREFIXES`). `OIDCAuthorizeHardeningMiddleware`: angemeldet ohne Nachweis → Logout + `/login` (GET/HEAD) bzw. 403 (POST). System-Check `chepri.W001` warnt bei `ENABLE_DJANGO_ADMIN=True` und `DEBUG=False`. Tests: `accounts.tests.DjangoAdminBypassTests`; Test-Helfer `accounts.testing.force_login` setzt das Flag. **Restschutz (Review-Nachtrag):** `backend.middleware.SecondFactorProofMiddleware` (nach `UserSessionsMiddleware`) beendet angemeldete Sessions ohne Nachweis, wenn der Nutzer TOTP/WebAuthn eingerichtet hat (`accounts/auth.py: has_enrolled_factor`) – allauth-Headless-Endpunkte (Reauth, Authenticators, E-Mail) kennen das Flag nicht; Nutzer ohne Faktor behalten ihre Einrichtungs-Session. `ChepriAuthorizationView` prüft den Nachweis zusätzlich selbst (`get` → `/login`, `form_valid` → `access_denied`); Middleware-Pfadvergleiche nutzen `request.path_info`. **Deployment-Pflichtschritt:** einmalig `python manage.py end_all_sessions` (beendet alle Django-/allauth-Sessions inkl. Back-Channel-Logout; nicht in `entrypoint.sh`, sonst bei jedem Neustart), alle Nutzer müssen sich neu anmelden. Tests: `accounts.tests.SessionWithoutProofTests`, `oidc.tests.AuthorizeViewProofTests`.
- Sessions: 12 h (`SESSION_COOKIE_AGE`), nicht beim Schließen verwerfen, Session-Key rotiert beim Login (allauth), `usersessions` mit `USERSESSIONS_TRACK_ACTIVITY=True`.
- Rate-Limits (`ACCOUNT_RATE_LIMITS`): login 10/min/IP · login_failed 5/5 min je IP und je Key · signup 20/min/IP · reset_password 20/min/IP + 5/min/Key · reset_password_from_key 20/min/IP · confirm_email 1/3 min/Key · change_password 5/min/User · manage_email 10/min/User · reauthenticate 10/5 min/User. Geteilter Cache: `CACHES['default']` = `DatabaseCache` (Tabelle `chepri_cache`, angelegt per Migration `signup_protection.0001`), gilt für alle Gunicorn-Worker; Redis ist nicht eingebunden.
- **DEV:** E-Mails (Codes) landen in der Konsole (`DEBUG=True`).

**Env:** `WEBAUTHN_RP_ID` (Default `localhost`; in Produktion die registrierbare Domain, z.B. `chepri.example.com`), `ALLOW_REGISTRATION`, `EMAIL_*`, `DEFAULT_FROM_EMAIL`.

**Frontend (Issue #5):** Session-Cookie-Client + `AuthStore`; Login-Seite rendert die Pending-Flows (E-Mail-Code, TOTP/Recovery, E-Mail-Verifizierung); Profil: E-Mail hinzufügen, Passwort ändern, TOTP einrichten/deaktivieren (mit Reauth-Prompt). Offen: Passkey-/Recovery-Code-/Sessions-UI im Profil.

**Login-UI (Issue #7):** `/login` (Passkey-Button + Conditional UI via `autocomplete="username webauthn"`, Passwort-Formular), `/login/mfa` (TOTP/Recovery-Code, WebAuthn als 2. Faktor), `/login/code` (E-Mail-Code mit Resend/30-s-Cooldown via `auth/code/resend`), `/reset-password` + `/reset-password/[key]` (kein Auto-Login nach Reset → 2. Faktor bleibt Pflicht). WebAuthn nativ über `navigator.credentials` (`src/lib/utils/webauthn.ts`, kein `@simplewebauthn`; allauth liefert WebAuthn-JSON). **`?next=` immer über `safeNext()`** (`src/lib/utils/redirect.ts`, nur relative Pfade mit einem `/`, mehrfach dekodiert geprüft; Tests mit Vitest: `npm test`). Code-Eingabe über `CodeInput.svelte` (einzelne Boxen mit Paste/Autofill): E-Mail-Code = 8 Buchstaben `XXXX-XXXX` (allauth, Bindestrich optional), TOTP = 6 Ziffern, Recovery-Code = 8 Ziffern. Hilfen: `utils/next.ts`, `utils/authResult.ts` (generische Fehlerkeys).

**Signup aus dem OIDC-Flow (Issue #40):** `/signup` übernimmt `?next=` (über `safeNext`) auf allen Pfaden: Abschluss bzw. bereits angemeldet → `followNext`, TOTP überspringen → `/login?registered=1&next=…`, Notaus → `/login?next=…`; `/login` verlinkt `/signup?next=…` (nur bei offener Registrierung), `/register` behält die Query. Helfer `utils/next.ts`: `withNext(path, url, extra)` (auch Basis von `loginStep`), `loginHintFromNext(target)` (OIDC-`login_hint` nur aus einer validierten Authorize-URL, plausible E-Mail ≤ 254 Zeichen; füllt E-Mail auf `/login` und `/signup` vor, nie Auto-Submit, kein Server-Lookup). Backend unverändert: `login_hint` steckt in der Authorize-URL im `next` (auch nach `prompt=login`). Tests: `oidc.tests.SignupFromAppTests` (Signup → Authorize → Code → Token), Vitest `next.test.ts`.

**Signup-Wizard (Issue #8):** `/signup` (`/register` leitet um; nur bei `allow_registration`, sonst → `/login`). Schritte: Methodenwahl (Passkey empfohlen / Passwort) → Formular (nur E-Mail [+ Passwort], kein Benutzername) → E-Mail-Code (`verify_email`, im Wizard statt `/login/code`) → Passkey erstellen (`mfa_signup_webauthn`: `POST`/`GET`/`PUT auth/webauthn/signup`, `createCredential()` in `utils/webauthn.ts`) bzw. optional TOTP (QR via `qrcode`) → Recovery-Codes einmalig (`RecoveryCodes.svelte`, Pflicht-Checkbox). TOTP überspringen = Logout + `/login?registered=1` (E-Mail-Code ist 2. Faktor). `/verify-email/[key]` für `HEADLESS_FRONTEND_URLS`.

**Profil & Sicherheit (Issue #9):** Reauth zentral über `stores/reauth.svelte.ts` (`reauth.guarded(action)` öffnet bei `reauth_required` `ReauthModal.svelte` mit Passwort/TOTP-Recovery/Passkey und wiederholt die Aktion; Ergebnis `cancelled` bei Abbruch). Sektionen in `lib/components/security/`. **Letzte Login-Methode:** allauth headless ruft `MFAAdapter.can_delete_authenticator` beim Passkey-Löschen nicht auf, daher `LastLoginMethodMiddleware` (`backend/middleware.py`, Logik `accounts/auth.py: would_lose_last_login_method`): `DELETE …/account/authenticators/webauthn` → 400 `last_login_method`, wenn danach weder nutzbares Passwort noch Passkey bliebe. `/api/auth/me` liefert `has_usable_password`.

## OpenID Connect Provider (Issue #10)

`allauth.idp.oidc` (`pip: django-allauth[idp-oidc]`; zusätzlich `requests`, weil allauth es unbedingt importiert) ist der OIDC-Provider; URLs liegen im Root (`backend/urls.py`, **vor** dem SPA-Catch-all): `/.well-known/openid-configuration`, `/.well-known/jwks.json`, `/identity/o/authorize|logout`, `/identity/o/api/token|userinfo|revoke|introspect`.

- **Clients** werden über die App-Verwaltungs-API (`/api/apps`) oder im Django-Admin angelegt (Modell `allauth_idp_oidc.Client`); DCR, CIMD und Device-Flow sind aus (Device-Endpunkte → 404).
- **Settings (`settings.py`):** JWT-Access-Tokens 900 s, ID-Token 300 s, Auth-Code 60 s, rotierende Refresh-Tokens (30 Tage absolut ab Ausgabe/Rotation), Scopes `openid profile email groups roles offline_access`, Introspection nur confidential (`client_secret_basic|post`, kein Cross-Client). `LOGIN_URL=/login` → Authorize leitet anonyme Nutzer auf `/login?next=<authorize-url>`; das Frontend folgt Backend-Pfaden (`/identity/`, `/.well-known/`) per Full-Page-Navigation (`utils/next.ts: followNext`).
- **Policy (`backend/middleware.py: OIDCAuthorizeHardeningMiddleware`):** `response_type=code` Pflicht, PKCE **S256 für alle Clients** (allauth erzwingt es nur für public Clients), `plain`/implicit/hybrid → 400, Token-Endpoint nur `authorization_code` + `refresh_token`, Zugriffs-Hook `ChepriOIDCAdapter.is_user_allowed` (aktive Nutzer + Gruppenbeschränkung der App). Fehler werden lokal gerendert, nie an eine ungeprüfte `redirect_uri` geschickt. **Methodenunabhängig (Issue #27):** die Authorize-Policy gilt für `GET` **und** `HEAD` (Django mappt HEAD auf `get()`); andere Methoden außer `POST` → 405. Defense in Depth in `oidc/views.py: ChepriAuthorizationView` (nur GET/POST, `response_type`/PKCE/`is_user_allowed` im `get()`, `is_user_allowed` in `form_valid` für Consent-POST und Skip-Consent-Pfade) sowie beim `authorization_code`-Grant am Token-Endpoint (`_code_allowed`, Nutzer des Codes → `invalid_grant`). Tests: `oidc.tests.HeadAndMethodPolicyTests`. Nach Consent-/Logout-POST wird die Origin der von allauth validierten Redirect-URI **nur für diese Response** in die CSP `form-action` aufgenommen.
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
- **Refresh-Grace + Reuse, `at+jwt` (Issue #24):** `oidc/token_hardening.py: OIDCTokenEndpointMiddleware` (innerhalb der Hardening-Middleware, kein Patchen von allauth). Nach jeder Rotation speichert `oidc.RotatedRefreshToken` Hash des Vorgängers, `grant_id`, Hash des Nachfolgers und die Fernet-verschlüsselte Antwort (Key aus `SECRET_KEY`). Derselbe Token ≤ `IDP_OIDC_REFRESH_GRACE_SECONDS` (30) mit authentifiziertem Client → **identische** Antwort (nur wenn Nachfolger noch existiert und Zugriffs-Hook passt); falscher Client → 401 ohne Nebenwirkung; danach = Reuse → alle Tokens der Familie (`grant_id`) gelöscht, Audit `oidc_token_reuse_detected`, Back-Channel-Logout der App, `invalid_grant`. Antworten werden nach dem Grace-Window geleert, Zeilen nach Refresh-Lebensdauer gelöscht (`manage.py prune_rotated_tokens`, zusätzlich opportunistisch). Access-Tokens werden in der Antwort mit demselben Key/`kid` neu signiert (Header `typ: at+jwt`) und der Token-Hash in der DB angepasst. Grenze: zwei exakt gleichzeitige Refreshes mit demselben Token können `invalid_grant` sehen.
- **Übergabeseiten (Issue #12):** allauth hat kein headless-Äquivalent für Authorize/Consent, RP-Logout und HTML-Fehler → **Option (a)**: Django-Template-Overrides in `backend/templates/idp/oidc/` (`base`, `authorization_form`, `logout`, `error`, `_app`), eigenständig (kein allauth-Layout), CSS `oidc/static/oidc/idp.css` (hell/dunkel per `prefers-color-scheme`, keine Inline-Styles wegen CSP). allauths CSRF-/Signatur-Flow bleibt unverändert. i18n: `USE_I18N=True`, `LocaleMiddleware`, DE-Katalog `backend/locale/de/…/django.po` (msgids sind Englisch; `.mo` ohne msgfmt via `python locale/compile_mo.py` erzeugen und committen). Template-Tags `oidc/templatetags/idp_ui.py` (`app_identity`, `error_key`): Fehlertexte nur über Whitelist-Keys, nie `error.description`/Query-Werte. Vorab-Fehler am Authorize-GET (`response_type`, PKCE, `access_denied`) rendert `OIDCAuthorizeHardeningMiddleware` als HTML-Seite (Token-Endpoint bleibt JSON). `prompt=login`: allauth würde auf nicht gemountete `account_login/reauthenticate`-URLs reversen (500) → Middleware beendet bei gültiger client_id+redirect_uri die Session und leitet auf `/login?next=<authorize ohne login>`; ungültige Kombination → Fehlerseite. `max_age` wird von allauth ignoriert. `GET /api/oidc/client-info` (public, in der Allowlist-Test) liefert Name/Logo nur bei exakt registrierter `redirect_uri` (sonst einheitlich 404). Frontend: `OidcAppBanner.svelte` (in `AuthCard`) zeigt App-Logo/-Name auf Login/MFA/Code; `/error?error=<code>` (Whitelist, i18n `oidc.*`); `utils/next.ts: oidcClientFromNext`.
- **Gemerkte Zustimmung:** allauth zeigt den Consent-Screen bei jedem Authorize (außer Client-Flag `skip_consent`). `oidc/views.py: ChepriAuthorizationView` (in `backend/urls.py` **vor** dem allauth-Include gemountet, gleiche URL) merkt die Zustimmung je (Nutzer, App) in `oidc.ConsentGrant` (Scopes) und überspringt den Screen, solange die angefragten Scopes abgedeckt sind; `prompt=consent` erzwingt ihn. Gelöscht bei Grant-Widerruf (`DELETE /api/me/grants/{client_id}`, Admin-Variante), Deaktivierung und MFA-Reset; Cascade bei Nutzer-/App-Löschung. `GET /api/me/grants` listet auch Apps ohne Refresh-Token, wenn eine Zustimmung vorliegt. `skip_consent` bleibt standardmäßig `False`.
- **Consent pro App (Issue #26):** Schalter „Zustimmung erforderlich“ = `not Client.skip_consent` (`require_consent` in `AppSchema`/`PATCH /api/apps/{id}`); **Ausschalten nur Chepri-Admins** (Owner → 403, unveränderter Wert ist erlaubt). Gemerkt wird nur eine explizite Zustimmung (POST), nie im `skip_consent`-Pfad. **Pflicht-Scopes:** `ClientProfile.required_scopes` (ohne `openid`, das immer Pflicht ist; Validierung gegen `Client.scopes`, kanonische Reihenfolge; Admin + Owner). `ChepriAuthorizationForm` zeigt sie gesperrt mit „erforderlich“ und ergänzt sie serverseitig **immer** (nur wenn von der App angefragt – nicht angefragte werden nicht automatisch hinzugefügt); deaktivierte Checkboxen werden vom Browser nicht gesendet. Scope-Texte: `ChepriOIDCAdapter.SCOPE_LABELS` (DE-Katalog). UI: Tab „OIDC“ (`OidcTab.svelte`), Spiegel `OPTIONAL_SCOPES`/`normalizeRequiredScopes` in `appValidation.ts`. Tests: `oidc.tests.ConsentScopesTests`, `apps_registry.tests.ConsentSettingsTests`.
- **Integrationsanleitung (Issue #19):** `docs/integration.md` (DE) – Registrierung, Claims, Authlib-Login, BFF + verschlüsseltes Refresh-Token, Background-Refresh (`invalid_grant` → beenden, 5xx → `offline_grace_hours`), Back-Channel-Receiver, RFC-9068-Validierung, RP-Logout, SvelteKit (401 → Login), Checkliste. Bei Änderungen an Provider-Verhalten (Refresh-Grace, Logout-Token, Claims) die Anleitung mitpflegen. `offline_grace_hours` wird von Chepri nicht an Apps ausgeliefert.
- **Demo-Client:** `demo/oidc-node/` (Node ≥ 22, `openid-client` + `jose`, kein Produktionscode): Test-RP für Code+PKCE, Userinfo, Refresh, RP-Logout und Back-Channel-Logout (verifiziert `logout+jwt`). Start: `.env` aus `.env.example`, `npm install`, `npm start`; auf dem Host starten (nicht im Container), damit Issuer und `http://localhost`-Redirect-URI für Browser und App identisch sind.
- Tests: `DEBUG=True python manage.py test oidc` (Discovery, JWKS, Code+PKCE, Token, Userinfo, Refresh, Revocation, Introspection, Logout, Policy, Key-Rotation).

## Back-Channel Logout (Issue #18)

allauth 65.23 enthält **keinen** Back-Channel-Logout im IdP (nur RP-Initiated) → eigene App `backend/backchannel/` nach OIDC Back-Channel Logout 1.0.

- **sid:** `ChepriOIDCAdapter.get_claims(purpose='id_token')` setzt `sid`. Zuordnung `ClientSession` (user, client, `sid`, SHA-256 von Session-Key und Auth-Code – nie im Klartext) wird in `OIDCAuthorizeHardeningMiddleware` beim Authorize-Redirect mit `code` angelegt (`service.register_authorization`). **Consent-Pfad (Issue #31):** der Consent-POST enthält kein `client_id`; `ChepriAuthorizationView.form_valid` setzt daher `request.chepri_oidc_client` (Client aus der signierten Anfrage, nie aus dem Body), den `register_authorization` und das Audit-Event `oidc_authorization_granted` bevorzugen. **`response_mode` (Issue #31):** nur `query` (fehlend oder explizit) – `fragment`/`form_post` → 400 (Middleware + View), im Consent-POST wird `_request_info['response_mode']='query'` erzwungen (Body ist unsigniert); Discovery `response_modes_supported: ["query"]`; `backchannel.service.authorization_code_from` liest Query **und** Fragment (Defense in Depth). Tests: `backchannel.tests.ResponseModeTests`. Code-Austausch findet die Zeile über `code_hash`; Refresh nutzt den letzten Login der App (gleiche `sid`).
- **Trigger → Queue (`service.notify_*`, schreibt nur `LogoutDelivery`, blockiert nie):** Chepri-Logout (`user_logged_out`) und jede beendete `UserSession` (`post_delete`: Widerruf, Admin, Ablauf) → `notify_sessions` (nur Apps dieser Browser-Sitzung); Grant-Widerruf (`sessions_mgmt._revoke_grant`, `/identity/o/api/revoke` **nur bei Refresh-Token**) → `notify_client` (nur diese App); Deaktivierung und MFA-Reset (`user_management._end_sessions_and_tokens`, **vor** dem Löschen der Tokens) → `notify_user` (alle Apps inkl. solcher nur mit Token, dann ohne `sid`). Eine `ClientSession` wird nach dem Queuen gelöscht → keine Doppelzustellung.
- **Logout-Token (`tokens.py`):** JWT RS256 (gleicher Key wie ID-Token), Header `typ: logout+jwt`; `iss` (zum Queue-Zeitpunkt festgehalten, weil DEV den Issuer aus dem Request ableitet), `aud`=client_id, `iat`, `exp` (+120 s), `jti`, `sub`, `sid`, `events`; **kein `nonce`**. Frisches `jti` pro Versuch.
- **Zustellung (`delivery.py`):** POST `logout_token=…` (form-encoded), https only (`http://localhost` nur bei `DEBUG`), Timeout 3 s/5 s, **keine Redirects**, keine Proxy-Env, DNS einmal auflösen, alle Adressen müssen öffentlich sein (private/Loopback/Link-Local/CGNAT/Multicast blockiert), Verbindung an die geprüfte IP **gepinnt** (TLS/SNI weiter gegen den Hostnamen). Ausnahme nur per `BACKCHANNEL_ALLOW_PRIVATE_HOSTS`. 200/204 = ok; 5xx/408/429/Timeout/DNS/TLS → Retry (Backoff 1 min, 5 min, 30 min, 2 h, 6 h, dann `failed`); übrige 4xx, `blocked_address`, `https_required` → sofort `failed`. `backchannel_logout_session_required` ohne bekannte `sid` → `failed` (`sid_required`). Audit je Versuch: `backchannel_logout_sent` / `backchannel_logout_failed` (Daten: reason, attempts, error, final).
- **Worker/Grenzen:** Kein Task-Queue vorhanden → DB-Outbox (`LogoutDelivery`). Erster Versuch in einem Daemon-Thread nach `transaction.on_commit` (`BACKCHANNEL_INLINE_WORKER`), Retries per `manage.py process_backchannel_logouts --loop` (Docker: `entrypoint.sh`; sonst z. B. Cron/systemd). Mehrere Worker sind sicher (Claim per `UPDATE … next_attempt_at`). Ein Thread-Versuch geht bei Prozess-Ende nicht verloren, sondern wird vom Command nachgeholt. Der Command räumt beendete Zustellungen > 30 Tage auf. Ohne laufenden Worker gibt es keine Retries.
- **Discovery:** `populate_server_metadata` → `backchannel_logout_supported`, `backchannel_logout_session_supported`.
- **Admin-UI:** Tab „OIDC“ der App: URI + Schalter `backchannel_logout_session_required` (`apps_registry.ClientProfile`; kein Duplikat der URI in allauth).
- Tests: `DEBUG=True python manage.py test backchannel` (Mock-RP prüft Token-Claims, nur betroffene Apps, Nicht-Blockieren, Retry/Backoff, SSRF, Audit).

## App-Verwaltung (Issue #11)

App `backend/apps_registry/`: `ClientProfile` (OneToOne → allauth `Client`: `display_name`, `description`, `launch_url`, `logo`, `show_in_portal`, `restrict_to_groups`, `owners`, `offline_grace_hours`, `backchannel_logout_uri`), `AppRole`, `AppRoleAssignment` (DB-Check: genau ein Ziel user **oder** group). Permission `apps_registry.manage_all_clients` (Daten-Migration legt Gruppe `Chepri-Admins` an). `perms.can_manage(user, profile)` = Permission oder Owner; **jeder** Endpoint prüft es (`get_profile`), Unberechtigte und unbekannte IDs bekommen einheitlich 404 (kein ID-Orakel); Admin-only-Aktionen → 403. `{id}` = allauth-Client-ID (String).

- **Drei Rollen (Issue #25):** Chepri-Admins (`manage_all_clients`, alles), **Entwickler** = Gruppe `Chepri-Entwickler` mit Permission `apps_registry.create_clients` (Migration 0004; `perms.can_create_apps`): Apps anlegen (Ersteller wird automatisch Owner), eigene Apps verwalten **und löschen**; Owner-Änderung bleibt Admin-only. Normale Nutzer sehen nur das Portal. `GET /api/apps` liefert Entwicklern nur eigene Apps, `AppSchema.can_create`.
- `GET/POST /api/apps` (POST nur Admin oder `create_clients`; Antwort enthält `client_secret` **einmalig**, bei public `null`), `GET/PATCH/DELETE /api/apps/{id}` (DELETE Admin oder Owner)
- `POST /api/apps/{id}/rotate-secret` (Secret einmalig, gehasht gespeichert; nur confidential; Audit-Log `chepri.audit`)
- `PUT …/redirect-uris`, `PUT …/post-logout-redirect-uris` — exakt, https (`http://localhost` nur bei `DEBUG`), keine Wildcards/Fragmente/Userinfo/Whitespace, max. 20 (`validators.py`)
- `PUT …/owners` (nur Admin; Body `user_subs`, Antwort `owners: [UserRef]`), `PUT …/access-groups` (leer = alle aktiven Nutzer)
- **Nutzer nur über `sub`** (Issue #14): `owners` (App) und `users`/`groups` (Rolle) liefern aufgelöste `UserRef` (`sub`, `email`, `display_name`, `avatar_url`) bzw. `{id,name}`; Zuweisungen nehmen `user_subs` (nur aktive Nutzer, unbekannt → 400) + `group_ids`. Picker-Endpoints für Admin/Owner (sonst 404): `GET /api/apps/user-lookup?q=` (≥ 2 Zeichen, max. 20) und `GET /api/apps/group-lookup`. `GET /api/auth/me` enthält `manages_apps` (Admin oder Owner einer App) für den Nav-Eintrag.
- `GET/POST …/roles`, `PATCH/DELETE …/roles/{role_id}`, `PUT …/roles/{role_id}/assignments` (`user_ids`, `group_ids`; Rolle immer über die App gescopt)
- `POST/DELETE …/logo`, `GET …/logo` (öffentlich): gemeinsame Pipeline `users/avatar.py: process_image` (max. 1 MB, nur JPEG/PNG/WebP, Re-Encode WebP, max. 512 px, kein Crop, zufälliger Name; Upload-Limit in `AvatarUploadLimitMiddleware`)
- Clients werden serverseitig hart konfiguriert (Scopes, Grants `authorization_code`+`refresh_token`, Response-Type `code`, keine Wildcards, Consent an).
- **OIDC-Anbindung:** `ChepriOIDCAdapter.is_user_allowed` erzwingt `restrict_to_groups` (Authorize-GET; zusätzlich Refresh-Grant in `OIDCAuthorizeHardeningMiddleware` → `invalid_grant`); `roles`-Claim = direkte + Gruppen-Rollen nur für den anfragenden Client.
- **Frontend (Issue #14):** `/apps/manage` (Liste; „Neue App“ nur mit `apps_registry.manage_all_clients`) und `/apps/manage/[id]` (Sveltestrap-Tabs; Tab „Verantwortliche“ und „Löschen“ nur bei `can_manage_all`). Code: `lib/api/apps.ts`, `lib/components/apps/` (`GeneralTab`, `OidcTab`, `AccessTab`, `RolesTab`, `OwnersTab`, `UserPicker`, `GroupPicker`, `CopyField`, `SecretModal`, `CreateAppModal`), `lib/utils/appValidation.ts` (Spiegel von `validators.py`, Backend bleibt maßgeblich; Tests `npm test`). Secret nur einmal im `SecretModal` (bei Anlegen und Rotation). Löschen mit getipptem App-Namen.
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
- `PATCH /api/me/profile` — Anzeigename, Vor-/Nachname, Sprache (session_auth, keine ID in der URL; liegt in `users/api.py`); E-Mail/Passwort ändern über allauth headless (`account/email`, `account/password/change`)

**user_management** (`backend/user_management/`, Issue #13; Rechte = Django-Permission **oder** Mitglied in `Chepri-Admins`, `is_staff` zählt nicht; Permissions heißen wegen Custom-User `users.view_user|add_user|change_user|delete_user`, Gruppen `auth.*_group`; `perms.py`):
- `GET /api/users?q=&page=&page_size=&group=` — paginiert (max. 100), Suche über E-Mail/Username/Namen; Antwort mit `sub` (keine numerische ID), `email_verified`, Gruppen, `mfa_methods`, `last_login`, `app_roles` (direkt + via Gruppe)
- `POST /api/users` — Nutzer ohne Passwort anlegen (E-Mail, Name, Sprache, Gruppen); Einladung = Passwort-setzen-Link per E-Mail (`request_password_reset`)
- `GET/PATCH/DELETE /api/users/{sub}` — PATCH: Namen, Sprache, `is_active`, `groups`
- `POST /api/users/{sub}/deactivate` — `is_active=False`, beendet alle `usersessions`-Sitzungen, löscht alle OIDC-Tokens (Access-JWTs leben bis zu 900 s weiter, Refresh ist sofort weg)
- `POST /api/users/{sub}/reset-mfa` — löscht alle Authenticators + Sitzungen; verlangt frische Admin-Reauth (`did_recently_reauthenticate`), sonst 401 `{"detail":"reauth_required","flows":[…]}` (Frontend: `adminApi.resetMfa` + `reauth.guarded`); Audit-Log `chepri.audit`
- `POST /api/users/{sub}/resend-verification` — sendet die Einladung (Passwort-Link) erneut; die E-Mail-Code-Verifizierung ist an die Browser-Session der Person gebunden und läuft beim nächsten Login automatisch
- **Admin-Konten-Schutz (Issue #28):** Jede mutierende Aktion (PATCH inkl. Reaktivierung, deactivate, reset-mfa, resend-verification, delete, `security_api`, Sitzungen/Grants in `sessions_mgmt`) ruft `perms.require_can_manage_account` – Ziel privilegiert (`perms.is_privileged_account`: `Chepri-Admins`, Superuser/Staff oder privilegierte Rechte per Gruppe **oder** direkt, **App-Owner** und **Entwickler** (`create_clients`), aktiv **oder** deaktiviert; DB-Prüfung) → nur durch aktive Chepri-Admins, sonst 403; gilt auch für `avatar/remove`, Lesezugriffe auf E-Mails/Authenticators/Sitzungen/Grants und `PUT /groups/{id}/members` (geänderte Mitglieder) (`security_api._target`; eigenes Konto ausgenommen). Reaktivierung, E-Mail-Wechsel und MFA-Reset eines privilegierten Kontos melden alle Chepri-Admins (`notifications.notify_admins_account_change` + Log-Warnung). Tests: `user_management.tests.AdminAccountProtectionTests`, `PrivilegedAccountProtectionTests`, `OwnerAndDeveloperProtectionTests`.
- **Rechteausweitung über Gruppen (Issue #30, `perms.py`):** privilegiert sind `users.*`, `auth.*`, `apps_registry.manage_all_clients` (`PRIVILEGED_PERMISSIONS`) und `Chepri-Admins`. Nicht-Admins dürfen Mitglieder privilegierter Gruppen nicht ändern und nur Gruppen vergeben, deren Rechte sie selbst besitzen (`require_can_assign_group`; geprüft wird der Diff, `require_can_change_memberships`); keine Selbstzuweisung von Gruppen; Rechte einer privilegierten oder der eigenen Gruppe nicht änderbar (`require_can_edit_group`); Gruppen anlegen/ändern nur mit nicht-privilegierten Rechten, die der Akteur selbst hat (`require_can_grant_permissions`). Chepri-Admins sind ausgenommen. **App-gebundene Gruppen:** Gruppen, die als `restrict_to_groups` oder in einer `AppRoleAssignment` einer App verwendet werden (`perms.apps_bound_to_group`), dürfen Nicht-Admins nur vergeben, wenn sie Owner **aller** betroffenen Apps sind; eine als Zugriffsgruppe genutzte Gruppe ist nicht löschbar (`400 group_in_use`, sonst stünde die App allen offen). **Django-Admin:** `users/admin.py` – `is_superuser`/`is_staff`/`groups`/`user_permissions` bzw. Gruppen-Rechte sind für Nicht-Superuser read-only, Gruppen löschen nur Superuser. Tests: `user_management.tests.GroupEscalationTests`, `AppBoundGroupTests`, `accounts.tests.DjangoAdminPrivilegeFieldsTests`.
- Schutz: nie sich selbst deaktivieren/löschen/MFA zurücksetzen; letzter aktiver Chepri-Admin nicht entfernbar (`last_admin`); Mitgliedschaft in `Chepri-Admins` und die Gruppe selbst (kein Löschen/Umbenennen) nur durch Chepri-Admins
- **Vollverwaltung (Issue #25, `user_management/security_api.py`, Permission `users.change_user`):** `PATCH /api/users/{sub}` akzeptiert zusätzlich `username` (eindeutig, Validator); `GET|POST …/emails`, `POST …/emails/{id}/verify|primary`, `DELETE …/emails/{id}` (Primär nur verifiziert, nie löschbar; Wechsel → Audit `email_changed` + Mail an alte Adresse); `GET …/authenticators`, `DELETE …/authenticators/{id}` (nur TOTP/Passkey; Recovery-Codes über *MFA zurücksetzen*); `POST …/force-password-reset` (Passwort unbrauchbar, Sitzungen/Tokens beendet, Reset-Link, Audit `password_reset`); `POST …/avatar/remove`. Mutierende Aktionen verlangen frische Admin-Reauth (401 `reauth_required`), nie gegen sich selbst, Chepri-Admin-Konten nur durch Chepri-Admins. `is_staff`/`is_superuser` werden angezeigt, aber **nie** über API/UI geändert; Rechte laufen nur über Gruppen. Frontend: Tabs Details · Sicherheit · Sitzungen · App-Zugriff · Aktivität im Nutzer-Modal (`lib/components/admin/`), Warnung (`confirm`) beim Hinzufügen zur Gruppe `Chepri-Admins`.
- `GET/POST /api/groups`, `PATCH/DELETE /api/groups/{id}`, `GET/PUT /api/groups/{id}/members` (`user_subs`)
- `GET /api/permissions` — nur zuweisbare Rechte (`users.*_user`, `auth.*_group`, `apps_registry.manage_all_clients`); allauth/oidc/Session-Interna werden nicht ausgeliefert
- Tests: `DEBUG=True python manage.py test user_management`

### Frontend-Seiten
- `/account/profile` — Name/Anzeigename/Sprache (schaltet UI-Locale), Avatar (Client-Zuschnitt per Canvas → 512×512-WebP, Server re-encodet weiter), E-Mail ändern, Gruppen; `/account/security` — Passkeys (Liste/Hinzufügen/Umbenennen/Löschen), TOTP, Recovery-Codes (Status/Neu erzeugen), Passwort setzen/ändern; `/profile` leitet um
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

## CI/CD (GitHub Actions)

`.github/workflows/ci.yml` (Vorbild: GitLab-CI des Projekts Liga):
- **Pull Request → `main`:** `backend-tests` (Python 3.15: `manage.py check`, `check --deploy` mit generiertem Signing-Key, `DEBUG=True manage.py test`) und `frontend-tests` (Node 26: `npm ci`, `check`, `lint`, `test`) → `e2e-tests` → `security-scan`.
- **`e2e-tests`:** Es gibt keine Browser-E2E-Suite (kein Playwright); der Job ist ein **Container-Smoke-Test**: Produktiv-Image mit Produktiv-Konfiguration (DEBUG=False, Key als Secret-Datei) starten und per `curl` prüfen (`/api/config`, SPA-Routen, OIDC-Discovery inkl. `response_modes_supported`, JWKS, 401 auf geschützten Endpunkten, `/django-admin/` → 404). Bei neuen öffentlichen Endpunkten/Erwartungen dort mitpflegen.
- **`security-scan`:** Trivy `fs` (vuln, secret, config, license; `CRITICAL,HIGH`, `--ignore-unfixed`, `--skip-dirs demo`) und Trivy `image` auf das lokal gebaute Image. Ausnahmen in `.trivyignore` (befristet mit `exp:`).
- **`build-and-push`** (Push auf `main`): Image `linux/amd64` nach `ghcr.io/<owner>/<repo>` (Kleinschreibung), Tags `latest` und `github.run_number`; Login mit `GITHUB_TOKEN` (`packages: write` nur in diesem Job).
- **`trivy-daily`** (Schedule 05:00 UTC, Default-Branch): fs-Scan + Scan von `ghcr.io/…:latest`.
- Trivy läuft als Container (`aquasec/trivy:latest`), DB-Spiegel `public.ecr.aws` gegen ghcr-Rate-Limits. Empfehlung: Branch-Schutz auf `main` mit Pflicht-Check `security-scan`; Package nach dem ersten Push über das Label `org.opencontainers.image.source` mit dem Repo verknüpft (Sichtbarkeit/Pull-Zugriff in den Package settings).

## Issue-Tracker

- Issues liegen auf **GitHub** (`BSApp-DE/Chepri`) und werden **ausschließlich über die GitHub CLI `gh`** gelesen und bearbeitet (kein Codeberg/Forgejo-MCP).
- Lesen: `gh issue list`, `gh issue view <nr> --comments`
- Anlegen/Kommentieren: `gh issue create --body-file <datei> --label …`, `gh issue comment <nr> --body-file <datei>`
- Labels: Features `AI-GEN` + `FEATURE`; Security-Funde `security` + `AI-GEN` + Schweregrad
- **README.md pflegen:** Jede Ticket-Umsetzung aktualisiert `README.md` (Features, Setup, Env-Variablen, Befehle, Projektstruktur).
- **Review-Label:** Nach abgeschlossener Implementierung eines Tickets wird das Label `IN REVIEW` gesetzt (`gh issue edit <nr> --add-label "IN REVIEW"`). Das Issue bleibt offen, bis der Nutzer es nach dem Review schließt.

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

### i18n-Pflichtregeln — NIEMALS verletzen

> **Kein einziger benutzer-sichtbarer Text darf hart im Code stehen.**

Was übersetzt werden muss:
- Alle sichtbaren Labels, Überschriften, Buttons, Fehlermeldungen, Erfolgsmeldungen
- Alle `placeholder`-Attribute (auch Passwort-Masken wie `"••••••••"` und `"000000"`)
- Alle `alt`-Attribute bei funktionalen Bildern (z.B. QR-Code)
- Alle `aria-label`-/`title`-Attribute, die als Text sichtbar oder vorgelesen werden
- Alle `confirm()`-Dialoge

Was **nicht** übersetzt werden muss:
- Produktname (`Chepri`) in der Navbar-Brand
- Reine Unicode-Füllzeichen als visuelle Indikatoren (`—`, `…`) wenn kein Sinngehalt transportiert wird
- Klassen, IDs, technische Attribute

Muster für Svelte-Dateien:
```svelte
<!-- FALSCH -->
<input placeholder="••••••••" />
<span>{count} Berechtigungen</span>

<!-- RICHTIG -->
<input placeholder={$_('profile.password_placeholder')} />
<span>{$_('admin.permissions_count', { values: { count } })}</span>
```

Muster für Interpolation (Zahlen, Namen):
```json
// en.json / de.json
"admin.permissions_count": "{count} permissions"   // EN
"admin.permissions_count": "{count} Berechtigungen" // DE
```
```svelte
{$_('admin.permissions_count', { values: { count: role.permissions.length } })}
```

## Design & Theme (Issue #6)

- Theme: Bootstrap-5.3-Farbmodi, `data-bs-theme` auf `<html>`; Wahl `light|dark|system` in `localStorage['theme']` (`stores/theme.svelte.ts`, `ThemeSwitcher.svelte`). Das blockierende Inline-Script in `app.html` setzt das Theme vor dem ersten Paint; CSP: `spa_index` hasht alle Inline-Skripte des Builds automatisch (kein Backend-Change nötig).
- Markenfarben/Radius/Akzent zentral in `src/lib/styles/chepri.css` (`--chepri-*`, `--bs-primary`). `.btn-primary` nutzt `--chepri-blue-strong` (#3560d0) für AA-Kontrast mit weißem Text.
- Logo (`lib/assets/chepri-logo.svg`, `chepri-mark.svg`) **nur per `<img>`**, nie inline (enthält `<style>` mit generischen Klassen). Favicons/Manifest in `frontend/static/`. Follow-up: Schriftzug in Pfade umwandeln.
- Layouts: `AuthLayout.svelte` (zentrierte Karte, Logo; `AuthCard` nutzt es), `AppLayout.svelte` (Navbar, in `+layout.svelte`). Keine hartkodierten Hell-Farben (`bg-light`, `#f8fafc`) – `bg-body*`-Utilities verwenden.
- DEV im LAN: `.env` (git-ignoriert) mit `ALLOWED_HOSTS=*`; `CSRF_TRUSTED_ORIGINS` braucht jede Origin explizit (keine IP-Wildcards); Vite lauscht mit `host: true`.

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
## Security-Baseline (Issue #1)

- `SECRET_KEY` ist bei `DEBUG=False` Pflicht; fehlend oder bekannter Platzhalter → `ImproperlyConfigured`.
- Passwörter: Argon2 (PBKDF2 nur zum Verifizieren/Upgrade beim Login), Mindestlänge 12.
- Cookies: `chepri_session` (HttpOnly, Lax, Secure in Prod), `chepri_csrftoken` (JS-lesbar für SPA-Header).
- Header (Prod): HSTS, nosniff, Referrer-Policy, X-Frame-Options DENY, COOP same-origin, CSP (`SECURE_CSP`), Permissions-Policy (`backend/middleware.py`, WebAuthn bleibt erlaubt).
- CSP: `img-src 'self' data:` – keine `blob:`-URLs für Bilder (`AvatarCropper` dekodiert per `createImageBitmap`). Keine `style="…"`-Attribute auf HTML-Elementen im Svelte-Markup (blockiert; Klassen oder `style:`-Direktiven nutzen); einzige Ausnahme per Hash (`unsafe-hashes`) ist der Route-Announcer von SvelteKit – bei SvelteKit-Updates die Konsole prüfen. Die CSP gilt nur im Django-Build, nicht im Vite-Dev-Server.
- CSP: kein `unsafe-inline`; das Inline-Bootstrap-Script des SPA-Builds wird in `spa_index` (`backend/urls.py`) per SHA-256-Hash erlaubt. Deshalb `WHITENOISE_INDEX_FILE = False`: „/“ muss über `spa_index` laufen, sonst blockiert der Browser die Skripte (Test `SpaStartPageTests`, CI-Smoke-Test). `form-action` wird für OIDC-Redirects pro Response erweitert (siehe Abschnitt OpenID Connect Provider).
- `check --deploy`: W021 (HSTS-Preload) ist bewusst silenced (Preload ist praktisch irreversibel).
- Tests: `DEBUG=True python manage.py test backend`
- Tests Auth: `DEBUG=True python manage.py test accounts`

## App-Portal (Issue #15)

- `backend/portal/` — `GET /api/portal/apps` (`session_auth`, nicht `django_auth`, wegen MFA-Pflicht): Apps mit `show_in_portal=True` **und** `launch_url`, auf die der Nutzer zugreifen darf. Zugriffsregel zentral in `apps_registry/perms.py` (`user_may_access`, `accessible_profiles`), auch von `ChepriOIDCAdapter.is_user_allowed` genutzt. Antwort nur `id`, `display_name`, `description`, `launch_url`, `logo_url`.
- Frontend: `/` = Portal für angemeldete Nutzer (sonst → `/login`); `lib/api/portal.ts`, `lib/components/portal/AppTile.svelte`; Suche ab > 8 Apps; i18n `portal.*`.
- Tests: `DEBUG=True python manage.py test portal`

## Audit-Log & Sicherheits-Mails (Issue #16)

- `backend/audit/`: `AuditEvent` (UUID, `timestamp`, `actor`/`subject_user` FK **ohne DB-Constraint** + `actor_sub`/`subject_sub` (überleben Nutzerlöschung), `event_type` (TextChoices), `client` FK, `ip`, `user_agent` ≤ 255, `data` JSON). **Append-only:** `save()` auf bestehende Zeile, `delete()` sowie QuerySet-`update/delete/bulk_update` werfen `AppendOnlyError`; Admin read-only; einziger Löschpfad `python manage.py prune_audit --days N` (Default 365, `AuditQuerySet.prune_before`). DB-Trigger-Schutz (z.B. PostgreSQL `BEFORE UPDATE OR DELETE` + eigene DB-Rolle für den Prune-Job) ist optional und nicht eingerichtet.
- Schreiben ausschließlich über `audit.service.record(event_type, request, actor=, subject=, client=, **data)`; wirft nie in den Request-Flow. `sanitize()` verwirft Schlüssel mit `password|code|secret|token|otp|credential|pem` und kürzt Werte (200 Zeichen). Keine Secrets/Codes/Passwörter/Tokens in `data` (Tests).
- **IP:** nur über allauth `get_client_ip`; `X-Forwarded-For` wird nur mit `TRUSTED_PROXY_COUNT` > 0 (→ `ALLAUTH_TRUSTED_PROXY_COUNT`, Default 0) ausgewertet.
- **Erfassung:** allauth-Signale in `audit/signals.py` (login/logout/signup, E-Mail verifiziert/geändert, Passwort geändert/gesetzt/reset, Authenticator hinzugefügt/entfernt, Recovery-Codes neu erzeugt/benutzt, MFA Erfolg/Fehler inkl. E-Mail-Code); Login-Fehlschlag über `AccountAdapter.authentication_failed` (Zugangsdaten werden nie gespeichert, Konto nur verknüpft wenn vorhanden); OIDC-Autorisierung, Refresh verweigert, Token-Widerruf und Session-Widerruf (`DELETE …/auth/sessions`) über `audit/hooks.py`, aufgerufen in `OIDCAuthorizeHardeningMiddleware`; Admin-Aktionen (Nutzer, Gruppen, Apps, Secret-Rotation, Owner/Gruppen/Rollen) direkt in `user_management/api.py` und `apps_registry/api.py`.
- **Sicherheits-Mails (Issue #36):** Content-Dict mit `details` (Zeit inkl. Zeitzone, IP, Browser; leere Zeilen entfallen; Werte ≤ 200 Zeichen via `_clip`) und `notice` (`{title, steps}` → `templates/mail/_notice.html`, „Warst du das nicht?“ mit Schritten und Host als Klartext). **Keine `<a>`/URLs** in diesen Mails (Test `audit.tests.SecurityMailLayoutTests`). `security_content` (Nutzer) und `admin_content` (Admin-Hinweis: betroffenes Konto, `sub`, ausführender Admin) sind Einstiegspunkte; Passwort-Mails unterscheiden geändert/gesetzt/zurückgesetzt über Event-Typ bzw. `data.initial`. Alle 12 Typen (`security_*`) sind in `preview_mails` registriert. Details zum Versand:
- **Sicherheits-Mails** (`audit/notifications.py`, Versand über `mailing.service` mit HTML-/Klartext-Layout `templates/mail/`, DE/EN je `user.locale`, Kataloge in `locale/de`, ohne Links): neues Gerät (Fingerprint IP+UA-Hash `data.fp`, nicht in den letzten 90 Tagen unter `login_success` gesehen; erster Login überhaupt löst keine Mail aus), Passwort geändert/gesetzt/reset, E-Mail geändert (an die **alte** Adresse), Authenticator hinzugefügt/entfernt, Recovery-Codes neu erzeugt/benutzt.
- Endpoints: `GET /api/me/audit` (nur eigene Ereignisse als `subject`, paginiert, Filter `event_type`), `GET /api/audit` (nur Chepri-Admins, sonst 403; Filter `user` (sub), `event_type`, `client`, `date_from`, `date_to`; `page_size` ≤ 100).
- Tests: `DEBUG=True python manage.py test audit` (+ `oidc.tests.AuditTests`).

## Mail-Fundament (Issue #34)

- `backend/mailing/service.py` ist der **einzige Versandweg**: `send(to, content_fn, user=…, request=…)` (Inhalt wird in der Empfängersprache gerendert) bzw. `build_message`; jede fertige Nachricht geht über `dispatch(msg)` (Outbox bzw. synchron bei `MAIL_ASYNC=False`). **allauth (Issue #43):** `AccountAdapter.send_mail` überschreibt allauths `msg.send()` im Request und ruft `dispatch` auf – damit laufen alle Konto-Mails (Verifizierungs-/Login-/Reauth-/Reset-Codes, Reset-Link, Einladung, „Konto existiert“, „Unbekanntes Konto“) über die Outbox; ein SMTP-Ausfall führt nie zu einem 500. Tests: `mailing.tests.AllauthMailOutboxTests` (SMTP-Ausfall, Wächter-Test gegen direkte `send_mail`/`msg.send`-Aufrufe außerhalb von `mailing/`); CI-Smoke-Test: Passwort-Reset im Container ohne SMTP → 200 + Outbox-Zeile. **Asynchron (Issue #38):** `send` rendert sofort und legt die Mail in die DB-Outbox `mailing.OutboundMail` (`outbox.py`; Nachricht Fernet-verschlüsselt, nach `sent`/`failed` geleert, Domain des Empfängers im Klartext); erster Versuch im Daemon-Thread nach `transaction.on_commit` (`MAIL_INLINE_WORKER`), Retries per `manage.py process_outbound_mails --loop` (`entrypoint.sh`; Backoff 10 s, 30 s, 2 min, 10 min, dann `failed`; `SMTPRecipientsRefused`/`SMTPSenderRefused` sofort `failed`; Mails älter als `MAIL_MAX_AGE_SECONDS` (3600) werden verworfen; Claim per `UPDATE … next_attempt_at`, mehrere Worker sicher). Endgültiger Fehler → Audit `mail_delivery_failed` (nur Domain/Grund/Versuche) + Log-Warnung. `MAIL_ASYNC=False` sendet synchron – in `manage.py test` automatisch (`settings.py`), damit `mail.outbox` direkt gefüllt ist; Async-Tests: `mailing.tests.AsyncOutboxTests` (`override_settings(MAIL_ASYNC=True, MAIL_INLINE_WORKER=False)` + `outbox.process_due()`). Ohne laufenden Worker keine Retries. Ein Mail-Inhalt ist ein Dict (`subject`, `heading`, `paragraphs`, optional `code`, `button{label,url}`, `validity`, `details[(label,value)]`, `reason`, `preheader`). Nie eigene `send_mail`-Aufrufe.
- Templates `templates/mail/base.html|base.txt` (Blöcke preheader/title/heading/text/code/button/validity/details/footer; Includes `_code`, `_button` (mit Klartext-URL), `_details`): Tabellenlayout, Inline-Styles, 560 px, `color-scheme` + `prefers-color-scheme: dark`, Autoescape (nie `|safe`). Keine externen Ressourcen; Logo `mailing/assets/logo.png` (96 px aus `frontend/static/icon-192.png`) als Inline-Anhang `cid:chepri-logo` – MIME: `multipart/alternative[text/plain, multipart/related[text/html, image/png]]` (`ChepriMail._add_bodies`, `MIMEPart`).
- Absender `Chepri <adresse>` bei nackter `DEFAULT_FROM_EMAIL`; `ACCOUNT_EMAIL_SUBJECT_PREFIX=''`; Footer-Host aus `CHEPRI_ISSUER` (DEV: Request-Host).
- **Sprache:** `resolve_locale` – `User.locale` (Nutzer oder Lookup über jede E-Mail-Adresse, case-insensitiv), sonst Request-Sprache, sonst `LANGUAGE_CODE`; nie abhängig von `Accept-Language` bei bekanntem Konto.
- allauth: `AccountAdapter.render_mail` → `accounts/mails.py: content_for` (strukturiert für Login-/Reset-Code, E-Mail-Bestätigung, Reset-Link; alle anderen allauth-Mails: Klartext-Template in Absätze zerlegt). Sicherheits-Mails: `audit/notifications.py: security_content`.
- **Konto-Mails (Issue #35, `accounts/mails.py`):** Inhalte als Content-Dict (keine Template-Overrides in `templates/account/email/`). Gültigkeiten kommen aus den Settings (`ACCOUNT_LOGIN_BY_CODE_TIMEOUT`, `…EMAIL_VERIFICATION_BY_CODE_TIMEOUT`, `PASSWORD_RESET_TIMEOUT`). Passwort-Link in drei Varianten über `AccountAdapter.send_password_reset_mail` + ContextVar `mails.mail_kind()` (nur serverseitig gesetzt; `user_management.api._send_invite(request, user, kind)`: `invitation` = Anlegen/Erneut senden, `admin_reset` = `force-password-reset`, Default `reset`). `unknown_account` zeigt den Signup-Link nur bei `ALLOW_REGISTRATION`; in Mails an unverifizierte Adressen (`email_confirmation*`, `unknown_account`, `account_already_exists`) nie nutzergewählte Namen. `AccountAdapter.save_user` setzt `User.locale` aus der Request-Sprache (`de`/`en`). Tests: `mailing.tests.AccountMailVariantTests`. `compile_mo.py` kennt keine Plurale → Einheiten (`%(n)d minute(s)`) sind einzelne msgids.
- **Neue Mail-Typen** in `mailing.registry` per `@register('name')` eintragen (Builder ohne Argumente, Dummy-Daten, Texte erst beim Aufruf übersetzen) und Modul in `registry.load_all()` importieren; `python manage.py preview_mails --output <dir> [--locale de|en]` rendert alle ohne Versand. Tests: `DEBUG=True python manage.py test mailing`.

## Sitzungen & App-Zugriffe (Issue #17)

- `backend/sessions_mgmt/`: `GET /api/me/grants` (Apps mit Refresh-Tokens; erteilt = ältester, zuletzt genutzt = jüngster Token), `DELETE /api/me/grants/{client_id}` (löscht alle Tokens des Nutzers für den Client → nächster Refresh `invalid_grant`; Audit `oidc_token_revoked` mit `via=grant_revoke`; löst Back-Channel-Logout für diese App aus). Admin: `GET|DELETE /api/users/{sub}/sessions[/{id}]`, `GET /api/users/{sub}/grants`, `DELETE …/grants/{client_id}` (Recht `users.change_user` oder Chepri-Admins, sonst 403; unbekannt 404; Audit mit Actor).
- Eigene Sitzungen laufen über allauth headless (`allauth.listSessions/deleteSessions`, Reauth via `reauth.guarded`), bereits auditiert.
- Frontend: `/account/sessions|apps|activity` (`AccountNav`), `/admin/audit` (nur Chepri-Admins), Tabs im Nutzer-Edit-Modal (`UserAccessTab`); Komponenten in `lib/components/sessions/`, API `lib/api/sessions.ts`, `utils/userAgent.ts` (nur Anzeige), i18n `sessions.*`, `grants.*`, `activity.*`, `events.*`.
- Tests: `DEBUG=True python manage.py test sessions_mgmt`

## Registrierungsschutz (Issue #42)

- `backend/signup_protection/`: **ALTCHA selbst gehostet** (Python `altcha` 2.x, npm `altcha` 3.x – beide v2-Protokoll, kein externer Dienst). `GET /api/signup/challenge` (öffentlich, in der Allowlist-Test, `SIGNUP_CHALLENGE_LIMIT` je IP; Antwort mit `exclude_none`, weil die Parameter HMAC-signiert sind und unverändert zurückkommen müssen). HMAC-Keys aus `SECRET_KEY` abgeleitet (`chepri-altcha-…`), optional `ALTCHA_HMAC_KEY`. Algorithmus `PBKDF2/SHA-256`, deterministischer Zähler zwischen `SIGNUP_POW_MIN_COUNTER` und `…_MAX_COUNTER`, Gültigkeit 600 s, Schnellprüfung per Key-Signatur.
- **Prüfung:** `ACCOUNT_SIGNUP_FORM_CLASS = signup_protection.forms.ChepriSignupForm` (Felder `altcha`, `website`); allauths headless `SignupInput` **und** `SignupWebAuthnInput` erben von `BaseSignupForm` → eine Stelle für Passwort- und Passkey-Signup. Reihenfolge: Proof-of-Work (inkl. Replay-Schutz per `cache.add` auf den Signatur-Hash) → Honeypot → Limits (`signup_global`, `signup_domain`, `signup_address`; allauths Ratelimit-Implementierung mit eigener Config `SIGNUP_RATE_LIMITS`, zählt auch Versuche für bestehende Adressen). Fehlercodes `bot_check_failed` / `signup_limited` (generisch, kein Enumeration-Leak); vor Nutzeranlage → keine Mail.
- **Audit:** `signup_blocked` (nur `reason`: `bot_check|honeypot|rate_limit`; max. 1/min je IP+Grund gegen Log-Flooding), `unverified_users_pruned` (`count`, `hours`).
- **Bereinigung:** `manage.py prune_unverified_users [--hours N] [--loop]` (Docker: `entrypoint.sh`, stündlich). Löscht nur Selbstregistrierungen (Audit-Event `signup`, nie Admin-Einladungen) älter als `SIGNUP_UNVERIFIED_MAX_AGE_HOURS`, ohne verifizierte Adresse, Login, Authenticator, Gruppen, Rechte, App-Ownership/-Rollen, nicht staff/superuser.
- **Frontend:** `utils/pow.ts` (Challenge holen, lösen, Payload `base64(JSON{challenge, solution})`), `utils/pow.worker.ts` (Vite-Worker aus `'self'` – keine CSP-Änderung, kein Widget, kein `blob:`); Fallback im Main-Thread. Signup-Wizard: Prüfung direkt vor dem Signup-Request („Browser wird geprüft …“), Honeypot-Feld `visually-hidden`.
- **Tests:** `signup_protection.testing.protection_fields()` liefert gültige Felder für Signup-POSTs in Tests (billiger PoW per `CHEAP_POW`, Prüfung bleibt aktiv). `DEBUG=True python manage.py test signup_protection`; Vitest `pow.test.ts`.
