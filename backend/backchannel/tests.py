import socket
from datetime import timedelta
from unittest import mock

import jwt
from django.contrib.auth.models import Group
from django.test import Client as HttpClient
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.testing import fresh_login, mfa_user
from user_management.tests import reauthenticate
from allauth.usersessions.models import UserSession
from apps_registry.models import ADMIN_GROUP, ClientProfile
from audit.models import AuditEvent
from oidc import tests as oidc_tests

from . import delivery, service
from .models import ClientSession, LogoutDelivery
from .tokens import EVENT

URI = 'https://app.example.com/backchannel-logout'
T = AuditEvent.Type


class MockRP:
    """Records what Chepri POSTs to the app's back-channel logout URI."""

    def __init__(self, status=200, error=None):
        self.calls, self.status, self.error = [], status, error

    def __call__(self, url, token):
        self.calls.append((url, token))
        if self.error:
            raise delivery.DeliveryError(self.error)
        return self.status


@override_settings(BACKCHANNEL_INLINE_WORKER=False, CHEPRI_ISSUER='https://chepri.example.com')
class BackchannelBase(oidc_tests.OIDCTestBase):
    def setUp(self):
        super().setUp()
        self.profile = ClientProfile.objects.create(
            client=self.client_obj, display_name='App', backchannel_logout_uri=URI
        )
        self.key = jwt.PyJWK(self.client.get('/.well-known/jwks.json').json()['keys'][0]).key

    def decode(self, token, aud='confidential-app'):
        return jwt.decode(token, self.key, algorithms=['RS256'], audience=aud)

    def deliver(self, rp=None):
        rp = rp or MockRP()
        with mock.patch('backchannel.service.post_logout_token', rp):
            service.process_due()
        return rp


class DiscoveryAndSidTests(BackchannelBase):
    def test_discovery_advertises_backchannel_logout(self):
        config = self.client.get('/.well-known/openid-configuration').json()
        self.assertIs(config['backchannel_logout_supported'], True)
        self.assertIs(config['backchannel_logout_session_supported'], True)

    def test_id_token_carries_sid_matching_the_recorded_session(self):
        tokens = self.full_flow()
        idt = self.decode(tokens['id_token'])
        row = ClientSession.objects.get(user=self.user, client=self.client_obj)
        self.assertEqual(idt['sid'], row.sid)
        # refresh keeps the same sid
        again = self.token(grant_type='refresh_token', refresh_token=tokens['refresh_token']).json()
        self.assertEqual(self.decode(again['id_token'])['sid'], row.sid)

    def test_session_key_and_code_are_not_stored_in_clear(self):
        code, _ = self.get_code()
        row = ClientSession.objects.latest('created_at')
        self.assertNotIn(self.client.session.session_key, (row.session_hash, row.code_hash))
        self.assertNotEqual(row.code_hash, code)


class LogoutTokenTests(BackchannelBase):
    def test_logout_sends_compliant_token_to_the_app(self):
        tokens = self.full_flow()
        sid = self.decode(tokens['id_token'])['sid']
        self.client.logout()  # Chepri logout
        self.assertEqual(LogoutDelivery.objects.filter(status='pending').count(), 1)
        rp = self.deliver()
        self.assertEqual(len(rp.calls), 1)
        url, raw = rp.calls[0]
        self.assertEqual(url, URI)
        self.assertEqual(jwt.get_unverified_header(raw)['typ'], 'logout+jwt')
        claims = self.decode(raw)
        self.assertEqual(claims['events'], {EVENT: {}})
        self.assertEqual(claims['sub'], str(self.user.sub))
        self.assertEqual(claims['sid'], sid)
        self.assertEqual(claims['aud'], 'confidential-app')
        self.assertTrue(claims['jti'])
        self.assertLess(claims['exp'] - claims['iat'], 300)
        self.assertNotIn('nonce', claims)
        self.assertEqual(claims['iss'], 'https://chepri.example.com')
        self.assertEqual(self.client.get('/.well-known/openid-configuration').json()['issuer'], claims['iss'])
        self.assertEqual(LogoutDelivery.objects.get().status, 'sent')
        self.assertTrue(AuditEvent.objects.filter(event_type=T.BACKCHANNEL_LOGOUT_SENT).exists())

    def test_each_token_has_a_fresh_jti(self):
        a = service.build_logout_token(client_id='confidential-app', sub='x')
        b = service.build_logout_token(client_id='confidential-app', sub='x')
        self.assertNotEqual(self.decode(a)['jti'], self.decode(b)['jti'])

    def test_request_is_not_blocked_by_delivery(self):
        self.full_flow()
        with mock.patch('backchannel.service.post_logout_token') as post:
            self.client.logout()
        post.assert_not_called()  # only queued; the worker delivers later
        self.assertEqual(LogoutDelivery.objects.count(), 1)

    def test_app_without_backchannel_uri_is_skipped(self):
        self.profile.backchannel_logout_uri = ''
        self.profile.save()
        self.full_flow()
        self.client.logout()
        self.assertEqual(LogoutDelivery.objects.count(), 0)

    def test_second_trigger_does_not_send_twice(self):
        self.full_flow()
        key = self.client.session.session_key
        UserSession.objects.get_or_create(
            session_key=key, defaults={'user': self.user, 'ip': '127.0.0.1', 'user_agent': 'UA'}
        )
        self.client.logout()
        service.notify_sessions([key], 'session_ended')
        self.assertEqual(LogoutDelivery.objects.count(), 1)


class TriggerTests(BackchannelBase):
    def setUp(self):
        super().setUp()
        self.second_obj = self.make_client('public')
        self.second_obj.id = 'second-app'
        # separate second client with its own URI
        from allauth.idp.oidc.models import Client

        self.second = Client.objects.get(pk='public-app')
        ClientProfile.objects.create(
            client=self.second, display_name='Second', backchannel_logout_uri='https://second.example.com/bc'
        )

    def _login_both(self):
        self.full_flow()
        verifier, challenge = oidc_tests.pkce_pair()
        r = self.authorize('public-app', challenge)
        self.assertEqual(r.status_code, 302, r.content)
        self.assertEqual(ClientSession.objects.filter(user=self.user).count(), 2)

    def test_grant_revoke_notifies_only_that_client(self):
        self._login_both()
        self.assertEqual(self.client.delete('/api/me/grants/confidential-app').status_code, 200)
        rp = self.deliver()
        self.assertEqual([c[0] for c in rp.calls], [URI])
        self.assertEqual(ClientSession.objects.filter(client=self.second).count(), 1)

    def test_token_endpoint_revocation_of_refresh_token_notifies(self):
        tokens = self.full_flow()
        r = self.client.post(
            '/identity/o/api/revoke',
            {'client_id': 'confidential-app', 'client_secret': oidc_tests.SECRET,
             'token': tokens['refresh_token'], 'token_type_hint': 'refresh_token'},
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.deliver().calls), 1)

    def test_access_token_revocation_does_not_log_the_user_out(self):
        tokens = self.full_flow()
        self.client.post(
            '/identity/o/api/revoke',
            {'client_id': 'confidential-app', 'client_secret': oidc_tests.SECRET,
             'token': tokens['access_token'], 'token_type_hint': 'access_token'},
        )
        self.assertEqual(LogoutDelivery.objects.count(), 0)

    def test_notify_user_reaches_all_apps_including_token_only_ones(self):
        self._login_both()
        ClientSession.objects.filter(client=self.second).delete()
        from allauth.idp.oidc.models import Token

        Token.objects.create(type=Token.Type.REFRESH_TOKEN, hash='h', client=self.second, user=self.user)
        service.notify_user(self.user, 'user_deactivated')
        rp = self.deliver()
        self.assertEqual({c[0] for c in rp.calls}, {URI, 'https://second.example.com/bc'})
        sub_only = [self.decode(t, 'public-app') for u, t in rp.calls if u != URI][0]
        self.assertNotIn('sid', sub_only)
        self.assertEqual(sub_only['sub'], str(self.user.sub))

    def test_session_revoked_by_admin_and_user_deactivation_and_mfa_reset(self):
        admin = mfa_user('adm', 'adm@x.de')
        admin.groups.add(Group.objects.get_or_create(name=ADMIN_GROUP)[0])
        for action, reason in (('deactivate', 'user_deactivated'), ('reset-mfa', 'mfa_reset')):
            victim = mfa_user(f'v{action}', f'v{action}@x.de')
            vclient = HttpClient()
            fresh_login(vclient, victim)
            _, challenge = oidc_tests.pkce_pair()
            r = vclient.get(
                oidc_tests.AUTHORIZE,
                {'client_id': 'confidential-app', 'response_type': 'code', 'redirect_uri': oidc_tests.REDIRECT,
                 'scope': 'openid', 'state': 's', 'code_challenge': challenge, 'code_challenge_method': 'S256'},
            )
            self.assertEqual(r.status_code, 302, r.content)
            fresh_login(self.client, admin)
            reauthenticate(self.client, admin)
            r = self.client.post(f'/api/users/{victim.sub}/{action}')
            self.assertEqual(r.status_code, 200, r.content)
            row = LogoutDelivery.objects.get(user_sub=victim.sub)
            self.assertEqual(row.reason, reason)
            self.assertTrue(row.sid)


class DeliveryRetryTests(BackchannelBase):
    def _queue(self, sid='abc'):
        return LogoutDelivery.objects.create(
            client=self.client_obj, user_sub=self.user.sub, sid=sid, reason='logout', issuer='https://chepri.example.com'
        )

    def test_server_error_is_retried_with_backoff_then_given_up(self):
        d = self._queue()
        for attempt in range(1, service.MAX_ATTEMPTS):
            LogoutDelivery.objects.filter(pk=d.pk).update(next_attempt_at=timezone.now())
            self.deliver(MockRP(status=503))
            d.refresh_from_db()
            self.assertEqual((d.status, d.attempts), ('pending', attempt))
            self.assertGreater(d.next_attempt_at, timezone.now() + timedelta(seconds=service.BACKOFF_SECONDS[attempt - 1] - 5))
        LogoutDelivery.objects.filter(pk=d.pk).update(next_attempt_at=timezone.now())
        self.deliver(MockRP(status=503))
        d.refresh_from_db()
        self.assertEqual((d.status, d.last_error), ('failed', 'http_503'))
        self.assertEqual(AuditEvent.objects.filter(event_type=T.BACKCHANNEL_LOGOUT_FAILED).count(), service.MAX_ATTEMPTS)

    def test_not_due_yet_is_not_sent(self):
        d = self._queue()
        LogoutDelivery.objects.filter(pk=d.pk).update(next_attempt_at=timezone.now() + timedelta(minutes=5))
        self.assertEqual(len(self.deliver().calls), 0)

    def test_client_error_is_final(self):
        d = self._queue()
        self.deliver(MockRP(status=400))
        d.refresh_from_db()
        self.assertEqual((d.status, d.last_error), ('failed', 'http_400'))

    def test_blocked_address_is_final_and_audited(self):
        d = self._queue()
        self.deliver(MockRP(error='blocked_address'))
        d.refresh_from_db()
        self.assertEqual(d.status, 'failed')
        ev = AuditEvent.objects.get(event_type=T.BACKCHANNEL_LOGOUT_FAILED)
        self.assertEqual(ev.data['error'], 'blocked_address')
        self.assertEqual(ev.client, self.client_obj)

    def test_timeout_is_retried(self):
        d = self._queue()
        self.deliver(MockRP(error='timeout'))
        d.refresh_from_db()
        self.assertEqual((d.status, d.attempts), ('pending', 1))

    def test_session_required_without_sid_is_not_sent(self):
        self.profile.backchannel_logout_session_required = True
        self.profile.save()
        d = self._queue(sid='')
        rp = self.deliver()
        d.refresh_from_db()
        self.assertEqual((len(rp.calls), d.status, d.last_error), (0, 'failed', 'sid_required'))

    def test_claimed_delivery_is_not_taken_twice(self):
        self._queue()
        first = self.deliver(MockRP(status=503))
        second = self.deliver()
        self.assertEqual((len(first.calls), len(second.calls)), (1, 0))


def _addr(*ips):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 443)) for ip in ips]


class SsrfTests(TestCase):
    def check(self, url, *ips, **settings_):
        with mock.patch('socket.getaddrinfo', return_value=_addr(*ips)):
            return delivery.resolve_checked(url)

    def test_public_address_allowed_and_pinned(self):
        host, ip, port, path = self.check(URI + '?a=1', '93.184.216.34')
        self.assertEqual((host, ip, port, path), ('app.example.com', '93.184.216.34', 443, '/backchannel-logout?a=1'))

    def test_private_loopback_linklocal_metadata_blocked(self):
        for ip in ('10.0.0.5', '192.168.1.1', '172.16.0.1', '127.0.0.1', '169.254.169.254', '100.64.0.1', '0.0.0.0'):
            with self.assertRaisesMessage(delivery.DeliveryError, 'blocked_address'):
                self.check(URI, ip)

    def test_one_private_record_among_public_ones_blocks(self):
        with self.assertRaisesMessage(delivery.DeliveryError, 'blocked_address'):
            self.check(URI, '93.184.216.34', '10.0.0.5')

    def test_ipv6_loopback_and_ula_blocked(self):
        with mock.patch('socket.getaddrinfo', return_value=[(socket.AF_INET6, 1, 6, '', ('::1', 443, 0, 0))]):
            with self.assertRaisesMessage(delivery.DeliveryError, 'blocked_address'):
                delivery.resolve_checked(URI)

    def test_http_and_credentials_rejected(self):
        for url, err in (('http://app.example.com/x', 'https_required'), ('https://u:p@app.example.com/x', 'invalid_url')):
            with self.assertRaisesMessage(delivery.DeliveryError, err):
                self.check(url, '93.184.216.34')

    @override_settings(BACKCHANNEL_ALLOW_PRIVATE_HOSTS=['app.example.com'])
    def test_explicit_env_allowlist_permits_internal_host(self):
        self.assertEqual(self.check(URI, '10.0.0.5')[1], '10.0.0.5')

    def test_dns_failure(self):
        with mock.patch('socket.getaddrinfo', side_effect=OSError):
            with self.assertRaisesMessage(delivery.DeliveryError, 'dns_failure'):
                delivery.resolve_checked(URI)

    def test_redirects_are_not_followed_and_proxies_ignored(self):
        response = mock.Mock(status_code=302)
        with mock.patch.object(delivery, 'resolve_checked', return_value=('app.example.com', '93.184.216.34', 443, '/x')):
            with mock.patch('requests.Session.post', return_value=response) as post:
                self.assertEqual(delivery.post_logout_token(URI, 'tok'), 302)
        kwargs = post.call_args.kwargs
        self.assertIs(kwargs['allow_redirects'], False)
        self.assertEqual(kwargs['timeout'], (delivery.CONNECT_TIMEOUT, delivery.READ_TIMEOUT))
        self.assertEqual(kwargs['data'], {'logout_token': 'tok'})
        self.assertEqual(post.call_args.args[0], 'https://93.184.216.34:443/x')  # connects to the checked IP


class AppApiTests(BackchannelBase):
    def test_session_required_flag_roundtrip(self):
        admin = mfa_user('adm', 'adm@x.de')
        admin.groups.add(Group.objects.get_or_create(name=ADMIN_GROUP)[0])
        fresh_login(self.client, admin)
        r = self.client.patch(
            '/api/apps/confidential-app', {'backchannel_logout_session_required': True}, content_type='application/json'
        )
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIs(r.json()['backchannel_logout_session_required'], True)
        r = self.client.patch(
            '/api/apps/confidential-app', {'backchannel_logout_uri': 'http://evil.example.com/x'}, content_type='application/json'
        )
        self.assertEqual(r.status_code, 400)


class ConsentSessionTests(BackchannelBase):
    """Issue #31: the consent POST carries no client_id, yet the app must get a sid."""

    def setUp(self):
        super().setUp()
        self.client_obj.skip_consent = False
        self.client_obj.save()

    def _consent_login(self, **post_extra):
        _, challenge = oidc_tests.pkce_pair()
        page = self.authorize(challenge=challenge)
        self.assertEqual(page.status_code, 200)
        form = page.context['form']
        # POST to the bare URL: neither query string nor body names the client
        return self.client.post(
            oidc_tests.AUTHORIZE,
            {'request': form.initial.get('request') or form['request'].value(),
             'scopes': form['scopes'].value() or [], 'action': 'grant', **post_extra},
        )

    def test_consent_post_records_session_and_logout_notifies_app(self):
        r = self._consent_login()
        self.assertEqual(r.status_code, 302, r.content)
        row = ClientSession.objects.get(user=self.user, client=self.client_obj)
        self.assertTrue(row.sid)
        self.client.logout()
        rp = self.deliver()
        self.assertEqual([c[0] for c in rp.calls], [URI])
        self.assertEqual(self.decode(rp.calls[0][1])['sid'], row.sid)

    def test_consent_audit_event_has_client(self):
        self._consent_login()
        event = AuditEvent.objects.get(event_type=T.OIDC_AUTHORIZATION_GRANTED)
        self.assertEqual(event.client_id, self.client_obj.pk)

    def test_body_client_id_is_ignored(self):
        self._consent_login(client_id='public-app')
        self.assertFalse(ClientSession.objects.filter(client_id='public-app').exists())
        self.assertTrue(ClientSession.objects.filter(client=self.client_obj).exists())


class ResponseModeTests(ConsentSessionTests):
    """Issue #31 (review): response_mode=fragment must neither bypass sid bookkeeping nor audit."""

    def test_authorize_get_rejects_fragment_response_mode(self):
        _, challenge = oidc_tests.pkce_pair()
        for mode in ('fragment', 'form_post'):
            r = self.authorize(challenge=challenge, response_mode=mode)
            self.assertEqual(r.status_code, 400, mode)
            self.assertNotIn('code=', r.get('Location', ''))
        self.assertFalse(ClientSession.objects.exists())

    def test_authorize_get_accepts_explicit_query_mode(self):
        _, challenge = oidc_tests.pkce_pair()
        self.client_obj.skip_consent = True
        self.client_obj.save()
        r = self.authorize(challenge=challenge, response_mode='query')
        self.assertEqual(r.status_code, 302)
        self.assertIn('code=', r['Location'])
        self.assertTrue(ClientSession.objects.filter(client=self.client_obj).exists())

    def test_consent_post_body_response_mode_is_ignored(self):
        r = self._consent_login(response_mode='fragment')
        self.assertEqual(r.status_code, 302, r.content)
        self.assertIn('?code=', r['Location'])
        self.assertNotIn('#', r['Location'])
        self.assertTrue(ClientSession.objects.filter(client=self.client_obj).exists())
        self.assertTrue(AuditEvent.objects.filter(event_type=T.OIDC_AUTHORIZATION_GRANTED).exists())

    def test_fragment_code_is_still_recorded_as_defense_in_depth(self):
        from backchannel.service import authorization_code_from

        self.assertEqual(authorization_code_from({'Location': 'https://a/cb#code=abc&state=x'}), 'abc')
        self.assertEqual(authorization_code_from({'Location': 'https://a/cb?code=abc&state=x'}), 'abc')
        self.assertEqual(authorization_code_from({'Location': 'https://a/cb?error=x'}), '')

    def test_discovery_publishes_query_only(self):
        r = self.client.get('/.well-known/openid-configuration')
        self.assertEqual(r.json()['response_modes_supported'], ['query'])
