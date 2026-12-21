from pathlib import Path
import os
import sys

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

from django.core.exceptions import ImproperlyConfigured
import warnings

DEBUG = os.getenv('DEBUG', 'False') == 'True'

_INSECURE_SECRET_PLACEHOLDERS = {
    'change-me-in-production',
    'changeme',
    'change-me',
    'your-secret-key-here',
    'django-insecure-dev-only-never-use-in-production',
}

_secret_key = os.getenv('SECRET_KEY')
if not DEBUG and _secret_key in _INSECURE_SECRET_PLACEHOLDERS:
    raise ImproperlyConfigured('SECRET_KEY is a known placeholder — set a unique random value')
if not _secret_key:
    if DEBUG:
        warnings.warn(
            'SECRET_KEY is not set — using an insecure development key. Never run with DEBUG=True in production.',
            stacklevel=2,
        )
        _secret_key = 'django-insecure-dev-only-never-use-in-production'
    else:
        raise ImproperlyConfigured('SECRET_KEY environment variable is required')
SECRET_KEY = _secret_key
# Registration is open by default (Chepri is the IdP for all apps, Issue #40); 'False' = kill switch.
ALLOW_REGISTRATION = os.getenv('ALLOW_REGISTRATION', 'True').lower() == 'true'

# Django-Admin ist standardmäßig deaktiviert (urls.py mountet /django-admin/ nur bei True)
ENABLE_DJANGO_ADMIN = os.getenv('ENABLE_DJANGO_ADMIN', 'False') == 'True'

# Strikt aus der Env, keine Wildcard-Defaults
ALLOWED_HOSTS = [h.strip() for h in os.getenv('ALLOWED_HOSTS', '').split(',') if h.strip()]
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()
]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'corsheaders',
    'ninja_extra',
    'allauth',
    'allauth.account',
    'allauth.mfa',
    'allauth.usersessions',
    'allauth.headless',
    'allauth.idp.oidc',
    'users',
    'apps_registry',
    'oidc',
    'accounts',
    'audit',
    'mailing',
    'backchannel',
    'signup_protection',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.csp.ContentSecurityPolicyMiddleware',
    'backend.middleware.PermissionsPolicyMiddleware',
    'backend.middleware.AvatarUploadLimitMiddleware',
    'backend.middleware.BlockStandaloneCodeLoginMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',  # DE/EN for server-rendered OIDC pages (Issue #12)
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'allauth.account.middleware.AccountMiddleware',
    'allauth.usersessions.middleware.UserSessionsMiddleware',
    'backend.middleware.SecondFactorProofMiddleware',  # sessions without 2FA proof (Issue #29)
    'backend.middleware.LastLoginMethodMiddleware',
    'backend.middleware.OIDCAuthorizeHardeningMiddleware',
    'oidc.token_hardening.OIDCTokenEndpointMiddleware',  # refresh grace/reuse + at+jwt (Issue #24)
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'backend.wsgi.application'

# PostgreSQL when POSTGRES_HOST is set (production), otherwise SQLite (development, tests)
if os.getenv('POSTGRES_HOST'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'HOST': os.getenv('POSTGRES_HOST'),
            'PORT': os.getenv('POSTGRES_PORT', '5432'),
            'NAME': os.getenv('POSTGRES_DB', 'chepri'),
            'USER': os.getenv('POSTGRES_USER', 'chepri'),
            'PASSWORD': os.getenv('POSTGRES_PASSWORD', ''),
            'CONN_MAX_AGE': 60,
            'CONN_HEALTH_CHECKS': True,
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            # Containers point this into a mounted directory (the journal lives next to the DB)
            'NAME': os.getenv('SQLITE_PATH') or BASE_DIR / 'db.sqlite3',
        }
    }

# Argon2 first; PBKDF2 stays only so existing hashes verify and are upgraded on login
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.Argon2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2PasswordHasher',
]

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 12},
    },
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Email — console backend in dev, SMTP in prod
if DEBUG:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_HOST = os.getenv('EMAIL_HOST', 'localhost')
    EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
    EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True') == 'True'
    EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
    EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')

DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'noreply@chepri.local')

LANGUAGE_CODE = 'de-de'
TIME_ZONE = 'Europe/Berlin'
USE_I18N = True
LANGUAGES = [('de', 'Deutsch'), ('en', 'English')]
LOCALE_PATHS = [BASE_DIR / 'locale']
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

FRONTEND_BUILD_DIR = Path(os.getenv('FRONTEND_BUILD_DIR', str(BASE_DIR.parent / 'frontend' / 'build')))
WHITENOISE_ROOT = str(FRONTEND_BUILD_DIR)
# No index file: “/” has to reach spa_index, which adds the CSP hashes of the inline scripts
WHITENOISE_INDEX_FILE = False

AUTH_USER_MODEL = 'users.User'

# User uploads (avatars): outside STATIC_ROOT and the whitenoise root, served only via the API view
MEDIA_ROOT = Path(os.getenv('MEDIA_ROOT', str(BASE_DIR / 'media')))
MEDIA_URL = None
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# CORS
CORS_ALLOWED_ORIGINS = [
    o for o in os.getenv('CORS_ALLOWED_ORIGINS', 'http://localhost:5173').split(',') if o
]

# ── Authentication (django-allauth, headless browser client, session cookie + CSRF) ──
AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'allauth.account.auth_backends.AuthenticationBackend',
]
ACCOUNT_ADAPTER = 'accounts.adapters.AccountAdapter'
MFA_ADAPTER = 'accounts.adapters.MFAAdapter'
ACCOUNT_LOGIN_METHODS = {'email'}
ACCOUNT_SIGNUP_FIELDS = ['email*', 'password1*']
# Bot check (proof of work) + honeypot + anti-mail-bombing limits for password and passkey
# signup (both headless inputs inherit from this form) – Issue #42.
ACCOUNT_SIGNUP_FORM_CLASS = 'signup_protection.forms.ChepriSignupForm'
ACCOUNT_EMAIL_VERIFICATION = 'mandatory'
ACCOUNT_EMAIL_SUBJECT_PREFIX = ''  # no "[domain] " prefix (Issue #34)
ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED = True
ACCOUNT_PREVENT_ENUMERATION = True
ACCOUNT_REAUTHENTICATION_REQUIRED = True
ACCOUNT_USER_MODEL_USERNAME_FIELD = 'username'
# E-mail code = mandatory 2nd factor for users without TOTP/WebAuthn (AccountAdapter decides per
# user). Standalone/passwordless code login and code reauth are blocked in middleware.
ACCOUNT_LOGIN_BY_CODE_ENABLED = True
ACCOUNT_LOGIN_BY_CODE_REQUIRED = True
ACCOUNT_LOGIN_BY_CODE_TIMEOUT = 180  # seconds (max 300)
ACCOUNT_LOGIN_BY_CODE_MAX_ATTEMPTS = 3
ACCOUNT_LOGIN_BY_CODE_TRUST_ENABLED = False
# Rate limits (allauth defaults, documented in README; stricter than default for login/signup)
# Client IP (rate limits, audit log): X-Forwarded-For is NEVER trusted unless the number of
# trusted reverse proxies in front of Django is configured (0 = use REMOTE_ADDR only).
ALLAUTH_TRUSTED_PROXY_COUNT = int(os.getenv('TRUSTED_PROXY_COUNT', '0'))

ACCOUNT_RATE_LIMITS = {
    'login': '10/m/ip',
    'login_failed': '5/5m/ip,5/5m/key',
    'signup': '20/m/ip',
    'reset_password': '20/m/ip,5/m/key',
    'reset_password_from_key': '20/m/ip',
    'confirm_email': '1/3m/key',
    'change_password': '5/m/user',
    'manage_email': '10/m/user',
    'reauthenticate': '10/5m/user',
}
HEADLESS_ONLY = True
HEADLESS_CLIENTS = ('browser',)  # no 'app' client -> no session/auth tokens ever reach JS
HEADLESS_FRONTEND_URLS = {
    'account_confirm_email': '/verify-email/{key}',
    'account_reset_password': '/reset-password',
    'account_reset_password_from_key': '/reset-password/{key}',
    'account_signup': '/signup',
    'socialaccount_login_error': '/login',
}
MFA_SUPPORTED_TYPES = ['totp', 'webauthn', 'recovery_codes']
MFA_PASSKEY_LOGIN_ENABLED = True
MFA_PASSKEY_SIGNUP_ENABLED = True
MFA_TOTP_ISSUER = 'Chepri'
MFA_RECOVERY_CODES_SHOW_ONCE = True
MFA_TRUST_ENABLED = False
MFA_WEBAUTHN_USER_VERIFICATION = 'required'
MFA_WEBAUTHN_ALLOW_INSECURE_ORIGIN = DEBUG
USERSESSIONS_TRACK_ACTIVITY = True
SESSION_COOKIE_AGE = 12 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
WEBAUTHN_RP_ID = os.getenv('WEBAUTHN_RP_ID', 'localhost')

# ── OpenID Connect Provider (allauth.idp.oidc, Issue #10) ─────────────────────
# Issuer: https URL without trailing slash (env CHEPRI_ISSUER). Empty in DEV -> derived from request.
CHEPRI_ISSUER = os.getenv('CHEPRI_ISSUER', '').strip().rstrip('/')
if not DEBUG and not CHEPRI_ISSUER.startswith('https://'):
    raise ImproperlyConfigured('CHEPRI_ISSUER must be the public https URL when DEBUG=False')
LOGIN_URL = '/login'  # authorize endpoint sends anonymous users to the SPA: /login?next=<authorize-url>


def _load_oidc_private_keys():
    """Signing keys (RS256) from a secret file or env — never committed.

    OIDC_PRIVATE_KEYS_FILE: JSON list of {"pem", "issued_at", "not_before", "expires_at"}
    (rotation: add a newer key, keep the old one until its expires_at; see README).
    OIDC_PRIVATE_KEY: single PEM ("\\n" allowed as newline). DEV: auto-generated key file.
    """
    import json

    keys_file = os.getenv('OIDC_PRIVATE_KEYS_FILE')
    if keys_file:
        with open(keys_file, encoding='utf-8') as fh:
            keys = json.load(fh)
        if not isinstance(keys, list) or not keys:
            raise ImproperlyConfigured('OIDC_PRIVATE_KEYS_FILE must contain a non-empty JSON list')
        return keys
    pem = os.getenv('OIDC_PRIVATE_KEY', '').replace('\\n', '\n').strip()
    if pem:
        return [{'pem': pem}]
    if not DEBUG:
        raise ImproperlyConfigured(
            'OIDC_PRIVATE_KEYS_FILE or OIDC_PRIVATE_KEY is required when DEBUG=False'
        )
    dev_key = BASE_DIR / '.oidc-dev-key.pem'  # git-ignored, DEV only
    if not dev_key.exists():
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        dev_key.write_bytes(
            private.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        dev_key.chmod(0o600)
    return [{'pem': dev_key.read_text()}]


IDP_OIDC_ADAPTER = 'oidc.adapter.ChepriOIDCAdapter'
IDP_OIDC_PRIVATE_KEYS = _load_oidc_private_keys()
IDP_OIDC_ACCESS_TOKEN_FORMAT = 'jwt'
IDP_OIDC_ACCESS_TOKEN_EXPIRES_IN = 900
IDP_OIDC_ID_TOKEN_EXPIRES_IN = 300
IDP_OIDC_AUTHORIZATION_CODE_EXPIRES_IN = 60
IDP_OIDC_ROTATE_REFRESH_TOKEN = True
IDP_OIDC_REFRESH_TOKEN_EXPIRES_IN = 30 * 24 * 60 * 60
IDP_OIDC_REFRESH_GRACE_SECONDS = 30  # Chepri: previous refresh token stays usable (same response)
IDP_OIDC_SCOPE_CHOICES = [
    ('openid', 'OpenID'),
    ('profile', 'Profile'),
    ('email', 'E-mail'),
    ('groups', 'Groups'),
    ('roles', 'Roles'),
    ('offline_access', 'Offline access'),
]
IDP_OIDC_INTROSPECTION_ENABLED = True
# Confidential clients only: no 'none' auth method on introspection, no cross-client introspection
IDP_OIDC_INTROSPECTION_AUTH_METHODS = ['client_secret_basic', 'client_secret_post']
IDP_OIDC_INTROSPECTION_CROSS_CLIENT_ALLOWED = False

# ── OIDC Back-Channel Logout (Issue #18) ──────────────────────────────────────
# Hosts (comma separated) whose back-channel logout URI may resolve to private/loopback/link-local
# addresses (internal deployments only; default: none = SSRF protection blocks them).
BACKCHANNEL_ALLOW_PRIVATE_HOSTS = [
    h.strip().lower() for h in os.getenv('BACKCHANNEL_ALLOW_PRIVATE_HOSTS', '').split(',') if h.strip()
]
# First delivery attempt in a background thread right after the request; retries need the
# ``process_backchannel_logouts --loop`` worker (started by entrypoint.sh).
BACKCHANNEL_INLINE_WORKER = os.getenv('BACKCHANNEL_INLINE_WORKER', 'True').lower() == 'true'

# ── Shared cache (Issue #42) ─────────────────────────────────────────────────────
# Rate limits (allauth + signup protection) and the ALTCHA replay guard must be shared by all
# Gunicorn workers → database cache. The table is created by migration signup_protection.0001.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'chepri_cache',
        'TIMEOUT': 300,
        'OPTIONS': {'MAX_ENTRIES': 50000},
    }
}

# ── Signup protection (Issue #42) ───────────────────────────────────────────────
# Self-hosted ALTCHA proof of work (no external service). HMAC key derived from SECRET_KEY
# unless ALTCHA_HMAC_KEY is set. Challenges expire after SIGNUP_POW_TTL_SECONDS.
ALTCHA_HMAC_KEY = os.getenv('ALTCHA_HMAC_KEY', '')
SIGNUP_POW_ALGORITHM = 'PBKDF2/SHA-256'
SIGNUP_POW_COST = int(os.getenv('SIGNUP_POW_COST', '1000'))
SIGNUP_POW_MIN_COUNTER = int(os.getenv('SIGNUP_POW_MIN_COUNTER', '1000'))
SIGNUP_POW_MAX_COUNTER = int(os.getenv('SIGNUP_POW_MAX_COUNTER', '4000'))
SIGNUP_POW_TTL_SECONDS = 600
# Limits (allauth rate format amount/duration/per): challenge fetch per IP, signups per target
# address / target domain / overall – against mail bombing through the verification mail.
SIGNUP_RATE_LIMITS = {
    'signup_challenge': os.getenv('SIGNUP_CHALLENGE_LIMIT', '30/m/ip'),
    'signup_address': os.getenv('SIGNUP_ADDRESS_LIMIT', '3/h/key'),
    'signup_domain': os.getenv('SIGNUP_DOMAIN_LIMIT', '100/h/key'),
    'signup_global': os.getenv('SIGNUP_GLOBAL_LIMIT', '500/h/key'),
}
# Unverified accounts older than this are deleted by ``prune_unverified_users`` (entrypoint.sh).
SIGNUP_UNVERIFIED_MAX_AGE_HOURS = int(os.getenv('SIGNUP_UNVERIFIED_MAX_AGE_HOURS', '24'))

# ── Asynchronous mail delivery (Issue #38) ──────────────────────────────────────
# Mails go to a DB outbox; the first attempt runs in a background thread after the request,
# retries need ``process_outbound_mails --loop`` (entrypoint.sh). ``MAIL_ASYNC=False`` sends
# synchronously (always in ``manage.py test``). Mails older than ``MAIL_MAX_AGE_SECONDS`` are dropped.
MAIL_ASYNC = os.getenv('MAIL_ASYNC', 'True').lower() == 'true' and sys.argv[1:2] != ['test']
MAIL_INLINE_WORKER = os.getenv('MAIL_INLINE_WORKER', 'True').lower() == 'true'
MAIL_MAX_AGE_SECONDS = int(os.getenv('MAIL_MAX_AGE_SECONDS', '3600'))
IDP_OIDC_DCR_ENABLED = False
IDP_OIDC_CIMD_ENABLED = False

# ── Security baseline ─────────────────────────────────────────────────────────
SESSION_COOKIE_NAME = 'chepri_session'
SESSION_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_NAME = 'chepri_csrftoken'
CSRF_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_HTTPONLY = False  # must stay readable by JS for the SPA's CSRF header

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
X_FRAME_OPTIONS = 'DENY'
SECURE_CROSS_ORIGIN_OPENER_POLICY = 'same-origin'

if not DEBUG:
    # Set SECURE_SSL_REDIRECT=False behind a TLS-terminating proxy that already redirects.
    SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', 'True') == 'True'
    # e.g. SECURE_PROXY_SSL_HEADER=HTTP_X_FORWARDED_PROTO,https (only behind a trusted proxy!)
    _proxy_header = os.getenv('SECURE_PROXY_SSL_HEADER', '')
    if _proxy_header:
        _name, _, _value = _proxy_header.partition(',')
        SECURE_PROXY_SSL_HEADER = (_name.strip(), _value.strip() or 'https')
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # No preload: opting into the browser preload list is a deliberate, hard-to-revert decision.
    SECURE_HSTS_PRELOAD = False

# Content-Security-Policy (Django built-in). Header is set for all responses incl. the SPA index.
# NOTE: form-action must later allow redirects to registered OIDC redirect URIs.
# 'unsafe-inline' is NOT allowed; the SvelteKit bootstrap script is allowed via hash (see vite.config.ts).
from django.utils.csp import CSP  # noqa: E402

SECURE_CSP = {
    'default-src': [CSP.SELF],
    'img-src': [CSP.SELF, 'data:'],
    'script-src': [CSP.SELF],
    # The hash allows exactly one style attribute: SvelteKit's screen-reader route announcer.
    # It changes if SvelteKit changes that markup (the browser console then reports the new hash).
    'style-src': [
        CSP.SELF,
        CSP.UNSAFE_HASHES,
        'sha256-S8qMpvofolR8Mpjy4kQvEm7m1q8clzU4dfDH0AmvZjo=',
    ],
    'object-src': [CSP.NONE],
    'base-uri': [CSP.NONE],
    'frame-ancestors': [CSP.NONE],
    'form-action': [CSP.SELF],
}

# check --deploy: W021 (HSTS preload) is silenced on purpose — joining the browser preload list
# is practically irreversible and must be a conscious per-domain decision, not a default.
SILENCED_SYSTEM_CHECKS = ['security.W021']
