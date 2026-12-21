import json
import re

from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import format_hotp_value, hotp_value, yield_hotp_counters_from_time
from django.conf import settings
from django.contrib.auth.models import Group
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from accounts.testing import force_login, mfa_user, verify_email
from signup_protection.testing import protection_fields

BASE = '/api/_allauth/browser/v1'
SECRET = 'JBSWY3DPEHPK3PXP'
PW = 'a-very-long-passphrase-42'


def totp_code(secret=SECRET):
    return format_hotp_value(hotp_value(secret, next(yield_hotp_counters_from_time())))


class Base(TestCase):
    def setUp(self):
        cache.clear()

    def post(self, path, data, client=None):
        return (client or self.client).post(
            f'{BASE}{path}', json.dumps(data), content_type='application/json'
        )

    def flows(self, r):
        return {f['id'] for f in r.json()['data'].get('flows', []) if f.get('is_pending')}


@override_settings(ALLOW_REGISTRATION=True)
class SignupTests(Base):
    def signup(self, email='new@x.de'):
        return self.post('/auth/signup', {'email': email, 'password': PW, **protection_fields()})

    def test_signup_verify_by_code_and_no_token_in_response(self):
        r = self.signup()
        self.assertEqual(r.status_code, 401)
        self.assertIn('verify_email', self.flows(r))
        self.assertEqual(len(mail.outbox), 1)
        code = re.search(r'\b([A-Z0-9]{4}-[A-Z0-9]{4})\b', mail.outbox[0].body).group(1)
        r = self.post('/auth/email/verify', {'key': code})
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertNotIn('session_token', json.dumps(body))
        self.assertNotIn('access_token', json.dumps(body))

    def test_fresh_signup_session_is_usable_after_email_code_verification(self):
        """Password + e-mail code is the same 2nd factor as a normal login without TOTP."""
        self.signup()
        code = re.search(r'\b([A-Z0-9]{4}-[A-Z0-9]{4})\b', mail.outbox[0].body).group(1)
        self.assertEqual(self.client.get('/api/portal/apps').status_code, 401)  # not verified yet
        r = self.post('/auth/email/verify', {'key': code})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.client.get('/api/portal/apps').status_code, 200)
        self.assertEqual(self.client.get('/api/me/grants').status_code, 200)

    def test_protected_api_denied_until_factor_enrolled(self):
        from django.contrib.auth import get_user_model

        u = get_user_model().objects.create_user('s', 's@x.de', PW)
        u.groups.add(Group.objects.get(name='Chepri-Admins'))  # Chepri-Admin (is_staff no longer counts)
        self.client.force_login(u)  # e.g. session after signup
        self.assertEqual(self.client.get('/api/users').status_code, 401)
        me = self.client.get('/api/auth/me')
        self.assertEqual(me.status_code, 200)
        self.assertFalse(me.json()['mfa_enabled'])
        Authenticator.objects.create(user=u, type=Authenticator.Type.TOTP, data={'secret': SECRET})
        # Enrolment alone is no proof: this session never passed a 2nd factor (Issue #29).
        self.assertEqual(self.client.get('/api/users').status_code, 401)

    def test_signup_generates_unique_username_without_asking(self):
        from django.contrib.auth import get_user_model

        self.assertEqual(self.signup('same@x.de').status_code, 401)
        self.assertEqual(self.signup('same@y.de').status_code, 401)
        names = list(get_user_model().objects.values_list('username', flat=True))
        self.assertEqual(len(names), 2)
        self.assertTrue(all(names) and len(set(names)) == 2)

    def test_login_by_username_no_longer_possible(self):
        mfa_user('alice', 'alice@x.de', PW)
        r = self.post('/auth/login', {'username': 'alice', 'password': PW})
        self.assertEqual(r.status_code, 400)

    def test_signup_existing_email_does_not_reveal_account(self):
        mfa_user('taken', 'taken@x.de')
        r1 = self.signup('taken@x.de')
        r2 = self.signup('fresh@x.de')
        self.assertEqual(r1.status_code, r2.status_code)
        self.assertEqual(self.flows(r1), self.flows(r2))


class RegistrationToggleTests(Base):
    @override_settings(ALLOW_REGISTRATION=False)
    def test_signup_impossible_when_disabled(self):
        r = self.post('/auth/signup', {'email': 'n@x.de', 'password': PW, **protection_fields()})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Client().get('/api/config').json(), {'allow_registration': False})

    @override_settings(ALLOW_REGISTRATION=True)
    def test_config_reflects_setting(self):
        self.assertEqual(self.client.get('/api/config').json(), {'allow_registration': True})


class LoginAndMFATests(Base):
    def setUp(self):
        super().setUp()
        self.user = mfa_user('alice', 'alice@x.de', PW)

    def test_password_login_requires_totp(self):
        r = self.post('/auth/login', {'email': 'alice@x.de', 'password': PW})
        self.assertEqual(r.status_code, 401)
        self.assertIn('mfa_authenticate', self.flows(r))
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        bad = self.post('/auth/2fa/authenticate', {'code': '000000'})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        ok = self.post('/auth/2fa/authenticate', {'code': totp_code()})
        self.assertEqual(ok.status_code, 200, ok.content)
        me = self.client.get('/api/auth/me')
        self.assertEqual(me.status_code, 200)
        self.assertTrue(me.json()['mfa_enabled'])
        self.assertEqual(self.client.get('/api/users').status_code, 403)

    def test_login_by_email_works(self):
        r = self.post('/auth/login', {'email': 'alice@x.de', 'password': PW})
        self.assertIn('mfa_authenticate', self.flows(r))

    def test_logout(self):
        force_login(self.client, self.user)
        self.assertEqual(self.client.delete(f'{BASE}/auth/session').status_code, 401)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_login_rate_limited(self):
        codes = set()
        for _ in range(8):
            r = self.post('/auth/login', {'email': 'alice@x.de', 'password': 'wrong-password-1'})
            codes |= {e['code'] for e in r.json().get('errors', [])}
        self.assertIn('too_many_login_attempts', codes)
        # even the right password is refused while locked
        r = self.post('/auth/login', {'email': 'alice@x.de', 'password': PW})
        self.assertEqual(r.status_code, 400)

    def test_login_wrong_user_same_error_as_wrong_password(self):
        a = self.post('/auth/login', {'email': 'alice@x.de', 'password': 'wrong-password-1'})
        cache.clear()
        b = self.post('/auth/login', {'email': 'ghost@x.de', 'password': 'wrong-password-1'})
        self.assertEqual(a.status_code, b.status_code)
        self.assertEqual(a.json()['errors'][0]['code'], b.json()['errors'][0]['code'])


class PasswordResetTests(Base):
    def test_reset_request_does_not_enumerate(self):
        mfa_user('bob', 'bob@x.de')
        known = self.post('/auth/password/request', {'email': 'bob@x.de'})
        unknown = self.post('/auth/password/request', {'email': 'nobody@x.de'})
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.status_code, 200)


class TOTPAndRecoveryTests(Base):
    def setUp(self):
        super().setUp()
        from django.contrib.auth import get_user_model

        self.user = verify_email(get_user_model().objects.create_user('carol', 'carol@x.de', PW))
        force_login(self.client, self.user)
        r = self.post('/auth/reauthenticate', {'password': PW})
        self.assertEqual(r.status_code, 200, r.content)

    def test_totp_setup_then_recovery_codes(self):
        r = self.client.get(f'{BASE}/account/authenticators/totp')
        self.assertEqual(r.status_code, 404)
        secret = r.json()['meta']['secret']
        r = self.post('/account/authenticators/totp', {'code': totp_code(secret)})
        self.assertEqual(r.status_code, 200, r.content)
        r = self.client.get(f'{BASE}/account/authenticators/recovery-codes')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()['data']['unused_code_count'] > 0)
        self.assertEqual(self.client.get('/api/users').status_code, 403)  # now MFA-enrolled, not admin

    def test_webauthn_creation_options_available(self):
        r = self.client.get(f'{BASE}/account/authenticators/webauthn')
        self.assertIn(r.status_code, (200, 401), r.content)

    def test_passkey_login_requires_user_verification(self):
        r = self.client.get(f'{BASE}/auth/webauthn/login')
        self.assertEqual(r.status_code, 200, r.content)
        opts = r.json()['data']['request_options']['publicKey']
        self.assertEqual(opts['userVerification'], 'required')
        self.assertEqual(opts['rpId'], settings.WEBAUTHN_RP_ID)


class EmailCodeSecondFactorTests(Base):
    CODE_RE = r'\b([A-Z0-9]{4}-[A-Z0-9]{4}|[A-Z0-9]{6,8})\b'

    def make_user(self, name='dave'):
        from django.contrib.auth import get_user_model

        return verify_email(get_user_model().objects.create_user(name, f'{name}@x.de', PW))

    def login(self, name='dave'):
        mail.outbox.clear()
        return self.post('/auth/login', {'email': f'{name}@x.de', 'password': PW})

    def sent_code(self):
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['dave@x.de'])
        return re.search(r'\n\s*([A-Z0-9]{4}-[A-Z0-9]{4}|[A-Z0-9]{6,8})\s*\n', mail.outbox[0].body).group(1)

    def test_password_only_user_needs_email_code(self):
        self.make_user()
        r = self.login()
        self.assertEqual(r.status_code, 401)
        self.assertIn('login_by_code', self.flows(r))
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        r = self.post('/auth/code/confirm', {'code': self.sent_code()})
        self.assertEqual(r.status_code, 200, r.content)
        me = self.client.get('/api/auth/me')
        self.assertEqual(me.status_code, 200)
        self.assertTrue(me.json()['mfa_enabled'])
        self.assertEqual(self.client.get('/api/users').status_code, 403)  # authenticated, not admin

    def test_wrong_code_locks_stage(self):
        self.make_user()
        self.login()
        good = self.sent_code()
        for _ in range(3):
            self.assertEqual(self.post('/auth/code/confirm', {'code': 'XXXX-XXXX'}).status_code, 400)
        r = self.post('/auth/code/confirm', {'code': good})
        self.assertNotEqual(r.status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_expired_code_rejected(self):
        from unittest import mock
        import time

        self.make_user()
        self.login()
        code = self.sent_code()
        real = time.time
        with mock.patch('time.time', lambda: real() + 400):
            r = self.post('/auth/code/confirm', {'code': code})
        self.assertNotEqual(r.status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_totp_user_gets_totp_stage_and_no_email(self):
        mfa_user('erin', 'erin@x.de', PW)
        mail.outbox.clear()
        r = self.post('/auth/login', {'email': 'erin@x.de', 'password': PW})
        self.assertIn('mfa_authenticate', self.flows(r))
        self.assertNotIn('login_by_code', self.flows(r))
        self.assertEqual(len(mail.outbox), 0)

    def test_passkey_user_gets_no_email_code(self):
        from django.contrib.auth import get_user_model

        u = verify_email(get_user_model().objects.create_user('pk', 'pk@x.de', PW))
        Authenticator.objects.create(user=u, type=Authenticator.Type.WEBAUTHN, data={'name': 'k'})
        mail.outbox.clear()
        r = self.post('/auth/login', {'email': 'pk@x.de', 'password': PW})
        self.assertIn('mfa_authenticate', self.flows(r))
        self.assertNotIn('login_by_code', self.flows(r))
        self.assertEqual(len(mail.outbox), 0)

    def test_standalone_code_login_blocked(self):
        self.make_user()
        for path in ('/auth/code/request', '/auth/reauthenticate/code/request'):
            r = self.post(path, {'email': 'dave@x.de'})
            self.assertEqual(r.status_code, 404, path)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_unverified_email_gets_no_login_code(self):
        from django.contrib.auth import get_user_model

        u = get_user_model().objects.create_user('unv', 'unv@x.de', PW)
        EmailAddress.objects.create(user=u, email=u.email, verified=False, primary=True)
        mail.outbox.clear()
        r = self.post('/auth/login', {'email': 'unv@x.de', 'password': PW})
        self.assertNotIn('login_by_code', self.flows(r))
        self.assertIn('verify_email', self.flows(r))

    def test_forged_code_record_without_session_flag_denied(self):
        u = self.make_user('frank')
        self.client.force_login(u)
        s = self.client.session
        s['account_authentication_methods'] = [{'method': 'code', 'at': 1}]
        s.save()
        self.assertEqual(self.client.get('/api/users').status_code, 401)


class SessionAuthTests(TestCase):
    def test_no_jwt_leftovers(self):
        self.assertFalse(hasattr(settings, 'NINJA_JWT'))
        self.assertNotIn('ninja_jwt', ' '.join(settings.INSTALLED_APPS))
        self.assertEqual(settings.HEADLESS_CLIENTS, ('browser',))
        self.assertTrue(settings.HEADLESS_ONLY)

    def test_bearer_token_is_not_accepted(self):
        r = self.client.get('/api/auth/me', HTTP_AUTHORIZATION='Bearer abc')
        self.assertEqual(r.status_code, 401)

    def test_csrf_enforced_on_unsafe_methods(self):
        u = mfa_user()
        c = Client(enforce_csrf_checks=True)
        force_login(c, u)
        r = c.patch('/api/me/profile', {'display_name': 'x'}, content_type='application/json')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(c.get('/api/auth/me').status_code, 200)

    def test_every_api_operation_has_auth_except_public_allowlist(self):
        from backend.api import api

        public = set()
        for router_prefix, router in api._routers:
            for path, view in router.path_operations.items():
                for op in view.operations:
                    if not op.auth_callbacks:
                        public.add((router_prefix + path, tuple(sorted(op.methods))))
        self.assertEqual(
            {p for p, _ in public},
            {'/config', '/users/{sub}/avatar', '/apps/{app_id}/logo', '/oidc/client-info',
             '/signup/challenge'},
            public,
        )

    def test_session_cookie_age_12h(self):
        self.assertEqual(settings.SESSION_COOKIE_AGE, 12 * 3600)
        self.assertFalse(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)


class ProfileAndLastMethodTests(Base):
    WEBAUTHN = f'{BASE}/account/authenticators/webauthn'

    def _passkey(self, user, name='k'):
        return Authenticator.objects.create(
            user=user, type=Authenticator.Type.WEBAUTHN, data={'name': name, 'credential': {}}
        )

    def _delete(self, ids):
        return self.client.delete(
            self.WEBAUTHN, json.dumps({'authenticators': ids}), content_type='application/json'
        )

    def _login(self, user):
        from accounts.testing import fresh_login

        fresh_login(self.client, user)

    def test_profile_patch_updates_only_own_whitelisted_fields(self):
        u = mfa_user()
        self._login(u)
        r = self.client.patch(
            '/api/me/profile',
            {'first_name': 'A', 'locale': 'en'},
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 200)
        u.refresh_from_db()
        self.assertEqual((u.first_name, u.locale), ('A', 'en'))
        bad = self.client.patch('/api/me/profile', {'locale': 'xx'}, content_type='application/json')
        self.assertEqual(bad.status_code, 422)

    def test_last_passkey_of_passwordless_user_cannot_be_deleted(self):
        u = mfa_user()
        u.set_unusable_password()
        u.save()
        key = self._passkey(u)
        self._login(u)
        r = self._delete([key.pk])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['errors'][0]['code'], 'last_login_method')
        self.assertTrue(Authenticator.objects.filter(pk=key.pk).exists())

    def test_one_of_two_passkeys_can_be_deleted(self):
        u = mfa_user()
        u.set_unusable_password()
        u.save()
        k1, k2 = self._passkey(u, 'a'), self._passkey(u, 'b')
        self._login(u)
        self.assertEqual(self._delete([k1.pk, k2.pk]).status_code, 400)
        self.assertNotEqual(self._delete([k1.pk]).status_code, 400)  # 401 = allauth reauth, not us

    def test_passkey_can_be_deleted_when_password_exists(self):
        u = mfa_user()
        key = self._passkey(u)
        self._login(u)
        self.assertNotEqual(self._delete([key.pk]).status_code, 400)  # 401 = allauth reauth, not us


@override_settings(ENABLE_DJANGO_ADMIN=True)
class DjangoAdminBypassTests(TestCase):
    """Issue #29: /django-admin/ must not yield a session without a completed 2nd factor."""

    def setUp(self):
        from django.contrib.auth import get_user_model

        cache.clear()
        self.user = mfa_user('adm', 'adm@x.de')
        self.user.is_staff = True
        self.user.save()
        self.user.groups.add(Group.objects.get(name='Chepri-Admins'))
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

    def _urlconf_admin(self):
        from importlib import reload

        from django.urls import clear_url_caches

        import backend.urls

        reload(backend.urls)
        clear_url_caches()
        self.addCleanup(self._reset_urlconf)

    @staticmethod
    def _reset_urlconf():
        from importlib import reload

        from django.urls import clear_url_caches

        import backend.urls

        with override_settings(ENABLE_DJANGO_ADMIN=False):
            reload(backend.urls)
        clear_url_caches()

    def test_admin_login_form_never_authenticates(self):
        self._urlconf_admin()
        r = self.client.post(
            '/django-admin/login/', {'username': 'adm', 'password': 'pw-for-tests-123456'}
        )
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/login?next='))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        self.assertEqual(self.client.get('/api/users').status_code, 401)

    def test_get_login_redirects_to_spa_login(self):
        self._urlconf_admin()
        r = self.client.get('/django-admin/login/?next=/django-admin/auth/')
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login?next=%2Fdjango-admin%2Fauth%2F', r['Location'])

    def test_foreign_next_is_ignored(self):
        self._urlconf_admin()
        r = self.client.get('/django-admin/login/?next=https://evil.example/')
        self.assertIn('%2Fdjango-admin%2F', r['Location'])
        self.assertNotIn('evil', r['Location'])

    def test_session_without_proof_is_logged_out_and_denied(self):
        self._urlconf_admin()
        self.client.force_login(self.user)  # e.g. a bypass session: logged in, enrolled, no proof
        self.assertEqual(self.client.get('/api/users').status_code, 401)
        r = self.client.get('/django-admin/')
        self.assertEqual(r.status_code, 302)
        r = self.client.get(r['Location'])  # admin login endpoint ends the proof-less session
        self.assertTrue(r['Location'].startswith('/login?next='))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_session_with_proof_reaches_admin(self):
        self._urlconf_admin()
        force_login(self.client, self.user)
        self.assertEqual(self.client.get('/django-admin/').status_code, 200)

    def test_authorize_requires_proof(self):
        self.client.force_login(self.user)
        url = (
            '/identity/o/authorize?response_type=code&client_id=x&code_challenge=abc'
            '&code_challenge_method=S256&redirect_uri=https://a.example/cb'
        )
        r = self.client.get(url)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/login?next='))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.client.force_login(self.user)
        # enrolled user without proof: the session is ended before the view, no code is issued
        r = self.client.post('/identity/o/authorize', {})
        self.assertIn(r.status_code, (302, 403))
        self.assertNotIn('code=', r.get('Location', ''))
        self.assertNotIn('_auth_user_id', self.client.session)



class SessionWithoutProofTests(TestCase):
    """Issue #29 (review follow-up): sessions without 2nd-factor proof must not stay usable."""

    H = '/api/_allauth/browser/v1'

    def setUp(self):
        cache.clear()
        self.user = mfa_user('flagless', 'flagless@x.de')

    def _flagless_login(self):
        self.client.force_login(self.user)  # no chepri_2fa_passed

    def test_enrolled_user_session_without_proof_is_ended(self):
        self._flagless_login()
        r = self.client.get(f'{self.H}/auth/session')
        self.assertEqual(r.status_code, 401)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_flagless_session_cannot_reach_headless_account_endpoints(self):
        self._flagless_login()
        totp = Authenticator.objects.get(user=self.user, type=Authenticator.Type.TOTP)
        r = self.client.delete(f'{self.H}/account/authenticators/totp')
        self.assertNotEqual(r.status_code, 200)
        r = self.client.post(
            f'{self.H}/account/email',
            json.dumps({'email': 'evil@attacker.test'}),
            content_type='application/json',
        )
        self.assertNotEqual(r.status_code, 200)
        self.assertTrue(Authenticator.objects.filter(pk=totp.pk).exists())
        self.assertFalse(EmailAddress.objects.filter(email='evil@attacker.test').exists())

    def test_session_with_proof_stays_valid(self):
        force_login(self.client, self.user)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)
        self.assertEqual(self.client.get(f'{self.H}/auth/session').status_code, 200)

    def test_user_without_factor_keeps_enrolment_session(self):
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.create_user('fresh', 'fresh@x.de', 'pw-for-tests-123456')
        verify_email(user)
        self.client.force_login(user)  # fresh signup: may enrol a factor without proof
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)

    def test_end_all_sessions_command(self):
        from django.contrib.sessions.models import Session
        from django.core.management import call_command

        force_login(self.client, self.user)
        self.assertTrue(Session.objects.exists())
        call_command('end_all_sessions', stdout=__import__('io').StringIO())
        self.assertFalse(Session.objects.exists())
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)


class DjangoAdminPrivilegeFieldsTests(TestCase):
    """Issue #30 (review): non-superuser staff cannot edit privilege fields in the Django admin."""

    def test_privilege_fields_readonly_for_non_superuser(self):
        from django.contrib import admin
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from django.test import RequestFactory

        user_admin = admin.site._registry[get_user_model()]
        group_admin = admin.site._registry[Group]
        rf = RequestFactory().get('/')
        staff = get_user_model()(username='s', is_staff=True)
        rf.user = staff
        for field in ('is_superuser', 'is_staff', 'groups', 'user_permissions'):
            self.assertIn(field, user_admin.get_readonly_fields(rf))
        self.assertIn('permissions', group_admin.get_readonly_fields(rf))
        self.assertFalse(group_admin.has_delete_permission(rf))
        staff.is_superuser = True
        self.assertNotIn('is_superuser', user_admin.get_readonly_fields(rf))
        self.assertNotIn('permissions', group_admin.get_readonly_fields(rf))


class LoginEmailPinningTests(EmailCodeSecondFactorTests):
    """Issue #29 (review): e-mail stages are always aimed at the primary address."""

    def _user(self, name, primary_verified=True):
        from django.contrib.auth import get_user_model

        u = get_user_model().objects.create_user(name, f'{name}@x.de', PW)
        EmailAddress.objects.create(user=u, email=u.email, verified=primary_verified, primary=True)
        return u

    def test_code_goes_to_primary_not_to_unverified_side_address(self):
        u = self._user('gina')
        EmailAddress.objects.create(user=u, email='typo@attacker.test', verified=False, primary=False)
        mail.outbox.clear()
        r = self.post('/auth/login', {'email': 'typo@attacker.test', 'password': PW})
        self.assertIn('login_by_code', self.flows(r))
        self.assertEqual([m.to for m in mail.outbox], [['gina@x.de']])

    def test_verified_side_address_does_not_bypass_unverified_primary(self):
        u = self._user('hank', primary_verified=False)
        EmailAddress.objects.create(user=u, email='side@x.de', verified=True, primary=False)
        mail.outbox.clear()
        r = self.post('/auth/login', {'email': 'side@x.de', 'password': PW})
        self.assertNotEqual(r.status_code, 200, r.content)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)
        self.assertIn('verify_email', self.flows(r))
        self.assertEqual([m.to for m in mail.outbox], [['hank@x.de']])  # to the primary address

    def test_no_primary_row_falls_back_to_verified_address_with_code(self):
        from django.contrib.auth import get_user_model

        u = get_user_model().objects.create_user('ivy', 'ivy@x.de', PW)
        EmailAddress.objects.create(user=u, email='ivy-side@x.de', verified=True, primary=False)
        mail.outbox.clear()
        r = self.post('/auth/login', {'email': 'ivy-side@x.de', 'password': PW})
        self.assertIn('login_by_code', self.flows(r))
        self.assertEqual([m.to for m in mail.outbox], [['ivy-side@x.de']])
