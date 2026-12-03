<p align="center"><img src="chepri-logo.svg" alt="Chepri" width="160" /></p>

# Chepri

Chepri ist der zentrale **Identity Provider (IdP)** für alle BSApp-Anwendungen. Anwendungen binden sich per **OpenID Connect (OIDC)** an. Fachliche Details stehen in [fachlichkeit.md](fachlichkeit.md).

**Leitprinzip: Sicherheit vor Funktion.** Protokolle werden nicht selbst implementiert, sondern über gepflegte Bibliotheken umgesetzt.

## Features

| Status | Feature |
|---|---|
| ✅ | Zweistufiger Login (Passwort + E-Mail-PIN/TOTP), Benutzer-/Rollenverwaltung |
| ✅ | Security-Baseline: Argon2, CSP, HSTS u.a. Header, gehärtete Cookies, Django-Admin standardmäßig aus |
| ✅ | Eigenes User-Modell: UUID-`sub`, Profilfelder (Anzeigename, Sprache), sicherer Avatar-Upload (WebP 256×256, ohne Metadaten) |
| 🛣️ | Roadmap: allauth-Integration, Passkeys, OIDC-Provider, App-Portal, Audit-Log … |

Roadmap und offene Tickets: [GitHub Issues](https://github.com/BSApp-DE/Chepri/issues).

## Stack

- **Backend:** Python 3.15, Django 6.1, Django Ninja 1.7 (< 1.8), django-ninja-jwt, Argon2
- **Frontend:** SvelteKit 3, Svelte 5 (Runes), TypeScript 6, Bootstrap 5 / Sveltestrap, svelte-i18n (DE/EN)
- **Datenbank:** SQLite (Dev); PostgreSQL/MySQL für Produktion

## Projektstruktur

```
Chepri/
├── backend/
│   ├── backend/        # settings.py, urls.py, middleware.py (Permissions-Policy), tests.py
│   ├── accounts/       # Auth, MFA
│   ├── users/          # User-Modell (UUID-sub), Avatar
│   └── user_management/# Benutzer & Gruppen
├── frontend/           # SvelteKit-SPA (src/routes, src/lib)
├── Dockerfile, docker-compose.yml, entrypoint.sh
├── chepri-logo.svg
└── fachlichkeit.md
```

## Setup (Entwicklung)

```bash
cp backend/.env.dev.example backend/.env     # DEBUG=True, Dev-Werte

cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver                   # http://localhost:8000 (API-Docs: /api/docs)

cd ../frontend
npm install
npm run dev                                  # http://localhost:5173
```

## Setup (Docker)

```bash
cp .env.example .env    # SECRET_KEY etc. setzen
docker compose up --build
```

Das Image `chepri` enthält Django (API + SPA via whitenoise). `compose` setzt `SECURE_SSL_REDIRECT=False` für lokale Tests ohne TLS; in Produktion hinter einem TLS-Proxy `SECURE_PROXY_SSL_HEADER` setzen.

## Befehle

| Befehl | Zweck |
|---|---|
| `DEBUG=True python manage.py test backend` | Backend-Tests |
| `python manage.py check --deploy` | Härtungs-Checks (mit `DEBUG=False` + Prod-Env) |
| `npm run check` / `lint` / `format` / `build` | Frontend |

## Umgebungsvariablen

| Variable | Default | Beschreibung |
|---|---|---|
| `SECRET_KEY` | – | **Pflicht** bei `DEBUG=False`; fehlend/Platzhalter → Start schlägt fehl |
| `DEBUG` | `False` | Nur lokal `True` |
| `ALLOWED_HOSTS` | leer | Kommagetrennt, kein Wildcard-Default |
| `CSRF_TRUSTED_ORIGINS` | leer | Kommagetrennt (inkl. Schema) |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | Frontend-Origins |
| `ALLOW_REGISTRATION` | `False` | Öffentliche Registrierung |
| `ENABLE_DJANGO_ADMIN` | `False` | Mountet `/django-admin/` (sonst 404) |
| `SECURE_SSL_REDIRECT` | `True` | Nur bei `DEBUG=False`; hinter TLS-Proxy ggf. `False` |
| `SECURE_PROXY_SSL_HEADER` | leer | z.B. `HTTP_X_FORWARDED_PROTO,https` (nur hinter vertrauenswürdigem Proxy) |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | siehe `.env.example` | SMTP |
| `MEDIA_ROOT` | `backend/media` | Speicherort der Avatare (außerhalb des Static-Roots; in Docker als Volume mounten) |
| `DEFAULT_FROM_EMAIL` | `noreply@chepri.local` | Absender |
| `MFA_APP_NAME` | `Chepri` | Name in der Authenticator-App |

## Sicherheitshinweise

- Passwörter: Argon2 (PBKDF2 nur zum Verifizieren/Upgrade beim Login), Mindestlänge 12.
- Cookies: `chepri_session` (HttpOnly, SameSite=Lax), `chepri_csrftoken` (JS-lesbar für die SPA); in Produktion `Secure`.
- Header in Produktion: CSP (ohne `unsafe-inline`; Inline-Script des SPA per Hash), HSTS, `nosniff`, Referrer-Policy, `X-Frame-Options: DENY`, COOP `same-origin`, Permissions-Policy (WebAuthn bleibt erlaubt).
- Django-Admin ist standardmäßig deaktiviert.
- Avatare: max. 2 MB, Typ per Inhalt geprüft (nur JPEG/PNG/WebP), Re-Encode zu WebP ohne Metadaten, zufällige Dateinamen, Auslieferung nur per API-View mit `nosniff`.
- `check --deploy` besteht; `security.W021` (HSTS-Preload) ist bewusst silenced, weil Preload praktisch irreversibel ist.
- **Dieses README wird von jedem Ticket aktualisiert.**

## Lizenz

Siehe [LICENSE](LICENSE).
