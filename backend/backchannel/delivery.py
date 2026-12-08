"""HTTP delivery of logout tokens: https only, no redirects, short timeout, SSRF-protected.

The target host is resolved once, every address is checked and the connection is pinned to the
checked IP (TLS verification still runs against the original host name), so DNS rebinding between
check and connect is not possible.
"""

import ipaddress
import logging
import socket
from urllib.parse import urlsplit

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter

log = logging.getLogger('chepri.backchannel')

CONNECT_TIMEOUT = 3
READ_TIMEOUT = 5


class DeliveryError(Exception):
    """Failure with a short, log-safe message."""


def _allowed_private_hosts() -> set[str]:
    return {h.strip().lower() for h in getattr(settings, 'BACKCHANNEL_ALLOW_PRIVATE_HOSTS', []) if h.strip()}


def _is_public(ip) -> bool:
    return ip.is_global and not ip.is_multicast


def resolve_checked(url: str) -> tuple[str, str, int, str]:
    """Return (hostname, ip, port, path+query) after validating scheme and address."""
    parts = urlsplit(url)
    host = (parts.hostname or '').lower()
    allow_http = settings.DEBUG and parts.scheme == 'http' and host in {'localhost', '127.0.0.1', '::1'}
    if parts.scheme != 'https' and not allow_http:
        raise DeliveryError('https_required')
    if not host or parts.username or parts.password:
        raise DeliveryError('invalid_url')
    port = parts.port or (443 if parts.scheme == 'https' else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise DeliveryError('dns_failure')
    addresses = []
    for info in infos:
        try:
            addresses.append(ipaddress.ip_address(info[4][0].split('%')[0]))
        except ValueError:
            continue
    if not addresses:
        raise DeliveryError('dns_failure')
    allow_private = host in _allowed_private_hosts() or allow_http
    if not allow_private and not all(_is_public(a) for a in addresses):
        raise DeliveryError('blocked_address')
    path = parts.path or '/'
    if parts.query:
        path += f'?{parts.query}'
    return host, str(addresses[0]), port, path


class _PinnedAdapter(HTTPAdapter):
    """Connect to a fixed IP but verify the certificate / send SNI for the real host name."""

    def __init__(self, hostname: str):
        self._hostname = hostname
        super().__init__()

    def init_poolmanager(self, *args, **kwargs):
        kwargs['server_hostname'] = self._hostname
        kwargs['assert_hostname'] = self._hostname
        super().init_poolmanager(*args, **kwargs)


def post_logout_token(url: str, token: str) -> int:
    """POST ``logout_token`` form-encoded; return the HTTP status. Raises ``DeliveryError``."""
    host, ip, port, path = resolve_checked(url)
    scheme = urlsplit(url).scheme
    netloc = f'[{ip}]' if ':' in ip else ip
    target = f'{scheme}://{netloc}:{port}{path}'
    session = requests.Session()
    session.trust_env = False  # no proxies from the environment
    if scheme == 'https':
        session.mount('https://', _PinnedAdapter(host))
    try:
        response = session.post(
            target,
            data={'logout_token': token},
            headers={'Host': host if port in (80, 443) else f'{host}:{port}', 'Cache-Control': 'no-store'},
            timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            allow_redirects=False,
        )
    except requests.exceptions.SSLError:
        raise DeliveryError('tls_error')
    except requests.exceptions.Timeout:
        raise DeliveryError('timeout')
    except requests.exceptions.RequestException:
        raise DeliveryError('connection_error')
    finally:
        session.close()
    return response.status_code
