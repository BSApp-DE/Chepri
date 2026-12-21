# Chepri-Integrationsanleitung für BSApp-Clients

Anleitung, mit der jede BSApp (Django + SvelteKit) Chepri per **OpenID Connect** anbindet und einen **kurzen Chepri-Ausfall übersteht** (Beispiel Ligaverwaltung: Der Wettkampf läuft weiter, auch wenn Chepri 20 Minuten nicht erreichbar ist).

Das Muster ist kein eigenes Protokoll, sondern eine Kombination von Standards: OIDC Core (Authorization Code + PKCE), BFF nach *OAuth 2.0 for Browser-Based Applications*, RFC 9068 (JWT Access Tokens), RFC 9700 (OAuth Security BCP) und OIDC Back-Channel Logout 1.0. Spezifikationslinks: [Referenzen](#12-referenzen).

> Die Code-Snippets sind **Minimal-Referenzen**, keine fertige App. Ein lauffähiger Test-RP (Node) liegt in `demo/oidc-node/`.

## Inhalt

1. [Architektur-Überblick](#1-architektur-überblick)
2. [App in Chepri registrieren](#2-app-in-chepri-registrieren)
3. [Discovery, Scopes und Claims](#3-discovery-scopes-und-claims)
4. [Login mit Authlib (Django)](#4-login-mit-authlib-django)
5. [BFF-Muster: Session und Refresh-Token](#5-bff-muster-session-und-refresh-token)
6. [Background-Refresh und Ausfallsicherheit](#6-background-refresh-und-ausfallsicherheit)
7. [Back-Channel-Logout-Receiver](#7-back-channel-logout-receiver)
8. [Access Tokens validieren (API-zu-API)](#8-access-tokens-validieren-api-zu-api)
9. [Logout (RP-initiated)](#9-logout-rp-initiated)
10. [SvelteKit-Frontend](#10-sveltekit-frontend)
11. [Security-Checkliste](#11-security-checkliste)
12. [Referenzen](#12-referenzen)

---

## 1. Architektur-Überblick

```
Browser (SvelteKit)  ──Session-Cookie──▶  BSApp-Backend (Django, "BFF" + Confidential Client)
                                              │  Authorization Code + PKCE, Refresh, Userinfo
                                              ▼
                                           Chepri (OIDC-Provider)
                                              │  Back-Channel-Logout (POST logout_token)
                                              ▼
                                           BSApp-Backend  /auth/oidc/backchannel-logout
```

Grundregeln:

- **Der Browser sieht nie Chepri-Tokens.** Das BSApp-Backend ist der OIDC-Client (*confidential*), tauscht den Code und hält ID-/Access-/Refresh-Token **serverseitig**. Der Browser bekommt nur das Session-Cookie der BSApp.
- **Die BSApp-Session ist von Chepri entkoppelt.** Nach dem Login läuft die BSApp mit ihrer eigenen Session weiter; Chepri wird nur für Refresh, Back-Channel-Logout und Neu-Logins gebraucht. Ein Chepri-Ausfall beendet laufende Sessions daher **nicht sofort** ([Abschnitt 6](#6-background-refresh-und-ausfallsicherheit)).
- **Chepri kann Sessions aktiv beenden**: per `invalid_grant` beim Refresh (Nutzer deaktiviert, Grant widerrufen, Gruppenzugriff entzogen, Token-Reuse) oder per Back-Channel-Logout.

## 2. App in Chepri registrieren

Apps legen Chepri-Admins und Entwickler (Gruppe `Chepri-Entwickler`) im Browser unter `/apps/manage` an, oder per API (`POST /api/apps`, Swagger: `/api/docs`). Chepri konfiguriert Clients serverseitig hart: Grants `authorization_code` + `refresh_token`, Response-Type `code`, **PKCE S256 für alle Clients**, keine Wildcards.

| Einstellung | Hinweis |
|---|---|
| **Client-Typ** | Für eine BSApp mit Django-Backend immer **confidential** (BFF). `public` nur für Clients ohne sicheren Speicher für ein Secret – für BSApps nicht vorgesehen. |
| **client_id / client_secret** | Das Secret wird **nur einmal** nach dem Anlegen bzw. einer Rotation (`rotate-secret`) angezeigt und ist in Chepri nur gehasht gespeichert. Als Secret ablegen (Env/Secret-Store), nie im Repo. |
| **Redirect-URIs** | Exakter String-Vergleich, `https://` (Ausnahme: `http://localhost` im Chepri-DEV-Betrieb), keine Wildcards, keine Fragmente, max. 20. Beispiel: `https://liga.example.com/auth/oidc/callback`. |
| **Post-Logout-Redirect-URIs** | Gleiche Regeln. Beispiel: `https://liga.example.com/`. |
| **Scopes** | `openid profile email groups roles offline_access`. `openid` ist immer Pflicht; weitere **Pflicht-Scopes** je App im Tab „OIDC“. `offline_access` ist nötig, um ein Refresh-Token zu bekommen. |
| **Consent** | Standard: Zustimmung erforderlich (wird je Nutzer/App gemerkt). Abschalten dürfen nur Chepri-Admins. |
| **Gruppenbeschränkung** | „Zugriff für Gruppen“: leer = alle aktiven Nutzer. Wird beim Login **und bei jedem Refresh** geprüft. |
| **App-Rollen** | In Chepri je App definiert und Nutzern/Gruppen zugewiesen → Claim `roles`. |
| **Back-Channel-Logout-URI** | `https://liga.example.com/auth/oidc/backchannel-logout`; Schalter „Session-ID erforderlich“ (`backchannel_logout_session_required`) einschalten, die BSApp gleicht per `sid` ab. |
| **offline_grace_hours** | Chepri speichert den Wert je App (Default 12, 0–8760), **liefert ihn aber nicht an die App aus**. Die BSApp spiegelt ihn in ihrer eigenen Konfiguration (`CHEPRI_OFFLINE_GRACE_HOURS`, [Abschnitt 6](#6-background-refresh-und-ausfallsicherheit)). |

Die BSApp braucht danach nur drei Werte: **Issuer-URL**, **client_id**, **client_secret**.

## 3. Discovery, Scopes und Claims

**Discovery:** `<CHEPRI_ISSUER>/.well-known/openid-configuration` (z. B. `https://chepri.example.com/.well-known/openid-configuration`). Daraus kommen alle Endpoints: `authorization_endpoint`, `token_endpoint`, `userinfo_endpoint`, `jwks_uri`, `end_session_endpoint`, `revocation_endpoint`, `introspection_endpoint`.

> Die Discovery nennt auch Grants/Response-Types, die Chepri per Policy **ablehnt** (implicit, hybrid, `client_credentials`, Device-Flow, PKCE `plain`). Maßgeblich: nur `response_type=code`, PKCE S256, Token-Endpoint nur `authorization_code` und `refresh_token`.

**Signatur:** ausschließlich `RS256`; öffentliche Schlüssel unter `jwks_uri`. Schlüssel werden rotiert, die `kid` im JWT-Header wählt den Schlüssel. JWKS cachen (max. 1 h), bei unbekannter `kid` **einmal** neu laden.

**Lebensdauern:** Access-Token 900 s (JWT), ID-Token 300 s, Auth-Code 60 s, Refresh-Token 30 Tage (rotierend).

**Claims**

| Scope | Claims |
|---|---|
| `openid` | `sub` (stabile UUID des Nutzers – **einziger** Schlüssel zur Nutzerzuordnung), `sid` (Chepri-Session-ID, im ID-Token), `iss`, `aud`, `exp`, `iat`, `nonce` |
| `profile` | `name` (Anzeigename), `given_name`, `family_name`, `preferred_username` (E-Mail), `picture` (absolute Avatar-URL), `locale` (`de`/`en`) |
| `email` | `email`, `email_verified` |
| `groups` | `groups`: Liste der Gruppennamen |
| `roles` | `roles`: App-Rollen **nur für diese App** (direkt zugewiesen + über Gruppen) |
| `offline_access` | liefert das Refresh-Token |

Nutzer **nur über `sub`** zuordnen (die E-Mail kann sich ändern). Autorisierung aus `roles` ableiten und bei jedem Refresh aus dem neuen ID-Token übernehmen.

## 4. Login mit Authlib (Django)

Empfohlene Bibliothek: **Authlib** (`authlib.integrations.django_client`). Sie setzt PKCE, `state` und `nonce` (in der Django-Session gehalten) und validiert das ID-Token (Signatur per JWKS mit Cache, `iss`, `aud`, `exp`, `nonce`).

```bash
pip install authlib requests cryptography pyjwt
```

`settings.py`:

```python
CHEPRI_ISSUER = os.environ['CHEPRI_ISSUER']              # https://chepri.example.com (ohne Slash am Ende)
CHEPRI_CLIENT_ID = os.environ['CHEPRI_CLIENT_ID']
CHEPRI_CLIENT_SECRET = os.environ['CHEPRI_CLIENT_SECRET']
CHEPRI_TOKEN_ENC_KEY = os.environ['CHEPRI_TOKEN_ENC_KEY']  # Fernet-Key, getrennt von SECRET_KEY
CHEPRI_OFFLINE_GRACE_HOURS = int(os.environ.get('CHEPRI_OFFLINE_GRACE_HOURS', '12'))  # = Wert in Chepri

SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'   # Lax nötig: das Cookie muss beim Redirect von Chepri zurück mitgehen
SESSION_COOKIE_AGE = 12 * 3600
```

`auth/oidc.py`:

```python
from authlib.integrations.django_client import OAuth
from django.conf import settings

oauth = OAuth()
oauth.register(
    name='chepri',
    server_metadata_url=f'{settings.CHEPRI_ISSUER}/.well-known/openid-configuration',
    client_id=settings.CHEPRI_CLIENT_ID,
    client_secret=settings.CHEPRI_CLIENT_SECRET,
    client_kwargs={
        'scope': 'openid profile email groups roles offline_access',
        'code_challenge_method': 'S256',          # PKCE ist bei Chepri Pflicht
        'token_endpoint_auth_method': 'client_secret_basic',
    },
)
```

`auth/views.py`:

```python
from django.contrib.auth import get_user_model, login
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse

from .models import ChepriLink          # siehe Abschnitt 5
from .oidc import oauth


def oidc_login(request):
    request.session['post_login'] = '/'      # nur eigene, relative Ziele zulassen (Open-Redirect-Schutz)
    redirect_uri = request.build_absolute_uri(reverse('oidc_callback'))
    # state, nonce und PKCE-Verifier legt Authlib in der Session ab.
    return oauth.chepri.authorize_redirect(request, redirect_uri)


def oidc_callback(request):
    if 'error' in request.GET:          # z. B. access_denied bei Gruppenbeschränkung
        return HttpResponseForbidden('Anmeldung nicht möglich.')
    try:
        # Tauscht den Code (mit code_verifier) und validiert state, nonce und ID-Token.
        token = oauth.chepri.authorize_access_token(request)
    except Exception:
        return HttpResponseBadRequest('Anmeldung fehlgeschlagen.')

    claims = token['userinfo']          # validierte ID-Token-Claims
    if claims.get('email_verified') is False:
        return HttpResponseForbidden('E-Mail nicht verifiziert.')

    User = get_user_model()
    user, _ = User.objects.get_or_create(chepri_sub=claims['sub'])   # Zuordnung NUR über sub
    user.email = claims.get('email', '')
    user.save()

    request.session.cycle_key()          # neue Session-ID nach Login (Session Fixation)
    login(request, user)
    request.session['chepri_id_token'] = token['id_token']   # nur serverseitig (Session-Store), für Logout
    ChepriLink.store(
        user=user,
        session_key=request.session.session_key,
        sid=claims.get('sid', ''),
        refresh_token=token.get('refresh_token'),
    )
    return redirect(request.session.pop('post_login', '/'))
```

Hinweise:

- Der Callback muss **exakt** die registrierte Redirect-URI sein.
- Authlib prüft `state`; ein Callback ohne passende Session schlägt fehl (kein Login-CSRF).
- Den Access-Token nicht an den Browser geben und nicht loggen.
- Die Django-Session muss **serverseitig** gespeichert sein (DB/Cache, **nicht** `signed_cookies`), sonst läge das ID-Token im Browser.

### 4.1 Registrierung aus der App und `login_hint`

Nutzer ohne Chepri-Konto können sich **direkt aus dem Login-Flow der App** registrieren; danach geht es automatisch zurück zum Authorize-Request und die App bekommt wie gewohnt einen Code. Die App braucht dafür nichts Besonderes:

1. Die App leitet wie oben zu `/identity/o/authorize` (Code + PKCE).
2. Chepri zeigt die Login-Seite (mit App-Logo/-Name). Der Link **„Konto erstellen“** führt in den Registrierungs-Assistenten und trägt den Authorize-Request mit.
3. Nach E-Mail-Bestätigung (Code) und Einrichtung des zweiten Faktors (Passkey bzw. TOTP; ohne TOTP ein erneuter Login mit E-Mail-Code) landet der Nutzer wieder beim Authorize-Request → Consent (falls nötig) → Redirect mit `code` an die App.

Die Registrierung ist in Chepri standardmäßig offen (`ALLOW_REGISTRATION=True`) und durch Proof-of-Work, Honeypot und Limits gegen Bots geschützt; `ALLOW_REGISTRATION=False` ist der Notaus des Betreibers – dann fehlt der Link, und nur bestehende Konten können sich anmelden.

**`login_hint`** (OIDC Core 3.1.2.1): Kennt die App die E-Mail-Adresse schon (z. B. Migrations-Wizard nach einem Alt-Login), kann sie sie mitgeben – Chepri **füllt** damit das E-Mail-Feld auf Login- und Registrierungsseite **vor** (änderbar, nie automatisch abgesendet, kein Server-Lookup):

```python
return oauth.chepri.authorize_redirect(request, redirect_uri, login_hint=alter_nutzer.email)
```

- Nur eine E-Mail-Adresse ist sinnvoll (sonst wird der Hinweis ignoriert).
- Der Hinweis ist **kein** Identitätsnachweis: Die App ordnet Konten **immer** über das `sub` aus dem ID-Token zu, nie über die vorgeschlagene E-Mail (der Nutzer kann eine andere Adresse eingeben).
- Bei `prompt=login` bleibt `login_hint` erhalten.

## 5. BFF-Muster: Session und Refresh-Token

Die BSApp stellt **ihre eigene** Session aus (Django-Session-Cookie, `HttpOnly`, `Secure`, `Lax`). Das Chepri-Refresh-Token bleibt serverseitig, **verschlüsselt at rest**, und ist je Session/Chepri-`sid` verknüpft.

```python
# auth/models.py
from datetime import timedelta

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import models
from django.utils import timezone

_fernet = Fernet(settings.CHEPRI_TOKEN_ENC_KEY)   # eigener Key (Fernet.generate_key()), nicht SECRET_KEY


class ChepriLink(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    session_key = models.CharField(max_length=64, unique=True)          # Django-Session
    sid = models.CharField(max_length=128, db_index=True, blank=True)   # Chepri-Session (Back-Channel-Logout)
    refresh_token_enc = models.BinaryField(null=True)
    last_ok = models.DateTimeField(default=timezone.now)                # letzter erfolgreicher Chepri-Kontakt
    next_refresh = models.DateTimeField(default=timezone.now)

    @classmethod
    def store(cls, *, user, session_key, sid, refresh_token):
        enc = _fernet.encrypt(refresh_token.encode()) if refresh_token else None
        now = timezone.now()
        cls.objects.update_or_create(
            session_key=session_key,
            defaults={'user': user, 'sid': sid, 'refresh_token_enc': enc,
                      'last_ok': now, 'next_refresh': now + timedelta(minutes=15)},
        )

    def refresh_token(self) -> str:
        return _fernet.decrypt(bytes(self.refresh_token_enc)).decode()
```

Regeln:

- Verschlüsselungs-Key **getrennt** von `SECRET_KEY` und von der Datenbank halten (Env/Secret-Store); Rotation per `MultiFernet`.
- **Nie** Tokens in Logs, Fehlerseiten, Sentry-Payloads oder Responses an den Browser.
- Beim Beenden einer Session (Logout, Back-Channel, `invalid_grant`, Ablauf) die `ChepriLink`-Zeile **löschen** und, wenn möglich, das Refresh-Token bei Chepri widerrufen (`revocation_endpoint`, RFC 7009).
- Chepri-Refresh-Tokens **rotieren**: Nach jedem Refresh ist das neue Token **sofort** zu speichern ([Abschnitt 6](#6-background-refresh-und-ausfallsicherheit)).

## 6. Background-Refresh und Ausfallsicherheit

Alle **15 Minuten** (= Access-Token-Lebensdauer) je aktiver Session das Refresh-Token einlösen. Das prüft bei Chepri, ob Nutzer, Gruppenzugriff und Grant noch gültig sind. Entscheidungsregel:

| Ergebnis des Refresh | Aktion |
|---|---|
| **200** mit neuen Tokens | Neues Refresh-Token **sofort** speichern, `last_ok = jetzt`, Rollen/Gruppen aus dem neuen ID-Token übernehmen, weiterlaufen. |
| **400 `invalid_grant`** | **Session sofort beenden.** Nutzer deaktiviert, Grant widerrufen, Zugriff entzogen, MFA zurückgesetzt oder Token-Reuse erkannt. Kein Retry. |
| **401 `invalid_client`** | Konfigurationsfehler (Secret rotiert?) – Alarm; Session **nicht** pauschal beenden, aber Ursache beheben. |
| **Netzwerkfehler, Timeout, 5xx, 429** | **Weiterlaufen**, solange `jetzt − last_ok ≤ offline_grace_hours`; danach Session beenden. Nächster Versuch mit Backoff. |

Wichtig:

- **Rotation und Grace:** Chepri rotiert bei jedem Refresh. Wird dasselbe (alte) Token innerhalb von **30 s** erneut eingelöst, liefert Chepri die **identische** Antwort – ein Netzwerk-Retry ist damit sicher. Danach gilt ein erneutes Einlösen des alten Tokens als **Reuse**: Chepri widerruft die gesamte Token-Familie, sendet Back-Channel-Logout und antwortet `invalid_grant`.
- **Nie parallel refreshen.** Pro Session mit einer Datenbanksperre (`select_for_update`) arbeiten, sonst löst die BSApp selbst die Reuse-Erkennung aus. Zwei exakt gleichzeitige Refreshes mit demselben Token können `invalid_grant` sehen.
- Neues Token **erst speichern, dann** weiterverarbeiten (eine Transaktion). Geht die Antwort verloren, ist der alte Token nur noch ≤ 30 s nutzbar.
- Die Karenz gilt nur für **laufende** Sessions. **Neue Logins** brauchen Chepri und scheitern im Ausfall – gewollt (die MFA-Pflicht liegt bei Chepri).
- Entzieht Chepri während eines Ausfalls Rechte, endet die BSApp-Session erst, wenn der Back-Channel-Logout ankommt (Chepri wiederholt mit Backoff: 1 min, 5 min, 30 min, 2 h, 6 h) oder der Refresh wieder `invalid_grant` liefert, spätestens nach der Karenz. Die Karenz ist daher eine **Risiko-Abwägung** je App: kurz bei sensiblen, länger bei betriebskritischen Apps.

```python
# auth/refresh.py – regelmäßig aufrufen, z. B. per Management-Command im Minutentakt (Cron/systemd)
from datetime import timedelta

import requests
from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone

from .models import ChepriLink, _fernet

_metadata = None


def token_endpoint() -> str:
    global _metadata
    if _metadata is None:
        _metadata = requests.get(
            f'{settings.CHEPRI_ISSUER}/.well-known/openid-configuration', timeout=5
        ).json()
    return _metadata['token_endpoint']


def end_session(link: ChepriLink) -> None:
    Session.objects.filter(session_key=link.session_key).delete()
    link.delete()


def refresh_due() -> None:
    now = timezone.now()
    due = list(ChepriLink.objects.filter(next_refresh__lte=now).values_list('pk', flat=True))
    for pk in due:
        with transaction.atomic():
            link = ChepriLink.objects.select_for_update(skip_locked=True).filter(pk=pk).first()
            if link is None or link.refresh_token_enc is None:
                continue
            try:
                r = requests.post(
                    token_endpoint(),
                    data={'grant_type': 'refresh_token', 'refresh_token': link.refresh_token()},
                    auth=(settings.CHEPRI_CLIENT_ID, settings.CHEPRI_CLIENT_SECRET),
                    timeout=(3, 5),
                    allow_redirects=False,
                )
            except requests.RequestException:
                r = None

            if r is not None and r.status_code == 200:
                data = r.json()
                link.refresh_token_enc = _fernet.encrypt(data['refresh_token'].encode())
                link.last_ok = now
                link.next_refresh = now + timedelta(minutes=15)
                link.save()
                # data['id_token'] wie im Callback validieren und roles/groups aktualisieren
            elif r is not None and r.status_code == 400 and r.json().get('error') == 'invalid_grant':
                end_session(link)                                   # Chepri sagt: Zugriff weg
            elif r is not None and r.status_code == 401:
                link.next_refresh = now + timedelta(minutes=5)      # Konfigurationsfehler → Alarm
                link.save()
            else:                                                   # Netzwerk, 5xx, 429
                if now - link.last_ok > timedelta(hours=settings.CHEPRI_OFFLINE_GRACE_HOURS):
                    end_session(link)
                else:
                    link.next_refresh = now + timedelta(minutes=2)  # Backoff
                    link.save()
```

Zusätzlich sollte eine Middleware prüfen, dass zur Session eine `ChepriLink`-Zeile existiert (sonst 401).

## 7. Back-Channel-Logout-Receiver

Chepri ruft die registrierte URI per **POST** (`application/x-www-form-urlencoded`, Feld `logout_token`) auf, wenn eine Chepri-Session endet (Logout, Ablauf, Session-Widerruf), ein Grant widerrufen wird oder ein Nutzer deaktiviert bzw. sein MFA zurückgesetzt wird. Antwort: **200/204** = erledigt; **4xx** = Token abgelehnt (kein Retry); 5xx/408/429/Timeout → Chepri wiederholt mit Backoff. Chepri folgt **keinen Redirects**, nutzt nur `https` (außer `http://localhost` im DEV) und blockiert private/Loopback-Zieladressen – der Receiver muss **öffentlich** erreichbar sein.

**Logout-Token** (JWT, RS256, Header `typ: logout+jwt`): `iss`, `aud` = client_id, `iat`, `exp` (+120 s), `jti`, `sub`, `sid` (wenn bekannt), `events` = `{"http://schemas.openid.net/event/backchannel-logout": {}}`. **Kein `nonce`.** Bei Deaktivierung/MFA-Reset kommt das Token **ohne `sid`** → alle Sessions dieses `sub` beenden.

Prüfungen (alle Pflicht):

1. Signatur per JWKS (RS256, `kid`), Algorithmus **fest** vorgeben,
2. `iss` = Chepri-Issuer, `aud` = eigene `client_id`,
3. `iat`/`exp` plausibel (kleine Toleranz),
4. `events` enthält den Back-Channel-Event,
5. **kein** `nonce`,
6. `sub` oder `sid` vorhanden,
7. `jti` noch nie gesehen (**Replay-Cache** bis `exp` + Toleranz).

```python
# auth/backchannel.py
import jwt                                      # PyJWT
from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import ChepriLink

EVENT = 'http://schemas.openid.net/event/backchannel-logout'
_jwks = jwt.PyJWKClient(
    f'{settings.CHEPRI_ISSUER}/.well-known/jwks.json',
    cache_keys=True, lifespan=3600,              # JWKS-Cache 1 h
)


def _bad(msg):
    return JsonResponse({'error': 'invalid_request', 'error_description': msg}, status=400,
                        headers={'Cache-Control': 'no-store'})


@csrf_exempt                      # Server-zu-Server; die Authentizität kommt aus der JWT-Signatur
@require_POST
def backchannel_logout(request):
    token = request.POST.get('logout_token')
    if not token:
        return _bad('logout_token fehlt')
    try:
        if str(jwt.get_unverified_header(token).get('typ', '')).lower() != 'logout+jwt':
            return _bad('typ')
        key = _jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token, key, algorithms=['RS256'],
            audience=settings.CHEPRI_CLIENT_ID, issuer=settings.CHEPRI_ISSUER,
            options={'require': ['iss', 'aud', 'iat', 'exp', 'jti']},
            leeway=30,
        )
    except jwt.PyJWTError:
        return _bad('Token ungültig')

    if EVENT not in (claims.get('events') or {}):
        return _bad('events')
    if 'nonce' in claims:
        return _bad('nonce')
    sub, sid = claims.get('sub'), claims.get('sid')
    if not sub and not sid:
        return _bad('sub/sid')
    # Replay-Schutz: add() ist atomar und schlägt fehl, wenn die jti schon bekannt ist.
    if not cache.add(f'chepri-bcl:{claims["jti"]}', 1, timeout=600):
        return _bad('jti bereits verwendet')

    links = ChepriLink.objects.filter(sid=sid) if sid else ChepriLink.objects.filter(user__chepri_sub=sub)
    for link in links:
        Session.objects.filter(session_key=link.session_key).delete()
    links.delete()
    return HttpResponse(status=204, headers={'Cache-Control': 'no-store'})
```

Hinweise: Der Replay-Cache muss von **allen Workern geteilt** werden (Redis/DB-Cache, nicht `LocMemCache`). Die Route darf nicht hinter Login oder Redirects liegen. Im Audit-Log `sub`, `sid` und die Anzahl beendeter Sessions festhalten (keine Tokens).

## 8. Access Tokens validieren (API-zu-API)

Chepri-Access-Tokens sind **JWTs nach RFC 9068** (Header `typ: at+jwt`, RS256, Laufzeit 900 s). Eine BSApp-API, die ein Chepri-Access-Token akzeptiert, prüft:

1. `typ` im Header ist `at+jwt` (verhindert, dass ein ID-Token als Access-Token durchgeht),
2. Signatur per JWKS, `alg` fest `RS256`,
3. `iss` = Chepri-Issuer,
4. `aud` = **eigene** client_id (Token für eine andere App → ablehnen),
5. `exp`/`iat`,
6. Scope bzw. `roles` für die jeweilige Operation.

```python
import jwt
from django.conf import settings

_jwks = jwt.PyJWKClient(f'{settings.CHEPRI_ISSUER}/.well-known/jwks.json', cache_keys=True, lifespan=3600)


def validate_access_token(raw: str) -> dict:
    if str(jwt.get_unverified_header(raw).get('typ', '')).lower() != 'at+jwt':
        raise PermissionError('kein at+jwt')
    key = _jwks.get_signing_key_from_jwt(raw).key
    return jwt.decode(
        raw, key, algorithms=['RS256'],
        audience=settings.CHEPRI_CLIENT_ID, issuer=settings.CHEPRI_ISSUER,
        options={'require': ['iss', 'aud', 'exp', 'iat', 'sub']}, leeway=30,
    )
```

Hinweise:

- Die lokale JWT-Prüfung erkennt einen **Widerruf nicht** (das Token lebt bis zu 900 s weiter, auch nach Deaktivierung). Für sensible Operationen zusätzlich **Introspection** nutzen (`introspection_endpoint`, nur confidential Clients, nur eigene Tokens – kein Cross-Client).
- Browser-Requests laufen über das Session-Cookie, nicht über Chepri-Tokens.
- Nie `alg` aus dem Token übernehmen, nie `none` akzeptieren.

## 9. Logout (RP-initiated)

Ein Logout in der BSApp soll auch die Chepri-Session beenden:

1. BSApp-Session und `ChepriLink` serverseitig löschen, Refresh-Token bei Chepri **widerrufen** (`POST revocation_endpoint`, `token=…`, `token_type_hint=refresh_token`, Client-Authentifizierung).
2. Browser zum `end_session_endpoint` weiterleiten mit `id_token_hint` (das serverseitig gehaltene ID-Token), `post_logout_redirect_uri` (in Chepri **exakt** registriert) und optional `state`.
3. Chepri zeigt eine Bestätigungsseite, beendet die Chepri-Session und sendet **Back-Channel-Logouts an alle anderen Apps** dieser Browser-Sitzung.

```python
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.views.decorators.http import require_POST


@require_POST                      # CSRF-geschützt; kein Logout per GET
def oidc_logout(request):
    meta = requests.get(f'{settings.CHEPRI_ISSUER}/.well-known/openid-configuration', timeout=5).json()
    id_token = request.session.get('chepri_id_token', '')
    link = ChepriLink.objects.filter(session_key=request.session.session_key).first()
    if link and link.refresh_token_enc:
        try:
            requests.post(
                meta['revocation_endpoint'],
                data={'token': link.refresh_token(), 'token_type_hint': 'refresh_token'},
                auth=(settings.CHEPRI_CLIENT_ID, settings.CHEPRI_CLIENT_SECRET), timeout=(3, 5),
            )
        except requests.RequestException:
            pass                   # Chepri nicht erreichbar: trotzdem lokal ausloggen
    ChepriLink.objects.filter(session_key=request.session.session_key).delete()
    logout(request)
    q = urlencode({'id_token_hint': id_token, 'post_logout_redirect_uri': 'https://liga.example.com/'})
    return redirect(f"{meta['end_session_endpoint']}?{q}")
```

Ist Chepri nicht erreichbar, wird **zuerst lokal** ausgeloggt; das Refresh-Token läuft über Rotation/Ablauf aus. (`meta` ggf. cachen, damit der Logout nicht an der Discovery scheitert.)

## 10. SvelteKit-Frontend

Das Frontend kennt **keine Tokens und keinen OIDC-Code**. Es spricht nur mit dem eigenen Backend (gleiche Origin oder Proxy) per Session-Cookie.

- **Login-Button:** reine Navigation (kein `fetch`) auf `/auth/oidc/login` des BSApp-Backends. Der Rücksprung nach dem Login landet über das Backend wieder im SPA.
- **Session-Status:** `GET /api/me` (200 mit Nutzer/Rollen oder 401).
- **Erzwungener Logout:** Beendet Chepri die Session (Back-Channel, `invalid_grant`, Ablauf der Karenz), antwortet das Backend beim nächsten Request mit **401**. Ein zentraler API-Wrapper leitet dann auf die Login-Seite um.
- **CSRF:** unsichere Methoden mit Header `X-CSRFToken` (aus dem Django-CSRF-Cookie).
- **Logout:** `POST /auth/oidc/logout` (Formular), das Backend leitet zu Chepri weiter.

```ts
// src/lib/api.ts
import { goto } from '$app/navigation';

function csrf(): string {
	return document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] ?? '';
}

export async function api(path: string, init: RequestInit = {}): Promise<Response> {
	const method = (init.method ?? 'GET').toUpperCase();
	const headers = new Headers(init.headers);
	if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) headers.set('X-CSRFToken', csrf());
	const res = await fetch(path, { ...init, headers, credentials: 'same-origin' });
	if (res.status === 401) {
		// Session beendet (z. B. durch Chepri): zum Login, aktuellen Pfad nur relativ übergeben
		const next = encodeURIComponent(location.pathname + location.search);
		await goto(`/login?next=${next}`);
		throw new Error('unauthenticated');
	}
	return res;
}
```

```svelte
<!-- src/routes/login/+page.svelte – Navigation, kein fetch -->
<a class="btn btn-primary" href="/auth/oidc/login">Mit Chepri anmelden</a>
```

`?next=` darf nur **relative Pfade** akzeptieren (ein führendes `/`, kein `//`, kein Schema), vor der Prüfung mehrfach dekodiert – analog zu `safeNext()` in Chepri (`frontend/src/lib/utils/redirect.ts`). Die Texte gehören in die i18n-Dateien der BSApp.

## 11. Security-Checkliste

**Login**
- [ ] Authorization Code **mit PKCE S256**, `state` und `nonce` gesetzt und geprüft
- [ ] Redirect-URI exakt und `https`
- [ ] ID-Token: Signatur (JWKS, `RS256`), `iss`, `aud`, `exp`, `nonce` geprüft (Authlib tut das)
- [ ] Nutzerzuordnung **nur über `sub`**, nicht über E-Mail
- [ ] Session-ID nach Login rotiert (`cycle_key()`); Cookie `HttpOnly`, `Secure`, `SameSite=Lax`; Session serverseitig gespeichert
- [ ] `?next=` nur relative Pfade

**Tokens**
- [ ] Der Browser bekommt **keine** Chepri-Tokens (BFF)
- [ ] Refresh-Token verschlüsselt at rest, Key getrennt von Code, DB und `SECRET_KEY`
- [ ] Tokens, `client_secret`, Codes **nie** in Logs, Fehlerseiten oder Monitoring
- [ ] `client_secret` im Secret-Store; Rotation geübt (`rotate-secret`)
- [ ] Refresh **serialisiert** je Session; neues Refresh-Token sofort gespeichert

**Ausfallsicherheit**
- [ ] Refresh alle 15 min; `invalid_grant` → Session sofort beenden
- [ ] Netzwerkfehler/5xx → weiterlaufen bis `offline_grace_hours`, danach beenden
- [ ] Karenz bewusst gewählt und dokumentiert
- [ ] Alarm bei `invalid_client` und bei dauerhaft fehlschlagendem Refresh

**Logout**
- [ ] Back-Channel-Receiver prüft Signatur, `typ`, `iss`, `aud`, `iat`/`exp`, `events`, kein `nonce`, `jti`-Replay-Cache (geteilter Cache)
- [ ] Receiver öffentlich erreichbar (https, ohne Login/Redirect) und beendet Sessions per `sid` bzw. `sub`
- [ ] RP-initiated Logout per POST + CSRF; `post_logout_redirect_uri` registriert
- [ ] 401 im Frontend → zentrale Weiterleitung zum Login

**API-zu-API**
- [ ] `typ: at+jwt`, `alg` fest RS256, `aud` = eigene App, `iss`, `exp` geprüft
- [ ] Für sensible Aktionen Introspection (Widerruf sonst bis zu 900 s unbemerkt)

**Betrieb**
- [ ] JWKS gecacht (≤ 1 h), Neuladen bei unbekannter `kid` (Key-Rotation in Chepri)
- [ ] Uhr per NTP synchron (Toleranz ≤ 30 s)
- [ ] Geteilter Cache/DB bei mehreren Workern (Replay-Cache, Refresh-Locks)

## 12. Referenzen

- OpenID Connect Core 1.0 – <https://openid.net/specs/openid-connect-core-1_0.html>
- OpenID Connect Discovery 1.0 – <https://openid.net/specs/openid-connect-discovery-1_0.html>
- OpenID Connect RP-Initiated Logout 1.0 – <https://openid.net/specs/openid-connect-rpinitiated-1_0.html>
- OpenID Connect Back-Channel Logout 1.0 – <https://openid.net/specs/openid-connect-backchannel-1_0.html>
- RFC 6749 (OAuth 2.0) – <https://www.rfc-editor.org/rfc/rfc6749>
- RFC 7636 (PKCE) – <https://www.rfc-editor.org/rfc/rfc7636>
- RFC 7009 (Token Revocation) – <https://www.rfc-editor.org/rfc/rfc7009>
- RFC 7662 (Token Introspection) – <https://www.rfc-editor.org/rfc/rfc7662>
- RFC 9068 (JWT Profile for OAuth 2.0 Access Tokens) – <https://www.rfc-editor.org/rfc/rfc9068>
- RFC 9700 (OAuth 2.0 Security BCP) – <https://www.rfc-editor.org/rfc/rfc9700>
- IETF Draft *OAuth 2.0 for Browser-Based Applications* (BFF) – <https://datatracker.ietf.org/doc/draft-ietf-oauth-browser-based-apps/>
- Authlib Django OAuth Client – <https://docs.authlib.org/en/latest/client/django.html>
- PyJWT – <https://pyjwt.readthedocs.io/>
- Chepri-intern: Abschnitte „OpenID Connect Provider“ und „Back-Channel Logout“ in [`CLAUDE.md`](../CLAUDE.md); Test-RP in [`demo/oidc-node/`](../demo/oidc-node/README.md)
