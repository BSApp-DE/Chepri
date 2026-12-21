<p align="center"><img src="chepri-logo.svg" alt="Chepri" width="160" /></p>

# Chepri

Chepri ist der zentrale **Identity Provider (IdP)** für alle BSApp-Anwendungen. Anwendungen binden sich per **OpenID Connect (OIDC)** an. Fachliche Details stehen in [fachlichkeit.md](fachlichkeit.md).

**Leitprinzip: Sicherheit vor Funktion.** Protokolle werden nicht selbst implementiert, sondern über gepflegte Bibliotheken umgesetzt.

## Features

| Status | Feature |
|---|---|
| ✅ | Design-Grundlage: Hell/Dunkel/System-Theme (Bootstrap-Farbmodi, kein Flackern), Chepri-Logo/Favicons, Markenfarben in `frontend/src/lib/styles/chepri.css`, `AuthLayout`/`AppLayout` |
| ✅ | Frontend-Auth-Client auf allauth headless (Session-Cookie + CSRF-Header, `src/lib/api/allauth.ts`, Session-basierter `AuthStore`, keine Tokens im Browser-Storage) |
| ✅ | Authentifizierung über django-allauth (Session-Cookie + CSRF, kein JWT): Signup mit E-Mail-Code, Login, Passwort-Reset, TOTP, Passkeys (WebAuthn), Recovery-Codes, Pflicht-MFA (Fallback ohne TOTP/Passkey: E-Mail-Code nach dem Passwort); Benutzer-/Rollenverwaltung; Login-UI (Issue #7): Passkey-Button + Conditional UI, Passwort + TOTP/Recovery/E-Mail-Code, Passwort-Reset-Seiten, sicheres `?next=`; Registrierungs-Wizard (Issue #8) unter `/signup` mit Wahl Passkey/Passwort, E-Mail-Code, optionalem TOTP-Setup (QR) und einmaliger Recovery-Code-Anzeige, `/verify-email/[key]` |
| ✅ | Profil & Sicherheit (Issue #9): `/account/profile` (Name, Anzeigename, Sprache, Avatar mit Zuschnitt (verschieben + zoomen, `AvatarCropper.svelte`)/Upload/Löschen, E-Mail ändern) und `/account/security` (Passkeys verwalten, TOTP, Recovery-Codes neu erzeugen, Passwort setzen/ändern) mit Reauth-Modal (Passwort/TOTP/Passkey); die letzte Login-Methode kann nicht entfernt werden (Backend-Middleware) |
| ✅ | Security-Baseline: Argon2, CSP, HSTS u.a. Header, gehärtete Cookies, Django-Admin standardmäßig aus |
| ✅ | Eigenes User-Modell: UUID-`sub`, Profilfelder (Anzeigename, Sprache), sicherer Avatar-Upload (WebP 256×256, ohne Metadaten) |
| 🧩 | App-Verwaltungs-API (Clients, Gruppenbeschränkung, App-Rollen, App-Verantwortliche, Logo) |
| 🛠️ | App-Verwaltungs-Oberfläche `/apps/manage` (Tabs Allgemein · OIDC · Zugriff · Rollen · Verantwortliche; Owner sehen nur ihre Apps ohne Admin-Controls) |
| 🛠️ | App-Portal auf `/`: Kachel-Übersicht der erlaubten Apps (Gruppenbeschränkung, Suche ab > 8 Apps), `GET /api/portal/apps` |
| ✉️ | Mail-Fundament (Issue #34): alle Mails (allauth + Sicherheits-Mails) als HTML + Klartext im Chepri-Design, asynchron über die verschlüsselte Outbox – auch alle allauth-Mails, ein SMTP-Ausfall bricht Signup/Login/Reset nicht ab (Issue #43), Inline-Logo, Absender `Chepri <adresse>`, Sprache nach Nutzerprofil, Vorschau per `preview_mails`; Konto-Mails (Issue #35): eigene DE/EN-Texte inkl. Einladung und Admin-Passwort-Reset, Sprache nach Profil, keine Nutzernamen an unverifizierte Adressen |
| 📜 | Unveränderliches Audit-Log aller sicherheitsrelevanten Ereignisse (append-only, `prune_audit`) und Sicherheits-Mails im gemeinsamen Layout ohne Links (Issue #36: neues Gerät, Passwort geändert/gesetzt/zurückgesetzt, E-Mail, Passkey/TOTP/Recovery-Codes, Admin-Hinweise; Detailtabelle + „Warst du das nicht?“-Box), `GET /api/me/audit`, `GET /api/audit` (Admins) |
| 💻 | Sitzungen & App-Zugriffe: `/account/sessions` (Geräte, einzeln/alle anderen abmelden), `/account/apps` (Zugriff je App widerrufen), `/account/activity` (eigene Ereignisse); Admin: `/admin/audit` und Tabs „Sitzungen“/„App-Zugriffe“ im Nutzer-Dialog; `GET/DELETE /api/me/grants`, `/api/users/{sub}/sessions|grants` |
| 👥 | Admin-Verwaltung (`/admin/users`, `/admin/groups`): Nutzer anlegen/einladen, bearbeiten, deaktivieren (beendet Sitzungen, widerruft Tokens), MFA zurücksetzen (Reauth), Gruppen & Mitglieder, Schutz des letzten Chepri-Admins; Vollverwaltung (Issue #25): Username ändern, E-Mail-Adressen verwalten (hinzufügen/verifizieren/primär/löschen), einzelne Passkeys/TOTP entfernen, Passwort-Reset erzwingen, Avatar entfernen, Nutzer-Aktivität; Chepri-Admin-Konten (auch deaktivierte) nur durch Chepri-Admins änderbar, Benachrichtigung bei Reaktivierung/E-Mail-Wechsel/MFA-Reset (Issue #28); `is_staff`/`is_superuser` nur lesbar; Warnung beim Vergeben der Admin-Gruppe; keine Rechteausweitung über Gruppen: privilegierte Gruppen/Rechte (`users.*`, `auth.*`, `manage_all_clients`) nur durch Chepri-Admins, sonst nur Rechte, die man selbst hat, keine Selbstzuweisung (Issue #30) |
| 🧑‍💻 | Drei Rollen: **Chepri-Admins** (alles), **Chepri-Entwickler** (Permission `apps_registry.create_clients`: Apps registrieren, eigene Apps verwalten und löschen; Ersteller wird Owner) und normale Nutzer |
| 🪪 | OIDC-Provider (Authorization Code + PKCE S256, JWT-Access-Tokens, rotierende Refresh-Tokens mit 30-s-Grace-Window und Reuse-Erkennung (Familien-Widerruf), `typ: at+jwt`, RP-Initiated Logout, Claims `profile`/`email`/`groups`/`roles`) |
| 🔁 | OIDC-Übergabeseiten (Issue #12): Login-Weiterleitung mit App-Logo/-Name, Consent-, Logout-Bestätigungs- („Nur aus App“ / „Auch aus Chepri abmelden“) und Fehlerseite im Chepri-Design (hell/dunkel, DE/EN) |
| 🔔 | OIDC Back-Channel Logout 1.0 (Issue #18): Chepri sendet signierte Logout-Tokens (`events`, `sub`, `sid`, `aud`, `iat`, `jti`, kein `nonce`) an die `backchannel_logout_uri` der betroffenen Apps – bei Logout, Sitzungs-Widerruf, App-Zugriff-Widerruf (nur diese App), Deaktivierung und MFA-Reset; asynchron mit Retries, https-only, SSRF-Schutz, Audit je Ergebnis |
| 🤖 | Registrierungsschutz (Issue #42): selbst gehosteter Proof-of-Work (ALTCHA, kein externer Dienst, CSP unverändert) für Passwort- und Passkey-Signup, Honeypot, Limits gegen Mail-Bombing (je Ziel-Adresse/-Domain/gesamt), geteilter DB-Cache für alle Rate-Limits, automatisches Löschen unbestätigter Selbstregistrierungen, Audit `signup_blocked` |
| 🚪 | Registrierung aus dem App-Login (Issue #40): Link „Konto erstellen“ trägt den Authorize-Request mit, nach Signup (E-Mail-Code, Passkey/TOTP) automatisch zurück zur App; OIDC-`login_hint` füllt die E-Mail auf Login und Signup vor; Registrierung standardmäßig offen (`ALLOW_REGISTRATION=False` = Notaus) |
| 🛣️ | Roadmap: App-Portal, Audit-Log … |

Roadmap und offene Tickets: [GitHub Issues](https://github.com/BSApp-DE/Chepri/issues).

## Stack

- **Backend:** Python 3.15, Django 6.1, Django Ninja 1.7 (< 1.8), django-allauth (headless, MFA), Argon2
- **Frontend:** SvelteKit 3, Svelte 5 (Runes), TypeScript 6, Bootstrap 5 / Sveltestrap, svelte-i18n (DE/EN)
- **Datenbank:** SQLite (Dev); PostgreSQL in Produktion (sobald `POSTGRES_HOST` gesetzt ist)

## Projektstruktur

```
Chepri/
├── backend/
│   ├── backend/        # settings.py, urls.py, middleware.py (Permissions-Policy), tests.py
│   ├── accounts/       # Profil-API, allauth-Adapter, Session-Auth
│   ├── sessions_mgmt/  # App-Zugriffe (Grants) und Admin-Sitzungsverwaltung, Endpoints
│   ├── mailing/        # Mail-Fundament: Versand-Helper, asynchrone Outbox, Registry, preview_mails, Logo; Templates in templates/mail/
│   ├── audit/          # Audit-Log (AuditEvent, Signale, Hooks), Sicherheits-Mails, prune_audit, Endpoints
│   ├── portal/         # App-Portal: GET /api/portal/apps (nur erlaubte, startbare Apps)
│   ├── signup_protection/ # Registrierungsschutz: ALTCHA-Challenge (GET /api/signup/challenge), Signup-Form (Proof-of-Work, Honeypot, Limits), prune_unverified_users, Cache-Tabelle
│   ├── backchannel/    # OIDC Back-Channel Logout: sid-Zuordnung, Outbox, Logout-Token, SSRF-sichere Zustellung, Worker-Command
│   ├── apps_registry/  # App-Verwaltung: Clients, Gruppenbeschränkung, App-Rollen, Owner, Logo
│   ├── oidc/           # OIDC-Provider: Adapter (Claims), Client-Info-API, Template-Tags, CSS, Tests
│   ├── locale/         # gettext-Kataloge (DE) für die Server-Seiten; `python locale/compile_mo.py` kompiliert .po → .mo (kein msgfmt nötig)
│   ├── templates/idp/  # Chepri-Templates für Consent/Logout/Fehler (allauth-Overrides)
│   ├── users/          # User-Modell (UUID-sub), Avatar
│   └── user_management/# Benutzer- & Gruppenverwaltung (API, Rechte, Schutzregeln)
├── frontend/           # SvelteKit-SPA (src/routes, src/lib)
├── docs/               # integration.md: Integrationsanleitung für BSApp-Clients
├── demo/oidc-node/     # Node-Demo-App zum Testen der OIDC-Anbindung (nur Testzwecke)
├── .github/workflows/ci.yml  # CI: Tests + Container-Smoke-Test + Trivy (PR), Build & Push nach ghcr.io (main), täglicher CVE-Scan
├── Dockerfile, docker-compose.yml, entrypoint.sh
├── deploy/komodo/      # Produktions-Stack: compose.yaml, stack.toml, Host-Vorbereitung, Backup, Anleitung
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

**Produktion mit Komodo** (Image aus der Registry, PostgreSQL, Bind-Mounts unter `/srv/chepri`, Backup nach S3, erster Admin): [deploy/komodo/README.md](deploy/komodo/README.md).

Das Image `chepri` enthält Django (API + SPA via whitenoise). `compose` setzt `SECURE_SSL_REDIRECT=False` für lokale Tests ohne TLS; in Produktion hinter einem TLS-Proxy `SECURE_PROXY_SSL_HEADER` setzen.

## Befehle

| Befehl | Zweck |
|---|---|
| `DEBUG=True python manage.py test backend` | Backend-Tests |
| `python manage.py preview_mails --output <dir> [--locale de\|en]` | Alle Mail-Typen mit Dummy-Daten als `.html`/`.txt` rendern (ohne Versand; Logo `cid:` wird im Browser nicht angezeigt) |
| `python manage.py prune_audit --days 365` | Audit-Ereignisse älter als N Tage löschen (einziger Löschpfad) |
| `python manage.py end_all_sessions` | Alle Sitzungen beenden (einmalig beim Deployment des 2FA-Session-Nachweises, Issue #29; Nutzer müssen sich neu anmelden) |
| `python manage.py prune_rotated_tokens` | Rotierte Refresh-Token-Records (Grace/Reuse-Erkennung) aufräumen |
| `python manage.py process_backchannel_logouts [--loop]` | Back-Channel-Logout-Zustellungen inkl. Retries abarbeiten (in Docker per `entrypoint.sh` als `--loop` gestartet) |
| `python manage.py process_outbound_mails [--loop]` | Mail-Outbox abarbeiten (Retries, Aufräumen nach 7 Tagen; in Docker per `entrypoint.sh` als `--loop` gestartet). Ohne laufenden Worker gibt es keine Retries – außerhalb von Docker per Cron/systemd starten |
| `python manage.py prune_unverified_users [--hours 24] [--loop]` | Unbestätigte Selbstregistrierungen löschen (nie eingeladene, angemeldete, privilegierte oder Konten mit Faktor/Gruppe/App-Bezug; in Docker per `entrypoint.sh` stündlich) |
| `python manage.py check --deploy` | Härtungs-Checks (mit `DEBUG=False` + Prod-Env) |
| `npm run check` / `lint` / `format` / `build` / `test` | Frontend (`test` = Vitest, z.B. `safeNext()`) |

## Umgebungsvariablen

| Variable | Default | Beschreibung |
|---|---|---|
| `SECRET_KEY` | – | **Pflicht** bei `DEBUG=False`; fehlend/Platzhalter → Start schlägt fehl |
| `DEBUG` | `False` | Nur lokal `True` |
| `ALLOWED_HOSTS` | leer | Kommagetrennt, kein Wildcard-Default |
| `CSRF_TRUSTED_ORIGINS` | leer | Kommagetrennt (inkl. Schema); keine IP-Wildcards – im LAN-Dev jede Origin (`http://10.0.1.4:5173`) auflisten |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | Frontend-Origins |
| `ALLOW_REGISTRATION` | `True` | Öffentliche Registrierung (standardmäßig offen, auch aus dem OIDC-Flow einer App); `False` = Notaus |
| `ALTCHA_HMAC_KEY` | leer (aus `SECRET_KEY` abgeleitet) | Optional eigener HMAC-Key für die Proof-of-Work-Challenges der Registrierung |
| `SIGNUP_POW_COST`, `SIGNUP_POW_MIN_COUNTER`, `SIGNUP_POW_MAX_COUNTER` | `1000`, `1000`, `4000` | Rechenaufwand der Registrierungs-Challenge (PBKDF2-Iterationen je Versuch, Zähler-Spanne; ca. 0,5–2 s im Browser) |
| `SIGNUP_CHALLENGE_LIMIT` | `30/m/ip` | Abruf von Challenges je IP |
| `SIGNUP_ADDRESS_LIMIT`, `SIGNUP_DOMAIN_LIMIT`, `SIGNUP_GLOBAL_LIMIT` | `3/h/key`, `100/h/key`, `500/h/key` | Registrierungen je Ziel-Adresse, je Ziel-Domain und insgesamt (gegen Mail-Bombing; Format `Anzahl/Dauer/key`) |
| `SIGNUP_UNVERIFIED_MAX_AGE_HOURS` | `24` | Unbestätigte Selbstregistrierungen werden danach gelöscht |
| `TRUSTED_PROXY_COUNT` | `0` | Anzahl vertrauenswürdiger Reverse-Proxys; `0` = `X-Forwarded-For` wird nie ausgewertet (Client-IP für Rate-Limits/Audit) |
| `ENABLE_DJANGO_ADMIN` | `False` | Mountet `/django-admin/` (sonst 404); Login läuft über den allauth-Login (MFA Pflicht), nicht über das Django-Formular; in Produktion zeigt `check --deploy` eine Warnung |
| `SECURE_SSL_REDIRECT` | `True` | Nur bei `DEBUG=False`; hinter TLS-Proxy ggf. `False` |
| `SECURE_PROXY_SSL_HEADER` | leer | z.B. `HTTP_X_FORWARDED_PROTO,https` (nur hinter vertrauenswürdigem Proxy) |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | siehe `.env.example` | SMTP |
| `POSTGRES_HOST` | leer | Gesetzt → PostgreSQL statt SQLite |
| `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `5432`, `chepri`, `chepri`, leer | PostgreSQL-Zugang (nur mit `POSTGRES_HOST`) |
| `SQLITE_PATH` | `backend/db.sqlite3` | Pfad der SQLite-Datenbank; in Docker in ein gemountetes **Verzeichnis** legen (z.B. `/app/data/db.sqlite3`, das Journal liegt daneben) |
| `MEDIA_ROOT` | `backend/media` | Speicherort der Avatare (außerhalb des Static-Roots; in Docker als Volume mounten) |
| `DEFAULT_FROM_EMAIL` | `noreply@chepri.local` | Absender |
| `CHEPRI_ISSUER` | leer (DEV) | **Pflicht** bei `DEBUG=False`: öffentliche `https://`-URL des OIDC-Issuers |
| `BACKCHANNEL_ALLOW_PRIVATE_HOSTS` | leer | Kommagetrennte Hostnamen, deren Back-Channel-Logout-URI auf private/Loopback-Adressen auflösen darf (nur interne Deployments; sonst blockiert der SSRF-Schutz) |
| `BACKCHANNEL_INLINE_WORKER` | `True` | Erster Zustellversuch in einem Hintergrund-Thread direkt nach dem Request; Retries übernimmt `process_backchannel_logouts --loop` |
| `MAIL_ASYNC` | `True` | Mails asynchron über die DB-Outbox versenden; `False` = synchron im Request (Tests nutzen das automatisch) |
| `MAIL_INLINE_WORKER` | `True` | Erster Versandversuch in einem Hintergrund-Thread direkt nach dem Request; Retries übernimmt `process_outbound_mails --loop` |
| `MAIL_MAX_AGE_SECONDS` | `3600` | Ältere Mails werden nicht mehr zugestellt (Codes/Links sind dann abgelaufen) |
| `OIDC_PRIVATE_KEYS_FILE` / `OIDC_PRIVATE_KEY` | – | **Pflicht** bei `DEBUG=False`: Signing-Key(s) (RSA, RS256) als JSON-Datei bzw. einzelnes PEM; nie committen |
| `WEBAUTHN_RP_ID` | `localhost` | WebAuthn Relying-Party-ID (Domain, unter der Passkeys gelten) |

## OIDC-Provider

Technische Details, Key-Erzeugung und Key-Rotation: Abschnitt „OpenID Connect Provider“ in [CLAUDE.md](CLAUDE.md). Discovery: `<CHEPRI_ISSUER>/.well-known/openid-configuration`. Clients (Apps) werden über die App-Verwaltungs-API (`/api/apps`, Swagger: `/api/docs`) oder im Django-Admin (`ENABLE_DJANGO_ADMIN=True`) angelegt – Chepri-Admins (Gruppe `Chepri-Admins`) verwalten alle Apps, App-Verantwortliche nur ihre eigenen (Redirect-URIs, Secret-Rotation, Gruppenbeschränkung, App-Rollen, Logo) – im Browser unter `/apps/manage`; PKCE (S256) ist für alle Clients Pflicht.

**Integration für BSApps:** [docs/integration.md](docs/integration.md) – Anleitung (Django + SvelteKit, Authlib, ausfallsicheres BFF-Muster mit Refresh, Back-Channel-Logout, RFC-9068-Validierung, Security-Checkliste).

**Zustimmung:** Der Consent-Screen erscheint nur beim ersten Verbinden einer App (bzw. wenn sie zusätzliche Scopes anfragt oder `prompt=consent` sendet). Unter „Apps“ im Konto lässt sich der Zugriff widerrufen; danach wird wieder gefragt. Pro App (Tab „OIDC“) steuern Chepri-Admins, ob die Zustimmung erforderlich ist (Standard: ja), und Admins/Verantwortliche legen **Pflicht-Berechtigungen** fest, die auf dem Consent-Screen gesperrt und immer enthalten sind (`openid` ist immer Pflicht).

**Demo-App zum Testen:** `demo/oidc-node/` ist eine kleine Node-App (Code + PKCE, Userinfo, Refresh, RP-Logout, Back-Channel-Logout) gegen den Dev-Server – siehe [demo/oidc-node/README.md](demo/oidc-node/README.md).

**Back-Channel Logout (Issue #18):** Pro App im Tab „OIDC“ die Back-Channel-Logout-URI (https) und optional „sid verlangen“ setzen. Discovery meldet `backchannel_logout_supported` und `backchannel_logout_session_supported`; ID-Tokens enthalten `sid` (auch nach explizitem Consent, Issue #31). Details und Grenzen (Outbox, Retries, kein Task-Queue): Abschnitt „Back-Channel Logout“ in [CLAUDE.md](CLAUDE.md).

**Übergabeseiten (Issue #12):** Consent, Logout-Bestätigung und Fehler sind server-gerenderte Django-Templates (`backend/templates/idp/oidc/`, Styles `oidc/static/oidc/idp.css`, Sprache per `Accept-Language`). Die Login-Seiten der SPA zeigen über `GET /api/oidc/client-info` (öffentlich, nur bei exakt registrierter `redirect_uri`) App-Logo und -Name. Fehlerseiten zeigen nur feste, übersetzte Texte – nie Query-Parameter – und leiten nie auf nicht registrierte URIs weiter. `prompt=login` beendet die Chepri-Session und führt zum vollständigen Neu-Login; `max_age` wird von allauth nicht ausgewertet.

## Sicherheitshinweise

- Passwörter: Argon2 (PBKDF2 nur zum Verifizieren/Upgrade beim Login), Mindestlänge 12.
- Cookies: `chepri_session` (HttpOnly, SameSite=Lax), `chepri_csrftoken` (JS-lesbar für die SPA); in Produktion `Secure`.
- Header in Produktion: CSP (ohne `unsafe-inline`; Inline-Script des SPA per Hash), HSTS, `nosniff`, Referrer-Policy, `X-Frame-Options: DENY`, COOP `same-origin`, Permissions-Policy (WebAuthn bleibt erlaubt).
- Auth: Session-Cookie + CSRF, keine Tokens im Browser; MFA Pflicht (TOTP/Passkey, sonst E-Mail-Code; Code-Login allein gesperrt); Rate-Limits (login 10/min/IP, fehlgeschlagene Logins 5/5 min, signup 20/min/IP, Passwort-Reset 5/min/Key u.a.) über einen geteilten DB-Cache (alle Worker); Registrierung mit Proof-of-Work, Honeypot und Limits je Ziel-Adresse/-Domain/gesamt; Account-Enumeration unterbunden; Details in `CLAUDE.md`.
- Django-Admin ist standardmäßig deaktiviert.
- App-Verwaltung: jeder Endpoint mit Objekt-Check (Admin/Owner, sonst 404), Secret nur einmal sichtbar, exakte https-Redirect-URIs, Logos über die Avatar-Pipeline (max. 1 MB).
- Avatare: max. 2 MB, Typ per Inhalt geprüft (nur JPEG/PNG/WebP), Re-Encode zu WebP ohne Metadaten, zufällige Dateinamen, Auslieferung nur per API-View mit `nosniff`.
- `check --deploy` besteht; `security.W021` (HSTS-Preload) ist bewusst silenced, weil Preload praktisch irreversibel ist.
- **Dieses README wird von jedem Ticket aktualisiert.**

## Lizenz

Siehe [LICENSE](LICENSE).
