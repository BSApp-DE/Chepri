import json
import base64
import re
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import jwt
from accounts.auth import SECOND_FACTOR_SESSION_KEY
from accounts.testing import force_login, fresh_login, mfa_user
from allauth.idp.oidc.models import Client, Token
from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from oidc.models import ConsentGrant
from signup_protection.testing import protection_fields

REDIRECT = 'https://app.example.com/callback'
SECRET = 'client-secret-for-tests'
AUTHORIZE = '/identity/o/authorize'
TOKEN = '/identity/o/api/token'


def pkce_pair():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=')
    return verifier, challenge.decode()


class OIDCTestBase(TestCase):
    def setUp(self):
        self.user = mfa_user(first_name='Erika', last_name='Muster', display_name='Erika M.')
        self.user.groups.add(Group.objects.create(name='Trainer'), Group.objects.create(name='Admins'))
        self.client_obj = self.make_client('confidential')
        fresh_login(self.client, self.user)

    def make_client(self, type_, grants='authorization_code\nrefresh_token'):
        obj = Client(
            id=f'{type_}-app',
            name=type_,
            type=type_,
            scopes='openid\nprofile\nemail\ngroups\nroles\noffline_access',
            default_scopes='openid',
            grant_types=grants,
            redirect_uris=REDIRECT,
            skip_consent=True,
        )
        obj.set_secret(SECRET)
        obj.set_post_logout_redirect_uris(['https://app.example.com/bye'])
        obj.save()
        return obj

    def authorize(self, client_id='confidential-app', challenge=None, method='S256', **extra):
        params = {
            'client_id': client_id,
            'response_type': 'code',
            'redirect_uri': REDIRECT,
            'scope': 'openid profile email groups roles offline_access',
            'state': 'xyz',
            **extra,
        }
        if challenge:
            params['code_challenge'] = challenge
            params['code_challenge_method'] = method
        return self.client.get(AUTHORIZE, params)

    def get_code(self, client_id='confidential-app'):
        verifier, challenge = pkce_pair()
        response = self.authorize(client_id, challenge)
        self.assertEqual(response.status_code, 302, response.content)
        self.assertTrue(response['Location'].startswith(REDIRECT), response['Location'])
        qs = parse_qs(urlparse(response['Location']).query)
        self.assertEqual(qs['state'], ['xyz'])
        return qs['code'][0], verifier

    def token(self, **data):
        data.setdefault('client_id', 'confidential-app')
        data.setdefault('client_secret', SECRET)
        return self.client.post(TOKEN, data)

    def full_flow(self):
        code, verifier = self.get_code()
        response = self.token(
            grant_type='authorization_code', code=code, redirect_uri=REDIRECT, code_verifier=verifier
        )
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()


class DiscoveryTests(OIDCTestBase):
    def test_discovery_and_jwks(self):
        config = self.client.get('/.well-known/openid-configuration').json()
        self.assertEqual(config['authorization_endpoint'].split('/identity')[1], '/o/authorize')
        self.assertIn('S256', config['code_challenge_methods_supported'])
        self.assertNotIn('plain', config['code_challenge_methods_supported'])
        self.assertNotIn('registration_endpoint', config)
        keys = self.client.get('/.well-known/jwks.json').json()['keys']
        self.assertEqual(len(keys), 1)
        self.assertEqual(keys[0]['kty'], 'RSA')
        self.assertNotIn('d', keys[0])  # never leak the private part

    def test_discovery_not_shadowed_by_spa(self):
        response = self.client.get('/.well-known/openid-configuration')
        self.assertEqual(response['Content-Type'], 'application/json')

    def test_dcr_and_device_flow_disabled(self):
        from django.urls import NoReverseMatch, reverse

        with self.assertRaises(NoReverseMatch):
            reverse('idp:oidc:client_registration')  # DCR route is not mounted
        self.assertEqual(self.client.post('/identity/o/api/device/code', {}).status_code, 404)
        self.assertEqual(self.client.get('/identity/o/device').status_code, 404)


class FlowTests(OIDCTestBase):
    def test_code_flow_tokens_claims_and_userinfo(self):
        tokens = self.full_flow()
        keys = self.client.get('/.well-known/jwks.json').json()['keys']
        key = jwt.PyJWK(keys[0]).key

        header = jwt.get_unverified_header(tokens['access_token'])
        self.assertEqual(header['alg'], 'RS256')
        access = jwt.decode(tokens['access_token'], key, algorithms=['RS256'], options={'verify_aud': False})
        self.assertEqual(access['sub'], str(self.user.sub))
        self.assertEqual(access['exp'] - access['iat'], 900)
        self.assertEqual(tokens['expires_in'], 900)

        idt = jwt.decode(tokens['id_token'], key, algorithms=['RS256'], audience='confidential-app')
        self.assertEqual(idt['exp'] - idt['iat'], 300)
        self.assertEqual(idt['sub'], str(self.user.sub))
        self.assertEqual(idt['email'], self.user.email)
        self.assertTrue(idt['email_verified'])
        self.assertEqual(idt['name'], 'Erika M.')
        self.assertEqual(idt['given_name'], 'Erika')
        self.assertEqual(idt['family_name'], 'Muster')
        self.assertEqual(idt['groups'], ['Admins', 'Trainer'])
        self.assertEqual(idt['roles'], [])

        info = self.client.get(
            '/identity/o/api/userinfo', headers={'Authorization': f'Bearer {tokens["access_token"]}'}
        ).json()
        self.assertEqual(info['sub'], str(self.user.sub))
        self.assertEqual(info['groups'], ['Admins', 'Trainer'])
        self.assertEqual(info['roles'], [])

    def test_claims_scoped(self):
        verifier, challenge = pkce_pair()
        response = self.authorize(challenge=challenge, scope='openid email')
        code = parse_qs(urlparse(response['Location']).query)['code'][0]
        tokens = self.token(
            grant_type='authorization_code', code=code, redirect_uri=REDIRECT, code_verifier=verifier
        ).json()
        idt = jwt.decode(tokens['id_token'], options={'verify_signature': False})
        self.assertIn('email', idt)
        self.assertNotIn('groups', idt)
        self.assertNotIn('name', idt)

    def test_code_single_use_and_wrong_verifier(self):
        code, verifier = self.get_code()
        bad = self.token(
            grant_type='authorization_code', code=code, redirect_uri=REDIRECT, code_verifier='x' * 50
        )
        self.assertEqual(bad.status_code, 400)
        ok = self.token(
            grant_type='authorization_code', code=code, redirect_uri=REDIRECT, code_verifier=verifier
        )
        self.assertIn(ok.status_code, (200, 400))  # a failed attempt may burn the code
        again = self.token(
            grant_type='authorization_code', code=code, redirect_uri=REDIRECT, code_verifier=verifier
        )
        self.assertEqual(again.status_code, 400)

    def test_refresh_rotation(self):
        tokens = self.full_flow()
        refreshed = self.token(grant_type='refresh_token', refresh_token=tokens['refresh_token'])
        self.assertEqual(refreshed.status_code, 200, refreshed.content)
        self.assertNotEqual(refreshed.json()['refresh_token'], tokens['refresh_token'])
        # within the grace window the old token returns the same pair (Issue #24)
        again = self.token(grant_type='refresh_token', refresh_token=tokens['refresh_token'])
        self.assertEqual(again.json(), refreshed.json())

    def test_revocation(self):
        tokens = self.full_flow()
        response = self.client.post(
            '/identity/o/api/revoke',
            {
                'token': tokens['refresh_token'],
                'token_type_hint': 'refresh_token',
                'client_id': 'confidential-app',
                'client_secret': SECRET,
            },
        )
        self.assertEqual(response.status_code, 200)
        after = self.token(grant_type='refresh_token', refresh_token=tokens['refresh_token'])
        self.assertEqual(after.status_code, 400)

    def test_introspection_confidential_only(self):
        tokens = self.full_flow()
        ok = self.client.post(
            '/identity/o/api/introspect',
            {'token': tokens['access_token'], 'client_id': 'confidential-app', 'client_secret': SECRET},
        )
        self.assertTrue(ok.json().get('active'))
        anonymous = self.client.post('/identity/o/api/introspect', {'token': tokens['access_token']})
        self.assertIn(anonymous.status_code, (400, 401))
        self.assertFalse(anonymous.json().get('active', False))


class PkceAndGrantPolicyTests(OIDCTestBase):
    def test_missing_pkce_rejected_for_confidential_and_public(self):
        public = self.make_client('public')
        for client_id in ('confidential-app', public.id):
            response = self.authorize(client_id)
            self.assertEqual(response.status_code, 400, client_id)
            self.assertIn('idp.css', response.content.decode())  # HTML error page, no redirect

    def test_plain_rejected(self):
        _, challenge = pkce_pair()
        response = self.authorize(challenge=challenge, method='plain')
        self.assertEqual(response.status_code, 400)

    def test_public_client_with_s256_works(self):
        self.make_client('public')
        _, challenge = pkce_pair()
        self.assertEqual(self.authorize('public-app', challenge).status_code, 302)

    def test_implicit_and_hybrid_rejected(self):
        _, challenge = pkce_pair()
        for rt in ('token', 'id_token', 'code id_token', 'code token'):
            response = self.authorize(challenge=challenge, response_type=rt)
            self.assertEqual(response.status_code, 400, rt)
            self.assertIn('idp.css', response.content.decode())

    def test_password_and_client_credentials_grants_rejected(self):
        for grant in ('password', 'client_credentials'):
            response = self.token(grant_type=grant, username='a', password='b')
            self.assertEqual(response.status_code, 400, grant)
            self.assertEqual(response.json()['error'], 'unsupported_grant_type')

    def test_inactive_user_denied(self):
        self.user.is_active = False
        self.user.save()
        _, challenge = pkce_pair()
        response = self.authorize(challenge=challenge)
        self.assertNotIn('code=', response.get('Location', ''))

    def test_unknown_redirect_uri_not_followed(self):
        _, challenge = pkce_pair()
        response = self.authorize(challenge=challenge, redirect_uri='https://evil.example/cb')
        self.assertNotEqual(response.status_code, 302)

    def test_anonymous_user_sent_to_spa_login(self):
        self.client.logout()
        _, challenge = pkce_pair()
        response = self.authorize(challenge=challenge)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith('/login?next='), response['Location'])


class KeyRotationAndCspTests(OIDCTestBase):
    @staticmethod
    def _key(issued_at, expires_at=None, not_before=None):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        pem = (
            rsa.generate_private_key(public_exponent=65537, key_size=2048)
            .private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            .decode()
        )
        key = {'pem': pem, 'issued_at': issued_at}
        if expires_at:
            key['expires_at'] = expires_at
        if not_before:
            key['not_before'] = not_before
        return key

    @staticmethod
    def _kid_of(key):
        from allauth.core.internal import jwkkit

        return jwkkit.load_jwk_from_pem(key['pem'])[0]['kid']

    def _kids(self):
        return {k['kid'] for k in self.client.get('/.well-known/jwks.json').json()['keys']}

    def test_rotation_new_key_signs_old_key_still_published_until_expiry(self):
        from datetime import timedelta

        from django.test import override_settings
        from django.utils import timezone

        now = timezone.now()
        old = self._key((now - timedelta(days=30)).isoformat(), (now + timedelta(days=1)).isoformat())
        new = self._key((now - timedelta(days=1)).isoformat())
        with override_settings(IDP_OIDC_PRIVATE_KEYS=[old, new]):
            self.assertEqual(len(self._kids()), 2)
            kid = jwt.get_unverified_header(self.full_flow()['access_token'])['kid']
            self.assertEqual(kid, self._kid_of(new))  # most recently issued key signs
        expired = self._key((now - timedelta(days=60)).isoformat(), (now - timedelta(days=1)).isoformat())
        with override_settings(IDP_OIDC_PRIVATE_KEYS=[expired, new]):
            self.assertEqual(len(self._kids()), 1)  # expired key no longer published
        future = self._key((now + timedelta(days=1)).isoformat(), not_before=(now + timedelta(days=1)).isoformat())
        with override_settings(IDP_OIDC_PRIVATE_KEYS=[new, future]):
            kid_now = jwt.get_unverified_header(self.full_flow()['access_token'])['kid']
            self.assertEqual(kid_now, self._kid_of(new))  # not-yet-active key never signs
            self.assertEqual(len(self._kids()), 2)  # future key pre-published for rollover

    def test_form_action_allows_validated_redirect_origin(self):
        self.client_obj.skip_consent = False
        self.client_obj.save()
        verifier, challenge = pkce_pair()
        page = self.authorize(challenge=challenge)
        self.assertEqual(page.status_code, 200)  # consent page
        # Chromium prüft den Redirect nach dem Form-POST gegen die CSP der Consent-Seite selbst
        self.assertIn('https://app.example.com', page.headers['Content-Security-Policy'])
        form = page.context['form']
        response = self.client.post(
            AUTHORIZE + '?' + page.wsgi_request.META['QUERY_STRING'],
            {'request': form.initial.get('request') or form['request'].value(), 'scopes': form['scopes'].value() or [], 'action': 'grant'},
        )
        self.assertEqual(response.status_code, 302, response.content)
        self.assertIn('form-action', response.headers['Content-Security-Policy'])
        self.assertIn('https://app.example.com', response.headers['Content-Security-Policy'])


class RememberedConsentTests(OIDCTestBase):
    def _grant(self, challenge, **extra):
        page = self.authorize(challenge=challenge, **extra)
        self.assertEqual(page.status_code, 200)
        form = page.context['form']
        return self.client.post(
            AUTHORIZE + '?' + page.wsgi_request.META['QUERY_STRING'],
            {'request': form.initial.get('request') or form['request'].value(), 'scopes': form['scopes'].value() or [], 'action': 'grant'},
        )

    def setUp(self):
        super().setUp()
        self.client_obj.skip_consent = False
        self.client_obj.save()

    def test_consent_only_asked_once(self):
        _, challenge = pkce_pair()
        self.assertEqual(self._grant(challenge).status_code, 302)
        self.assertTrue(ConsentGrant.objects.filter(user=self.user, client=self.client_obj).exists())
        second = self.authorize(challenge=challenge)  # no consent screen anymore
        self.assertEqual(second.status_code, 302)
        self.assertTrue(second['Location'].startswith(REDIRECT))
        self.assertIn('code=', second['Location'])

    def test_prompt_consent_forces_screen(self):
        _, challenge = pkce_pair()
        self._grant(challenge)
        self.assertEqual(self.authorize(challenge=challenge, prompt='consent').status_code, 200)

    def test_more_scopes_ask_again(self):
        _, challenge = pkce_pair()
        self._grant(challenge, scope='openid')
        self.assertEqual(self.authorize(challenge=challenge, scope='openid').status_code, 302)
        self.assertEqual(self.authorize(challenge=challenge, scope='openid email').status_code, 200)

    def test_revoking_grant_asks_again(self):
        _, challenge = pkce_pair()
        self._grant(challenge)
        self.assertEqual(self.client.delete(f'/api/me/grants/{self.client_obj.pk}').status_code, 200)
        self.assertEqual(self.authorize(challenge=challenge).status_code, 200)

    def test_other_user_still_asked(self):
        _, challenge = pkce_pair()
        self._grant(challenge)
        other = mfa_user('b', 'other@example.com')
        self.client.logout()
        fresh_login(self.client, other)
        self.assertEqual(self.authorize(challenge=challenge).status_code, 200)


class ConsentScopesTests(OIDCTestBase):
    """Per-app consent switch, required scopes (issue #26) and access_denied."""

    def setUp(self):
        super().setUp()
        self.client_obj.skip_consent = False
        self.client_obj.save()
        from apps_registry.models import ClientProfile

        self.profile = ClientProfile.objects.create(
            client=self.client_obj, display_name='App', required_scopes=['email', 'roles']
        )

    def _post(self, page, scopes, action='grant'):
        form = page.context['form']
        return self.client.post(
            AUTHORIZE + '?' + page.wsgi_request.META['QUERY_STRING'],
            {'request': form['request'].value(), 'scopes': scopes, 'action': action},
        )

    def _granted(self, response):
        from urllib.parse import parse_qs, urlparse

        code = parse_qs(urlparse(response['Location']).query)['code'][0]
        verifier = self._verifier
        tokens = self.token(grant_type='authorization_code', code=code, redirect_uri=REDIRECT, code_verifier=verifier)
        return set(tokens.json()['scope'].split())

    def _page(self):
        self._verifier, challenge = pkce_pair()
        page = self.authorize(challenge=challenge)
        self.assertEqual(page.status_code, 200)
        return page

    def test_required_scopes_rendered_locked(self):
        html = self._page().content.decode()
        for scope in ('openid', 'email', 'roles'):
            self.assertRegex(html, rf'value="{scope}"[^>]*disabled|disabled[^>]*value="{scope}"')
        self.assertNotRegex(html, r'value="groups"[^>]*disabled|disabled[^>]*value="groups"')
        self.assertIn('(erforderlich)', html)  # test locale is de

    def test_required_scopes_granted_even_when_post_omits_them(self):
        response = self._post(self._page(), ['profile'])  # tampered: required scopes missing
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self._granted(response), {'openid', 'email', 'roles', 'profile'}
        )

    def test_optional_scopes_can_be_deselected(self):
        response = self._post(self._page(), [])
        self.assertEqual(self._granted(response), {'openid', 'email', 'roles'})

    def test_required_scope_not_requested_is_not_added(self):
        self._verifier, challenge = pkce_pair()
        page = self.authorize(challenge=challenge, scope='openid profile')
        response = self._post(page, ['profile'])
        self.assertEqual(self._granted(response), {'openid', 'profile'})

    def test_consent_off_skips_screen_and_does_not_remember(self):
        self.client_obj.skip_consent = True
        self.client_obj.save()
        _, challenge = pkce_pair()
        self.assertEqual(self.authorize(challenge=challenge).status_code, 302)
        self.assertFalse(ConsentGrant.objects.exists())  # never approved explicitly
        self.client_obj.skip_consent = False  # switched back on → the user is asked
        self.client_obj.save()
        self.assertEqual(self.authorize(challenge=challenge).status_code, 200)

    def test_cancel_returns_access_denied_with_state(self):
        from urllib.parse import parse_qs, urlparse

        response = self._post(self._page(), ['email'], action='cancel')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith(REDIRECT))
        qs = parse_qs(urlparse(response['Location']).query)
        self.assertEqual(qs['error'], ['access_denied'])
        self.assertEqual(qs['state'], ['xyz'])
        self.assertNotIn('code', qs)


class LogoutTests(OIDCTestBase):
    def test_logout_page_csp_only_allows_registered_post_logout_origin(self):
        force_login(self.client, self.user)
        bad = self.client.get('/identity/o/logout', {'post_logout_redirect_uri': 'https://evil.example/'})
        self.assertNotIn('evil.example', bad.headers.get('Content-Security-Policy', ''))

    def test_rp_initiated_logout_rejects_unregistered_redirect(self):
        response = self.client.get(
            '/identity/o/logout', {'client_id': 'confidential-app', 'post_logout_redirect_uri': 'https://evil.example/'}
        )
        self.assertNotEqual(response.status_code, 302)

    def test_rp_initiated_logout_registered_redirect(self):
        tokens = self.full_flow()
        params = {
            'client_id': 'confidential-app',
            'id_token_hint': tokens['id_token'],
            'post_logout_redirect_uri': 'https://app.example.com/bye',
            'state': 's1',
        }
        page = self.client.get('/identity/o/logout', params)
        self.assertEqual(page.status_code, 200)  # asks the user (OP logout confirmation)
        response = self.client.post('/identity/o/logout', {**params, 'action': 'logout', 'csrfmiddlewaretoken': page.context['csrf_token']})
        self.assertEqual(response.status_code, 302, response.content)
        self.assertEqual(response['Location'], 'https://app.example.com/bye?state=s1')
        self.assertFalse(
            Token.objects.filter(user=self.user, type=Token.Type.REFRESH_TOKEN).exists()
        )


class HandoverPagesTests(OIDCTestBase):
    """Issue #12: Chepri-styled consent / logout / error pages and client branding."""

    def make_consent_client(self):
        self.client_obj.skip_consent = False
        self.client_obj.save()

    def test_consent_page_shows_app_and_is_styled(self):
        self.make_consent_client()
        _, challenge = pkce_pair()
        response = self.authorize(challenge=challenge)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('idp.css', html)
        self.assertIn('confidential', html)  # client name
        self.assertIn('value="grant"', html)
        self.assertIn('csrfmiddlewaretoken', html)

    def test_consent_german_and_english(self):
        self.make_consent_client()
        _, challenge = pkce_pair()
        de = self.client.get(
            AUTHORIZE,
            {'client_id': 'confidential-app', 'response_type': 'code', 'redirect_uri': REDIRECT,
             'scope': 'openid', 'code_challenge': challenge, 'code_challenge_method': 'S256'},
            headers={'Accept-Language': 'de'},
        )
        self.assertIn('Zugriff erlauben', de.content.decode())
        en = self.client.get(
            AUTHORIZE,
            {'client_id': 'confidential-app', 'response_type': 'code', 'redirect_uri': REDIRECT,
             'scope': 'openid', 'code_challenge': challenge, 'code_challenge_method': 'S256'},
            headers={'Accept-Language': 'en'},
        )
        self.assertIn('Authorize', en.content.decode())
        self.assertNotIn('Zugriff erlauben', en.content.decode())

    def test_consent_shows_app_logo(self):
        from apps_registry.models import ClientProfile

        self.make_consent_client()
        profile = ClientProfile.objects.create(client=self.client_obj, display_name='Trainings-App')
        profile.logo.name = 'app-logos/x.webp'
        profile.save()
        _, challenge = pkce_pair()
        html = self.authorize(challenge=challenge).content.decode()
        self.assertIn('Trainings-App', html)
        self.assertIn('/api/apps/confidential-app/logo', html)

    def test_access_denied_page_for_group_restriction(self):
        from apps_registry.models import ClientProfile

        profile = ClientProfile.objects.create(client=self.client_obj, display_name='Intern')
        profile.restrict_to_groups.add(Group.objects.create(name='Nur-Andere'))
        _, challenge = pkce_pair()
        response = self.authorize(challenge=challenge, state='<script>alert(1)</script>')
        self.assertEqual(response.status_code, 403)
        html = response.content.decode()
        self.assertIn('idp.css', html)
        self.assertIn('Intern', html)
        self.assertNotIn('<script>alert', html)
        self.assertNotIn('code=', response.get('Location', ''))

    def test_missing_pkce_renders_page_without_reflection(self):
        response = self.authorize(client_id='<b>x</b>')
        self.assertEqual(response.status_code, 400)
        html = response.content.decode()
        self.assertNotIn('<b>x</b>', html)
        self.assertIn('idp.css', html)

    def test_unknown_client_and_bad_redirect_show_error_page(self):
        _, challenge = pkce_pair()
        for params, status in (
            ({'client_id': 'nope'}, 400),
            ({'redirect_uri': 'https://evil.example/cb?x=<i>'}, 400),
        ):
            response = self.authorize(challenge=challenge, **params)
            self.assertNotEqual(response.status_code, 302)
            html = response.content.decode()
            self.assertIn('idp.css', html)
            self.assertNotIn('evil.example', html)
            self.assertNotIn('<i>', html)

    def test_logged_in_user_skips_login_and_prompt_login_demands_it(self):
        response = self.authorize(challenge=pkce_pair()[1])
        self.assertTrue(response['Location'].startswith(REDIRECT))  # no login prompt
        response = self.authorize(challenge=pkce_pair()[1], prompt='login')
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('code=', response['Location'])
        self.assertTrue(response['Location'].startswith('/login?next='), response['Location'])
        self.assertNotIn('prompt', response['Location'])  # not looping
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)  # re-auth required
        # anonymous + prompt=login must not crash either
        response = self.authorize(challenge=pkce_pair()[1], prompt='login')
        self.assertTrue(response['Location'].startswith('/login?next='))

    def test_prompt_login_with_unregistered_redirect_does_not_log_out(self):
        response = self.authorize(
            challenge=pkce_pair()[1], prompt='login', redirect_uri='https://evil.example/cb'
        )
        self.assertNotEqual(response.status_code, 302)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)

    def test_logout_page_both_choices(self):
        tokens = self.full_flow()
        params = {
            'client_id': 'confidential-app',
            'id_token_hint': tokens['id_token'],
            'post_logout_redirect_uri': 'https://app.example.com/bye',
        }
        page = self.client.get('/identity/o/logout', params)
        html = page.content.decode()
        self.assertIn('value="stay"', html)
        self.assertIn('value="logout"', html)
        self.assertIn('confidential', html)
        csrf = page.context['csrf_token']
        stay = self.client.post(
            '/identity/o/logout', {**params, 'action': 'stay', 'csrfmiddlewaretoken': csrf}
        )
        self.assertEqual(stay.status_code, 302)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)  # still signed in at Chepri

    def test_logout_unregistered_redirect_renders_error_page(self):
        response = self.client.get(
            '/identity/o/logout',
            {'client_id': 'confidential-app', 'post_logout_redirect_uri': 'https://evil.example/'},
        )
        self.assertNotEqual(response.status_code, 302)
        self.assertNotIn('evil.example', response.content.decode())


class ClientInfoTests(OIDCTestBase):
    URL = '/api/oidc/client-info'

    def test_public_info_for_registered_redirect(self):
        self.client.logout()
        response = self.client.get(
            self.URL, {'client_id': 'confidential-app', 'redirect_uri': REDIRECT}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['display_name'], 'confidential')
        self.assertIsNone(response.json()['logo_url'])

    def test_unregistered_redirect_and_unknown_client_look_identical(self):
        self.client.logout()
        a = self.client.get(self.URL, {'client_id': 'confidential-app', 'redirect_uri': 'https://evil.example/'})
        b = self.client.get(self.URL, {'client_id': 'nope', 'redirect_uri': REDIRECT})
        self.assertEqual((a.status_code, b.status_code), (404, 404))
        self.assertEqual(a.content, b.content)


class AuditTests(OIDCTestBase):
    """Issue #16: OIDC events land in the audit log (no tokens/codes in it)."""

    def test_grant_revoke_and_refresh_denied_are_audited(self):
        from audit.models import AuditEvent

        T = AuditEvent.Type
        tokens = self.full_flow()
        granted = AuditEvent.objects.get(event_type=T.OIDC_AUTHORIZATION_GRANTED)
        self.assertEqual(granted.subject_user, self.user)
        self.assertEqual(granted.client_id, 'confidential-app')

        self.client.post(
            '/identity/o/api/revoke',
            {
                'token': tokens['refresh_token'],
                'token_type_hint': 'refresh_token',
                'client_id': 'confidential-app',
                'client_secret': SECRET,
            },
        )
        revoked = AuditEvent.objects.get(event_type=T.OIDC_TOKEN_REVOKED)
        self.assertEqual(revoked.subject_user, self.user)

        tokens = self.full_flow()
        self.user.is_active = False
        self.user.save()
        self.token(grant_type='refresh_token', refresh_token=tokens['refresh_token'])
        denied = AuditEvent.objects.get(event_type=T.OIDC_TOKEN_REFRESH_DENIED)
        self.assertEqual(denied.subject_user, self.user)

        blob = json.dumps(list(AuditEvent.objects.values('data', 'user_agent')))
        for secret in (tokens['refresh_token'], tokens['access_token'], SECRET):
            self.assertNotIn(secret, blob)


class RefreshGraceAndAtJwtTests(OIDCTestBase):
    """Issue #24: refresh grace window, reuse detection (family revoke), typ: at+jwt."""

    def refresh(self, rt, **extra):
        return self.token(grant_type='refresh_token', refresh_token=rt, **extra)

    def test_access_token_has_at_jwt_header_and_still_works(self):
        tokens = self.full_flow()
        self.assertEqual(jwt.get_unverified_header(tokens['access_token'])['typ'], 'at+jwt')
        info = self.client.get(
            '/identity/o/api/userinfo', headers={'Authorization': f'Bearer {tokens["access_token"]}'}
        )
        self.assertEqual(info.status_code, 200)
        introspect = self.client.post(
            '/identity/o/api/introspect',
            {'token': tokens['access_token'], 'client_id': 'confidential-app', 'client_secret': SECRET},
        )
        self.assertTrue(introspect.json().get('active'))
        refreshed = self.refresh(tokens['refresh_token']).json()
        self.assertEqual(jwt.get_unverified_header(refreshed['access_token'])['typ'], 'at+jwt')

    def test_replay_within_grace_returns_identical_pair(self):
        tokens = self.full_flow()
        first = self.refresh(tokens['refresh_token']).json()
        again = self.refresh(tokens['refresh_token'])
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json(), first)
        # the successor still works afterwards
        self.assertEqual(self.refresh(first['refresh_token']).status_code, 200)

    def test_replay_needs_client_authentication(self):
        tokens = self.full_flow()
        self.refresh(tokens['refresh_token'])
        bad = self.refresh(tokens['refresh_token'], client_secret='wrong')
        self.assertEqual(bad.status_code, 401)
        self.assertTrue(Token.objects.filter(type=Token.Type.REFRESH_TOKEN).exists())  # no revocation

    def test_reuse_after_grace_revokes_family(self):
        from audit.models import AuditEvent
        from oidc.models import RotatedRefreshToken

        tokens = self.full_flow()
        second = self.refresh(tokens['refresh_token']).json()
        RotatedRefreshToken.objects.update(rotated_at=timezone.now() - timedelta(seconds=120))
        reuse = self.refresh(tokens['refresh_token'])
        self.assertEqual(reuse.status_code, 400)
        self.assertEqual(reuse.json()['error'], 'invalid_grant')
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        self.assertEqual(self.refresh(second['refresh_token']).status_code, 400)
        event = AuditEvent.objects.get(event_type=AuditEvent.Type.OIDC_TOKEN_REUSE_DETECTED)
        self.assertEqual(event.subject_user, self.user)

    def test_replay_after_revocation_is_denied(self):
        tokens = self.full_flow()
        self.refresh(tokens['refresh_token'])
        Token.objects.filter(user=self.user).delete()
        self.assertEqual(self.refresh(tokens['refresh_token']).status_code, 400)

    def test_prune_empties_old_responses_and_deletes_expired_rows(self):
        from oidc.models import RotatedRefreshToken
        from oidc.token_hardening import prune

        tokens = self.full_flow()
        self.refresh(tokens['refresh_token'])
        RotatedRefreshToken.objects.update(rotated_at=timezone.now() - timedelta(seconds=60))
        prune()
        self.assertEqual(RotatedRefreshToken.objects.get().response, '')
        RotatedRefreshToken.objects.update(rotated_at=timezone.now() - timedelta(days=31))
        prune()
        self.assertFalse(RotatedRefreshToken.objects.exists())


class HeadAndMethodPolicyTests(OIDCTestBase):
    """Issue #27: policy must not depend on the HTTP method."""

    def restrict(self):
        from apps_registry.models import ClientProfile

        profile = ClientProfile.objects.create(client=self.client_obj, display_name='Intern')
        profile.restrict_to_groups.add(Group.objects.create(name='Nur-Andere'))

    def head(self, challenge=None, **extra):
        params = {
            'client_id': 'confidential-app',
            'response_type': 'code',
            'redirect_uri': REDIRECT,
            'scope': 'openid profile',
            'state': 'xyz',
            **extra,
        }
        if challenge:
            params['code_challenge'] = challenge
            params['code_challenge_method'] = 'S256'
        return self.client.head(AUTHORIZE, params)

    def test_head_group_restriction_skip_consent(self):
        self.restrict()
        _, challenge = pkce_pair()
        response = self.head(challenge)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('code=', response.get('Location', ''))

    def test_head_group_restriction_remembered_consent(self):
        self.client_obj.skip_consent = False
        self.client_obj.save()
        ConsentGrant.objects.create(user=self.user, client=self.client_obj, scopes='openid profile')
        self.restrict()
        _, challenge = pkce_pair()
        response = self.head(challenge)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('code=', response.get('Location', ''))

    def test_head_requires_pkce_and_code_response_type(self):
        _, challenge = pkce_pair()
        self.assertEqual(self.head().status_code, 400)
        self.assertEqual(self.head(challenge, response_type='token').status_code, 400)

    def test_head_prompt_login_is_policy_redirect(self):
        _, challenge = pkce_pair()
        response = self.head(challenge, prompt='login')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith('/login?next='))

    def test_head_never_issues_a_code(self):
        _, challenge = pkce_pair()
        response = self.head(challenge)
        self.assertEqual(response.status_code, 405)  # the view only serves GET/POST
        self.assertNotIn('code=', response.get('Location', ''))

    def test_unknown_methods_rejected(self):
        _, challenge = pkce_pair()
        for method in ('put', 'delete', 'patch'):
            response = getattr(self.client, method)(
                AUTHORIZE + f'?client_id=confidential-app&response_type=code&code_challenge={challenge}'
            )
            self.assertEqual(response.status_code, 405, method)

    def test_view_enforces_policy_without_middleware(self):
        from django.test import RequestFactory

        from oidc.views import authorization

        self.restrict()
        _, challenge = pkce_pair()
        request = RequestFactory().get(
            AUTHORIZE,
            {
                'client_id': 'confidential-app',
                'response_type': 'code',
                'redirect_uri': REDIRECT,
                'scope': 'openid',
                'code_challenge': challenge,
                'code_challenge_method': 'S256',
            },
        )
        request.user = self.user
        request.session = {SECOND_FACTOR_SESSION_KEY: True}
        self.assertEqual(authorization(request).status_code, 403)
        head = RequestFactory().put(AUTHORIZE)
        head.user = self.user
        self.assertEqual(authorization(head).status_code, 405)

    def test_consent_post_rechecks_access(self):
        self.client_obj.skip_consent = False
        self.client_obj.save()
        _, challenge = pkce_pair()
        page = self.authorize(challenge=challenge)
        self.assertEqual(page.status_code, 200)
        form = page.context['form']
        self.restrict()  # access removed after the consent page was rendered
        response = self.client.post(
            AUTHORIZE + '?' + page.wsgi_request.META['QUERY_STRING'],
            {'request': form['request'].value(), 'scopes': ['openid'], 'action': 'grant'},
        )
        self.assertNotIn('code=', response.get('Location', ''))
        self.assertFalse(ConsentGrant.objects.filter(user=self.user).exists())

    def test_code_exchange_rechecks_access(self):
        code, verifier = self.get_code()
        self.restrict()  # user loses access between authorize and token exchange
        response = self.token(
            grant_type='authorization_code', code=code, redirect_uri=REDIRECT, code_verifier=verifier
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'invalid_grant')


class AuthorizeViewProofTests(OIDCTestBase):
    """Issue #29: ChepriAuthorizationView checks the 2nd-factor proof itself (without middleware)."""

    def _no_hardening(self):
        from django.conf import settings
        from django.test import override_settings

        middleware = [
            m
            for m in settings.MIDDLEWARE
            if m
            not in (
                'backend.middleware.OIDCAuthorizeHardeningMiddleware',
                'backend.middleware.SecondFactorProofMiddleware',
            )
        ]
        return override_settings(MIDDLEWARE=middleware)

    def _authorize(self):
        _, challenge = pkce_pair()
        return self.client.get(
            AUTHORIZE,
            {
                'client_id': 'confidential-app',
                'response_type': 'code',
                'redirect_uri': REDIRECT,
                'scope': 'openid profile',
                'state': 'xyz',
                'code_challenge': challenge,
                'code_challenge_method': 'S256',
            },
        )

    def test_view_rejects_session_without_proof(self):
        self.client.logout()
        self.client.force_login(self.user)  # authenticated, but no chepri_2fa_passed
        with self._no_hardening():
            r = self._authorize()
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/login?next='))
        self.assertNotIn('code=', r['Location'])

    def test_view_issues_code_with_proof(self):
        with self._no_hardening():
            r = self._authorize()
        self.assertEqual(r.status_code, 302)
        self.assertIn('code=', r['Location'])


class SignupFromAppTests(OIDCTestBase):
    """Issue #40: a user coming from an app can sign up and returns to the authorize request."""

    def setUp(self):
        super().setUp()
        self.client.logout()

    def next_of(self, response):
        self.assertEqual(response.status_code, 302, response.content)
        location = urlparse(response['Location'])
        self.assertEqual(location.path, '/login')
        return parse_qs(location.query)['next'][0]

    def test_login_hint_is_kept_in_next(self):
        nxt = self.next_of(self.authorize(challenge=pkce_pair()[1], login_hint='new@x.de'))
        self.assertTrue(nxt.startswith(AUTHORIZE))
        self.assertEqual(parse_qs(urlparse(nxt).query)['login_hint'], ['new@x.de'])

    def test_login_hint_survives_prompt_login(self):
        nxt = self.next_of(
            self.authorize(challenge=pkce_pair()[1], login_hint='new@x.de', prompt='login')
        )
        query = parse_qs(urlparse(nxt).query)
        self.assertEqual(query['login_hint'], ['new@x.de'])
        self.assertNotIn('prompt', query)

    def test_fresh_signup_returns_to_authorize_with_code(self):
        verifier, challenge = pkce_pair()
        nxt = self.next_of(self.authorize(challenge=challenge, login_hint='new@x.de'))
        api = '/api/_allauth/browser/v1'
        with override_settings(ALLOW_REGISTRATION=True):
            body = {'email': 'new@x.de', 'password': 'a-very-long-passphrase-42', **protection_fields()}
            r = self.client.post(f'{api}/auth/signup', json.dumps(body), content_type='application/json')
            self.assertEqual(r.status_code, 401, r.content)
        code = re.search(r'\b([A-Z0-9]{4}-[A-Z0-9]{4})\b', mail.outbox[-1].body).group(1)
        r = self.client.post(
            f'{api}/auth/email/verify', json.dumps({'key': code}), content_type='application/json'
        )
        self.assertEqual(r.status_code, 200, r.content)
        # The SPA now follows `next` (full page load): the authorize request completes.
        response = self.client.get(nxt)
        self.assertEqual(response.status_code, 302, response.content)
        self.assertTrue(response['Location'].startswith(REDIRECT), response['Location'])
        code = parse_qs(urlparse(response['Location']).query)['code'][0]
        token = self.token(
            grant_type='authorization_code', code=code, redirect_uri=REDIRECT, code_verifier=verifier
        )
        self.assertEqual(token.status_code, 200, token.content)
