import re
from urllib.parse import urlsplit

from django.conf import settings
from ninja.errors import HttpError

MAX_URIS = 20
MAX_URI_LENGTH = 500
_BAD_CHARS = re.compile(r'[\s\x00-\x1f\x7f\\*]')
_LOCAL_HOSTS = {'localhost', '127.0.0.1', '[::1]'}


def validate_https_url(value: str, field: str = 'URL') -> str:
    """Exact absolute URL: https (``http://localhost`` only with DEBUG), no wildcard/fragment/userinfo."""
    value = (value or '').strip()
    if not value or len(value) > MAX_URI_LENGTH or _BAD_CHARS.search(value):
        raise HttpError(400, f'Invalid {field}: {value[:80]!r}')
    try:
        parts = urlsplit(value)
        host = parts.hostname
        parts.port  # noqa: B018 - raises on invalid port
    except ValueError:
        raise HttpError(400, f'Invalid {field}: {value[:80]!r}')
    if not host or parts.fragment or '#' in value or parts.username or parts.password:
        raise HttpError(400, f'Invalid {field}: no fragments or credentials allowed')
    local_http = parts.scheme == 'http' and settings.DEBUG and host in {'localhost', '127.0.0.1', '::1'}
    if parts.scheme != 'https' and not local_http:
        raise HttpError(400, f'{field} must use https')
    return value


def validate_uri_list(values: list[str], field: str) -> list[str]:
    if len(values) > MAX_URIS:
        raise HttpError(400, f'Too many {field} (max {MAX_URIS})')
    cleaned = [validate_https_url(v, field) for v in values]
    return list(dict.fromkeys(cleaned))  # de-duplicate, keep order


def validate_required_scopes(client, values: list[str]) -> list[str]:
    """Required scopes must be scopes the client may use; ``openid`` is implicit (not stored)."""
    allowed = client.scopes.split()
    unknown = [v for v in values if v not in allowed]
    if unknown:
        raise HttpError(400, f'Unknown required_scopes: {unknown[0][:40]!r}')
    wanted = set(values) - {'openid'}
    return [scope for scope in allowed if scope in wanted]  # canonical order, de-duplicated

