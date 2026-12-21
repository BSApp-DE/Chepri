# Fachlichkeit – Chepri

> Chepri (nach dem ägyptischen Gott der Skarabäen, Symbol für Identität) ist der zentrale
> Identity Provider (IdP) für alle BSApp-Anwendungen. Vorbild: Pocket ID — schlicht und
> modern, aber mit mehr Funktionen.

## Leitprinzip

**Sicherheit vor Funktion.** Lieber funktioniert etwas nicht, als dass an der Sicherheit
gespart wird. Protokolle (OIDC, OAuth 2.0, WebAuthn, TOTP) werden **nicht selbst
implementiert**, sondern über gut gewartete Bibliotheken umgesetzt:

| Bereich | Bibliothek |
|---|---|
| Accounts, Registrierung, E-Mail-Verifizierung, Passwort-Reset | `django-allauth` (`allauth.account`) |
| MFA: TOTP, WebAuthn/Passkeys (via `fido2`), Recovery-Codes | `django-allauth` (`allauth.mfa`) |
| Sitzungsverwaltung | `django-allauth` (`allauth.usersessions`) |
| SPA-Anbindung (Session-Cookie + CSRF) | `django-allauth` (`allauth.headless`, Client `browser`) |
| OIDC Identity Provider | `django-allauth` (`allauth.idp.oidc`) |
| Passwort-Hashing | Argon2 (`argon2-cffi`) |

## Rollen

| Rolle | Beschreibung |
|---|---|
| **Endnutzer** | Registriert sich, meldet sich an, verwaltet eigene Login-Methoden, Profil, Sitzungen und App-Zugriffe; sieht im App-Portal seine Apps. |
| **Chepri-Admin** | Verwaltet Benutzer, Gruppen, alle Apps (OIDC-Clients), App-Verantwortliche; sieht das globale Audit-Log. |
| **App-Verantwortlicher** | Pflegt nur die ihm zugeordneten Apps: Redirect-URIs, Secret-Rotation, Gruppenbeschränkung, App-Rollen und deren Zuweisung. |

## Login-Methoden (MFA ist immer Pflicht)

1. **Passkey / WebAuthn** — bevorzugte Methode, gilt allein als starke Authentifizierung (User Verification Pflicht).
2. **Passwort + TOTP** (Authenticator-App).
3. **Fallback: Passwort + E-Mail-Code** — für Nutzer, die weder Passkey noch TOTP eingerichtet haben.

- **Recovery-Codes** für den Verlust von Passkey-/TOTP-Gerät.
- Passwort-Reset per E-Mail darf den zweiten Faktor **nicht** umgehen.

## Registrierung

- Offene Registrierung – **standardmäßig an**, weil Chepri der IdP aller Apps ist; `ALLOW_REGISTRATION=False` ist nur der Notaus – mit **Pflicht-E-Mail-Verifizierung** (Code).
- **Registrierung aus einer App:** Kommt ein Nutzer über den OIDC-Login einer App, kann er sich direkt registrieren und landet danach wieder in der App; die App kann die E-Mail per `login_hint` vorschlagen (nur Vorbelegung, Zuordnung immer über `sub`).
- **Schutz gegen Bots und Missbrauch:** selbst gehosteter Proof-of-Work (ALTCHA, ohne externe Dienste und Tracking), Honeypot, Limits je Ziel-Adresse/-Domain/gesamt (kein Mail-Bombing über Chepri); unbestätigte Selbstregistrierungen werden nach 24 h gelöscht.
- Konto ist erst nach Verifizierung nutzbar.
- Nutzer wählt seine Login-Methode frei (Passkey wird prominent empfohlen); jede Variante erfüllt MFA.

## Profil

Basis-Profil: Benutzername, E-Mail (+ verifiziert), Vorname, Nachname, Anzeigename,
**Profilbild (Upload)**, Sprache. Unveränderliche UUID als OIDC-`sub`.

## Apps & Zugriff

- **Standard:** Jeder aktive Nutzer darf sich an jeder App anmelden; die App verwaltet ihre Rechte meist selbst.
- **Optional pro App:** Beschränkung auf Gruppen.
- **Optional pro App:** App-Rollen werden in Chepri gepflegt (Zuweisung an Nutzer/Gruppen) und als Claim ausgeliefert.
- **App-Portal:** Kachel-Übersicht aller Apps, auf die der Nutzer Zugriff hat.

## OIDC-Profil

- Authorization Code Flow mit **PKCE (S256) Pflicht**, exakte Redirect-URI-Prüfung.
- Scopes/Claims: `openid`, `profile`, `email`, `groups`, `roles`.
- **JWT Access Tokens** (RFC 9068), kurzlebig; **rotierende Refresh Tokens** (RFC 6749 / RFC 9700).
- **RP-Initiated Logout** und **Back-Channel Logout**.
- Client Credentials (Service-Accounts): Phase 2. Consent-Screen: pro App steuerbar (Standard: Zustimmung erforderlich, Abschalten nur durch Chepri-Admins) mit Pflicht-Scopes, die Nutzer nicht abwählen können (`openid` immer).

### Ausfallsicherheit der BSApps (Integrationsmuster)

Anwendungen wie die Ligaverwaltung dürfen durch einen kurzen Chepri-Ausfall im laufenden
Betrieb **nicht** unbrauchbar werden. Standardmuster (BFF, OIDC-konform, kein eigenes Protokoll):

1. Login über Chepri → BSApp-Backend prüft ID-Token → BSApp stellt **eigene** Session/Tokens aus.
2. Chepri-Refresh-Token bleibt ausschließlich im BSApp-Backend.
3. Hintergrund-Refresh (z. B. alle 15 min):
   - Chepri bestätigt → weiter
   - Chepri lehnt ab (`invalid_grant`, gesperrt) → Sitzung **sofort** beenden
   - Chepri nicht erreichbar → weiterarbeiten innerhalb einer **Kulanzzeit** (pro App konfigurierbar, z. B. 12 h)
4. Back-Channel-Logout beendet Sitzungen aktiv: Chepri sendet bei Logout, Sitzungs-/Zugriffs-Widerruf, Sperrung und MFA-Reset ein Logout-Token an die betroffenen Apps (asynchron, mit Wiederholungen; Chepri-Ausfall oder nicht erreichbare App → die App fällt auf den Hintergrund-Refresh aus Punkt 3 zurück).

Nur **neue** Logins sind während eines Chepri-Ausfalls nicht möglich.

## Sicherheitsfunktionen über Pocket ID hinaus

- Unveränderliches **Audit-Log** aller sicherheitsrelevanten Ereignisse (append-only; Nutzer sehen eigene, Chepri-Admins alle Ereignisse; Aufbewahrung 365 Tage per `prune_audit`).
- **Sicherheits-Mails**: Login von neuem Gerät, Änderung von Passkey/TOTP/Passwort/E-Mail.
- **Sitzungs- und Geräteverwaltung**: aktive Sitzungen und erteilte App-Zugriffe einsehen und widerrufen.
- **Recovery-Codes**.

## Nicht im Scope

- LDAP/AD-Sync
- Social Login
- Branding-/Theming-Admin (Design und Logo werden fest im Code umgesetzt)
- SAML (nicht benötigt)
- Django-Admin in Produktion (nur per ENV-Flag für Notfälle/Dev)

## UI

Orientierung an Pocket ID (zentrierte Karten, Portal als Kachel-Grid), aufbauend auf dem
bestehenden Bootstrap/Sveltestrap-Design, mit **Dark Mode**. DE/EN via svelte-i18n.

**Logo:** `chepri-logo.svg` (Skarabäus mit Pfeil in blau-goldenen Ringen, Schriftzug „Chepri“).
**Markenfarben:** Blau `#4C7EF3` (Primärfarbe), Rot `#E8483A`, Gold `#F2BB3A`, Anthrazit `#2B2B2E`.
