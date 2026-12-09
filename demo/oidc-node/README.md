# Chepri OIDC Demo (Node)

Kleine Test-App (Relying Party) für die Chepri-OIDC-Anbindung. **Nur für Testzwecke** – Sessions liegen im Speicher, es gibt kein Hardening.

Zeigt: Authorization Code + PKCE (S256), ID-Token-Claims, Userinfo, Refresh-Token-Rotation, RP-Initiated Logout und Back-Channel Logout (inkl. Prüfung des `logout+jwt`).

## Start

Voraussetzung: Node ≥ 22, Chepri läuft im DEV-Modus (`DEBUG=True`, Backend auf `http://localhost:8000`, Frontend gebaut und von Django ausgeliefert oder per Vite-Proxy erreichbar, damit `/login` existiert).

1. In Chepri unter `/apps/manage` eine App anlegen (Typ confidential) und eintragen:
   - Redirect-URI: `http://localhost:3000/callback`
   - Post-Logout-Redirect-URI: `http://localhost:3000/`
   - Tab „OIDC“ → Back-Channel-Logout-URI: `http://localhost:3000/backchannel-logout` (http nur im DEV-Modus erlaubt)
   - `client_secret` einmalig kopieren.
2. Konfiguration:
   ```bash
   cd demo/oidc-node
   cp .env.example .env     # OIDC_CLIENT_ID und OIDC_CLIENT_SECRET eintragen
   npm install
   npm start                # http://localhost:3000
   ```
3. `http://localhost:3000` öffnen → „Mit Chepri anmelden“. 2FA ist Pflicht; ein E-Mail-Code erscheint in der Backend-Konsole.

## Hinweise

- App **auf dem Host** starten, nicht im Container: Issuer und Redirect-URI müssen für Browser und App identisch (`localhost`) sein.
- Für eine public App (ohne Secret) `OIDC_CLIENT_SECRET` leer lassen.
- Back-Channel: Chepri sendet nur an `http://localhost`/https; private Adressen werden blockiert. Das Ergebnis steht in der Konsole der Demo (`[backchannel] OK …`). Retries laufen über `manage.py process_backchannel_logouts --loop`.
- „Token erneuern“ testet Refresh-Rotation (Scope `offline_access`).
