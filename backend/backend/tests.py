import importlib
import os
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import clear_url_caches

import backend.urls


def _reload_urls():
    clear_url_caches()
    importlib.reload(backend.urls)


class DjangoAdminToggleTests(SimpleTestCase):
    def tearDown(self):
        _reload_urls()

    @override_settings(ENABLE_DJANGO_ADMIN=False)
    def test_admin_returns_404_when_disabled(self):
        _reload_urls()
        self.assertEqual(Client().get('/django-admin/').status_code, 404)
        self.assertEqual(Client().get('/django-admin/login/').status_code, 404)

    @override_settings(ENABLE_DJANGO_ADMIN=True)
    def test_admin_mounted_when_enabled(self):
        _reload_urls()
        self.assertNotEqual(Client().get('/django-admin/login/').status_code, 404)


class SecurityHeaderTests(SimpleTestCase):
    def test_headers_on_api_response(self):
        r = Client().get('/api/config')
        self.assertEqual(r.status_code, 200)
        csp = r['Content-Security-Policy']
        for part in ("default-src 'self'", "object-src 'none'", "base-uri 'none'",
                     "frame-ancestors 'none'", "form-action 'self'"):
            self.assertIn(part, csp)
        self.assertNotIn('unsafe-inline', csp)
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(r['Referrer-Policy'], 'strict-origin-when-cross-origin')
        self.assertEqual(r['X-Frame-Options'], 'DENY')
        self.assertEqual(r['Cross-Origin-Opener-Policy'], 'same-origin')
        self.assertEqual(
            r['Permissions-Policy'], 'camera=(), microphone=(), geolocation=(), payment=()'
        )
        self.assertNotIn('publickey-credentials', r['Permissions-Policy'])

    @override_settings(SECURE_SSL_REDIRECT=False, SECURE_HSTS_SECONDS=31536000,
                       SECURE_HSTS_INCLUDE_SUBDOMAINS=True)
    def test_hsts_on_https_request(self):
        r = Client().get('/api/config', secure=True)
        self.assertEqual(r['Strict-Transport-Security'], 'max-age=31536000; includeSubDomains')

    def test_spa_index_allows_inline_script_by_hash_only(self):
        r = Client().get('/some/spa/route')
        if r.status_code == 503:
            self.skipTest('frontend not built')
        csp = r['Content-Security-Policy']
        self.assertIn("'sha256-", csp)
        self.assertNotIn('unsafe-inline', csp)


class SpaStartPageTests(SimpleTestCase):
    """“/” must come from spa_index: whitenoise would send it without the inline-script hashes."""

    def test_start_page_allows_inline_script_by_hash(self):
        with tempfile.TemporaryDirectory() as build:
            (Path(build) / 'index.html').write_text('<html><script>start()</script></html>')
            with override_settings(FRONTEND_BUILD_DIR=Path(build), WHITENOISE_ROOT=build):
                for path in ('/', '/login'):
                    with self.subTest(path=path):
                        r = Client().get(path)
                        self.assertEqual(r.status_code, 200)
                        self.assertIn("'sha256-", r['Content-Security-Policy'])


class PasswordHashingTests(TestCase):
    def test_new_password_uses_argon2(self):
        user = get_user_model().objects.create_user('u1', password='a-long-secret-pass-123')
        self.assertTrue(user.password.startswith('argon2$'))

    def test_pbkdf2_hash_is_upgraded_on_login(self):
        from django.contrib.auth.hashers import PBKDF2PasswordHasher

        user = get_user_model().objects.create_user('u2', password='x')
        user.password = PBKDF2PasswordHasher().encode('a-long-secret-pass-123', 'salt')
        user.save()
        self.assertTrue(user.check_password('a-long-secret-pass-123'))
        user.refresh_from_db()
        self.assertTrue(user.password.startswith('argon2$'))

    def test_minimum_length_is_12(self):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            validate_password('Short1!xyz')


class SecretKeyTests(SimpleTestCase):
    def _import_settings(self, **env):
        base = {'DEBUG': 'False'}
        base.update(env)
        with mock.patch.dict(os.environ, base, clear=True), mock.patch('dotenv.load_dotenv'):
            import backend.settings as s

            return importlib.reload(s)

    def tearDown(self):
        import backend.settings as s

        importlib.reload(s)

    def test_missing_secret_key_fails_in_prod(self):
        with self.assertRaises(ImproperlyConfigured):
            self._import_settings()

    def test_placeholder_secret_key_fails_in_prod(self):
        with self.assertRaises(ImproperlyConfigured):
            self._import_settings(SECRET_KEY='change-me-in-production')

    @staticmethod
    def _pem():
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        return (
            rsa.generate_private_key(public_exponent=65537, key_size=2048)
            .private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            .decode()
        )

    def _prod_env(self, **extra):
        env = {
            'SECRET_KEY': 'x' * 60,
            'CHEPRI_ISSUER': 'https://chepri.example.com/',
            'OIDC_PRIVATE_KEY': self._pem().replace('\n', '\\n'),
        }
        env.update(extra)
        return env

    def test_real_secret_key_accepted(self):
        s = self._import_settings(**self._prod_env())
        self.assertEqual(s.SECRET_KEY, 'x' * 60)
        self.assertFalse(s.ENABLE_DJANGO_ADMIN)
        self.assertEqual(s.CHEPRI_ISSUER, 'https://chepri.example.com')  # trailing slash stripped
        self.assertTrue(s.IDP_OIDC_PRIVATE_KEYS[0]['pem'].startswith('-----BEGIN'))

    def test_oidc_issuer_required_in_prod(self):
        with self.assertRaises(ImproperlyConfigured):
            self._import_settings(**self._prod_env(CHEPRI_ISSUER='http://insecure.example.com'))

    def test_oidc_signing_key_required_in_prod(self):
        env = self._prod_env()
        del env['OIDC_PRIVATE_KEY']
        with self.assertRaises(ImproperlyConfigured):
            self._import_settings(**env)
