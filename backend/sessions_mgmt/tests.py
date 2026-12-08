from allauth.idp.oidc.models import Token
from allauth.usersessions.models import UserSession
from django.contrib.auth.models import Group
from django.contrib.sessions.models import Session
from django.test import Client as HttpClient

from accounts.testing import force_login, fresh_login, mfa_user
from apps_registry.models import ADMIN_GROUP
from audit.models import AuditEvent
from oidc import tests as oidc_tests


class GrantTests(oidc_tests.OIDCTestBase):
    def setUp(self):
        super().setUp()
        self.other = mfa_user('o', 'o@x.de')

    def test_list_and_revoke_grant_then_refresh_invalid(self):
        tokens = self.full_flow()
        r = self.client.get('/api/me/grants')
        self.assertEqual(r.status_code, 200)
        self.assertEqual([g['client_id'] for g in r.json()], ['confidential-app'])
        self.assertEqual(self.client.delete('/api/me/grants/confidential-app').status_code, 200)
        self.assertEqual(self.client.get('/api/me/grants').json(), [])
        after = self.token(grant_type='refresh_token', refresh_token=tokens['refresh_token'])
        self.assertEqual(after.status_code, 400)
        self.assertEqual(after.json()['error'], 'invalid_grant')
        ev = AuditEvent.objects.get(event_type=AuditEvent.Type.OIDC_TOKEN_REVOKED)
        self.assertEqual(ev.subject_user, self.user)
        self.assertEqual(ev.data['via'], 'grant_revoke')

    def test_idor_own_grants_only(self):
        Token.objects.create(type='rt', hash='h', client=self.client_obj, user=self.other)
        self.assertEqual(self.client.get('/api/me/grants').json(), [])
        self.assertEqual(self.client.delete('/api/me/grants/confidential-app').status_code, 404)
        self.assertTrue(Token.objects.filter(user=self.other).exists())

    def test_admin_endpoints_forbidden_for_normal_user(self):
        base = f'/api/users/{self.other.sub}'
        for method, path in (
            ('get', '/sessions'),
            ('delete', '/sessions'),
            ('get', '/grants'),
            ('delete', '/grants/confidential-app'),
        ):
            self.assertEqual(getattr(self.client, method)(base + path).status_code, 403, path)


class AdminTests(oidc_tests.OIDCTestBase):
    def setUp(self):
        super().setUp()
        self.admin = mfa_user('adm', 'adm@x.de')
        self.admin.groups.add(Group.objects.get_or_create(name=ADMIN_GROUP)[0])
        self.victim = mfa_user('v', 'v@x.de')
        self.vclient = HttpClient()
        force_login(self.vclient, self.victim)
        self.key = self.vclient.session.session_key
        UserSession.objects.create(user=self.victim, ip='127.0.0.1', session_key=self.key, user_agent='UA')
        fresh_login(self.client, self.admin)

    def test_revoke_session_logs_out_immediately(self):
        base = f'/api/users/{self.victim.sub}'
        r = self.client.get(base + '/sessions')
        self.assertEqual(len(r.json()), 1)
        sid = r.json()[0]['id']
        self.assertEqual(self.client.delete(f'{base}/sessions/{sid}').status_code, 200)
        self.assertFalse(Session.objects.filter(session_key=self.key).exists())
        self.assertIn(self.vclient.get('/api/auth/me').status_code, (401, 403))
        ev = AuditEvent.objects.get(event_type=AuditEvent.Type.SESSION_REVOKED)
        self.assertEqual(ev.actor, self.admin)
        self.assertEqual(ev.subject_user, self.victim)

    def test_unknown_ids_404(self):
        base = f'/api/users/{self.victim.sub}'
        self.assertEqual(self.client.delete(base + '/sessions/99999').status_code, 404)
        self.assertEqual(self.client.delete(base + '/grants/nope').status_code, 404)

    def test_admin_revokes_grant(self):
        Token.objects.create(type='rt', hash='h', client=self.client_obj, user=self.victim)
        base = f'/api/users/{self.victim.sub}/grants'
        self.assertEqual(len(self.client.get(base).json()), 1)
        self.assertEqual(self.client.delete(base + '/confidential-app').status_code, 200)
        self.assertFalse(Token.objects.filter(user=self.victim).exists())
