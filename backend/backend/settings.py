from datetime import timedelta
from pathlib import Path
import os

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
ALLOW_REGISTRATION = os.getenv('ALLOW_REGISTRATION', 'False') == 'True'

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
    'ninja_jwt',
    'ninja_jwt.token_blacklist',
    'users',
    'accounts',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.csp.ContentSecurityPolicyMiddleware',
    'backend.middleware.PermissionsPolicyMiddleware',
    'backend.middleware.AvatarUploadLimitMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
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

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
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

MFA_CHALLENGE_EXPIRY_MINUTES = 5
MFA_APP_NAME = os.getenv('MFA_APP_NAME', 'Chepri')

LANGUAGE_CODE = 'de-de'
TIME_ZONE = 'Europe/Berlin'
USE_I18N = False
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

FRONTEND_BUILD_DIR = Path(os.getenv('FRONTEND_BUILD_DIR', str(BASE_DIR.parent / 'frontend' / 'build')))
WHITENOISE_ROOT = str(FRONTEND_BUILD_DIR)
WHITENOISE_INDEX_FILE = True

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

# JWT
NINJA_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
}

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
    'style-src': [CSP.SELF],
    'object-src': [CSP.NONE],
    'base-uri': [CSP.NONE],
    'frame-ancestors': [CSP.NONE],
    'form-action': [CSP.SELF],
}

# check --deploy: W021 (HSTS preload) is silenced on purpose — joining the browser preload list
# is practically irreversible and must be a conscious per-domain decision, not a default.
SILENCED_SYSTEM_CHECKS = ['security.W021']
