import base64
import hashlib
import re

from django.conf import settings
from django.contrib import admin
from django.http import HttpResponse, HttpResponseNotFound
from django.urls import include, path, re_path

from backend.api import api
from oidc import views as oidc_views


_INLINE_SCRIPT_RE = re.compile(r'<script(?![^>]*\ssrc=)[^>]*>(.*?)</script>', re.DOTALL)
_spa_cache: dict = {}


def _load_spa_index():
    """Return (html bytes, inline-script CSP hashes) of index.html, cached by mtime."""
    index_file = settings.FRONTEND_BUILD_DIR / 'index.html'
    if not index_file.exists():
        return None
    mtime = index_file.stat().st_mtime
    if _spa_cache.get('mtime') != mtime:
        content = index_file.read_bytes()
        hashes = [
            "'sha256-%s'" % base64.b64encode(hashlib.sha256(m.encode()).digest()).decode()
            for m in _INLINE_SCRIPT_RE.findall(content.decode())
        ]
        _spa_cache.update(mtime=mtime, content=content, hashes=hashes)
    return _spa_cache['content'], _spa_cache['hashes']


def spa_index(request):
    loaded = _load_spa_index()
    if loaded is None:
        return HttpResponse('Frontend not built. Run: cd frontend && npm run build', status=503)
    content, hashes = loaded
    response = HttpResponse(content, content_type='text/html')
    # SvelteKit's bootstrap is an inline script: allow exactly its hash, never 'unsafe-inline'.
    csp = dict(settings.SECURE_CSP)
    csp['script-src'] = [*csp.get('script-src', []), *hashes]
    response._csp_config = csp
    return response


urlpatterns = []

if settings.ENABLE_DJANGO_ADMIN:
    urlpatterns.append(path('django-admin/', admin.site.urls))
else:
    # Without this, the SPA catch-all below would answer with 200 + index.html
    urlpatterns.append(re_path(r'^django-admin/', lambda request: HttpResponseNotFound()))

urlpatterns += [
    # OIDC provider (/.well-known/*, /identity/o/*) — must precede the SPA catch-all
    # authorize: Chepri view with remembered consent (same URL/name as allauth's)
    path('identity/o/authorize', oidc_views.authorization, name='authorization'),
    path('', include('allauth.idp.urls')),
    path('api/_allauth/', include('allauth.headless.urls')),
    path('api/', api.urls),
    re_path(r'^.*$', spa_index),
]
