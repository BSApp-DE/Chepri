import json
from datetime import timedelta
from io import StringIO

import altcha
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django.contrib.auth.models import Group
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from audit.models import AuditEvent
from audit.service import record
from users.models import User

from . import challenge
from .testing import CHEAP_POW, encode, protection_fields, solved_payload

BASE = '/api/_allauth/browser/v1'
PW = 'a-very-long-passphrase-42'


class Base(TestCase):
    def setUp(self):
        cache.clear()

    def post(self, path, data, client=None, **extra):
        return (client or self.client).post(
            f'{BASE}{path}', json.dumps(data), content_type='application/json', **extra
        )

    def signup(self, email='new@x.de', **fields):
        body = {'email': email, 'password': PW, **protection_fields()}
        body.update(fields)
        return self.post('/auth/signup', body)

    def passkey_signup(self, email='pk@x.de', **fields):
        body = {'email': email, **protection_fields()}
        body.update(fields)
        return self.post('/auth/webauthn/signup', body)

    def error_codes(self, r):
        return {e.get('code') for e in r.json().get('errors', [])}


@override_settings(ALLOW_REGISTRATION=True)
class ChallengeEndpointTests(Base):
    def test_challenge_is_signed_and_has_no_nulls(self):
        r = self.client.get('/api/signup/challenge')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data['signature'])
        self.assertNotIn(None, data['parameters'].values())
        self.assertEqual(data['parameters']['algorithm'], 'PBKDF2/SHA-256')
        self.assertGreater(data['parameters']['expiresAt'], timezone.now().timestamp())

    def test_endpoint_payload_solves_and_verifies(self):
        with CHEAP_POW:
            data = self.client.get('/api/signup/challenge').json()
        solution = altcha.solve_challenge(altcha.Challenge.from_dict(data))
        self.assertTrue(challenge.verify(encode(data, solution.to_dict())))

    @override_settings(SIGNUP_RATE_LIMITS={'signup_challenge': '2/m/ip'})
    def test_challenge_rate_limited_per_ip(self):
        codes = [self.client.get('/api/signup/challenge').status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])


@override_settings(ALLOW_REGISTRATION=True)
class BotCheckTests(Base):
    def assert_blocked(self, r, reason='bot_check'):
        self.assertEqual(r.status_code, 400)
        self.assertIn('bot_check_failed', self.error_codes(r))
        self.assertFalse(User.objects.filter(email__iexact='new@x.de').exists())
        self.assertEqual(len(mail.outbox), 0)
        ev = AuditEvent.objects.get(event_type='signup_blocked')
        self.assertEqual(ev.data, {'reason': reason})

    def test_valid_solution_allows_signup(self):
        r = self.signup()
        self.assertEqual(r.status_code, 401)  # pending verify_email
        self.assertTrue(User.objects.filter(email='new@x.de').exists())
        self.assertEqual(len(mail.outbox), 1)

    def test_missing_solution_rejected(self):
        self.assert_blocked(self.signup(altcha=''))

    def test_garbage_solution_rejected(self):
        self.assert_blocked(self.signup(altcha='bm90LWpzb24='))

    def test_replayed_solution_rejected(self):
        payload = solved_payload()
        self.assertEqual(self.signup('a@x.de', altcha=payload).status_code, 401)
        self.client = Client()
        mail.outbox.clear()
        self.assert_blocked(self.signup(altcha=payload))

    def test_wrong_solution_rejected(self):
        with CHEAP_POW:
            data = challenge.create()
        sol = altcha.solve_challenge(altcha.Challenge.from_dict(data)).to_dict()
        sol['counter'] += 1
        sol['derivedKey'] = '00' * 32
        self.assert_blocked(self.signup(altcha=encode(data, sol)))

    def test_tampered_parameters_rejected(self):
        with CHEAP_POW:
            data = challenge.create()
        sol = altcha.solve_challenge(altcha.Challenge.from_dict(data)).to_dict()
        data['parameters']['expiresAt'] += 3600
        self.assert_blocked(self.signup(altcha=encode(data, sol)))

    def test_foreign_signature_rejected(self):
        with CHEAP_POW:
            data = altcha.create_challenge('PBKDF2/SHA-256', 1, counter=3, hmac_secret='attacker').to_dict()
        sol = altcha.solve_challenge(altcha.Challenge.from_dict(data)).to_dict()
        self.assert_blocked(self.signup(altcha=encode(data, sol)))

    def test_expired_solution_rejected(self):
        with CHEAP_POW, override_settings(SIGNUP_POW_TTL_SECONDS=-10):
            data = challenge.create()
        sol = altcha.solve_challenge(altcha.Challenge.from_dict(data)).to_dict()
        self.assert_blocked(self.signup(altcha=encode(data, sol)))

    def test_honeypot_rejected(self):
        self.assert_blocked(self.signup(website='http://spam.example'), reason='honeypot')

    def test_passkey_signup_needs_solution(self):
        r = self.passkey_signup(email='new@x.de', altcha='')
        self.assertEqual(r.status_code, 400)
        self.assertIn('bot_check_failed', self.error_codes(r))
        self.assertFalse(User.objects.filter(email='new@x.de').exists())

    def test_passkey_signup_with_solution_passes_check(self):
        r = self.passkey_signup()
        self.assertEqual(r.status_code, 401)  # pending verify_email / passkey stage
        self.assertTrue(User.objects.filter(email='pk@x.de').exists())

    def test_existing_address_gets_same_bot_check_answer(self):
        User.objects.create_user('old', 'new@x.de', PW)
        r1 = self.signup(altcha='')
        self.client = Client()
        r2 = self.signup('other@x.de', altcha='')
        self.assertEqual((r1.status_code, self.error_codes(r1)), (r2.status_code, self.error_codes(r2)))

    def test_blocked_audit_is_throttled_and_clean(self):
        for _ in range(3):
            self.signup(altcha='')
        events = AuditEvent.objects.filter(event_type='signup_blocked')
        self.assertEqual(events.count(), 1)
        self.assertNotIn('new@x.de', json.dumps(events.get().data))


@override_settings(ALLOW_REGISTRATION=True)
class SignupLimitTests(Base):
    def fresh(self):
        self.client = Client()

    def assert_limited(self, r):
        self.assertEqual(r.status_code, 400)
        self.assertIn('signup_limited', self.error_codes(r))

    @override_settings(SIGNUP_RATE_LIMITS={'signup_address': '2/h/key'})
    def test_per_address_limit_also_counts_existing_and_case(self):
        self.signup('Same@X.de')
        self.fresh()
        self.signup('same@x.de')  # existing → "already exists" mail, still counted
        self.fresh()
        sent = len(mail.outbox)
        self.assert_limited(self.signup('SAME@x.de'))
        self.assertEqual(len(mail.outbox), sent)

    @override_settings(SIGNUP_RATE_LIMITS={'signup_domain': '2/h/key'})
    def test_per_domain_limit(self):
        self.signup('a@d.de')
        self.fresh()
        self.signup('b@d.de')
        self.fresh()
        self.assert_limited(self.signup('c@D.de'))
        self.fresh()
        self.assertEqual(self.signup('c@other.de').status_code, 401)
        self.assertFalse(User.objects.filter(email='c@D.de').exists())

    @override_settings(SIGNUP_RATE_LIMITS={'signup_global': '2/h/key'})
    def test_global_limit(self):
        self.signup('a@a.de')
        self.fresh()
        self.signup('b@b.de')
        self.fresh()
        self.assert_limited(self.signup('c@c.de'))
        self.assertEqual(AuditEvent.objects.get(event_type='signup_blocked').data, {'reason': 'rate_limit'})

    @override_settings(SIGNUP_RATE_LIMITS={'signup_address': '1/h/key'})
    def test_bot_rejects_do_not_consume_limits(self):
        self.signup(altcha='')
        self.fresh()
        self.assertEqual(self.signup().status_code, 401)


class PruneUnverifiedTests(TestCase):
    def make(self, email, *, hours=48, signup=True, verified=False):
        user = User.objects.create_user(email.split('@')[0], email, PW)
        User.objects.filter(pk=user.pk).update(date_joined=timezone.now() - timedelta(hours=hours))
        EmailAddress.objects.create(user=user, email=email, primary=True, verified=verified)
        if signup:
            record('signup', None, actor=user, subject=user)
        return user

    def run_prune(self):
        out = StringIO()
        call_command('prune_unverified_users', '--hours', '24', stdout=out)
        return out.getvalue()

    def test_deletes_only_abandoned_self_signups(self):
        gone = self.make('gone@x.de')
        keep = {
            'young': self.make('young@x.de', hours=2),
            'verified': self.make('verified@x.de', verified=True),
            'invited': self.make('invited@x.de', signup=False),
            'logged_in': self.make('login@x.de'),
            'staff': self.make('staff@x.de'),
            'group': self.make('group@x.de'),
            'perm': self.make('perm@x.de'),
            'mfa': self.make('mfa@x.de'),
        }
        User.objects.filter(pk=keep['logged_in'].pk).update(last_login=timezone.now())
        User.objects.filter(pk=keep['staff'].pk).update(is_staff=True)
        keep['group'].groups.add(Group.objects.create(name='G'))
        from django.contrib.auth.models import Permission

        keep['perm'].user_permissions.add(Permission.objects.first())
        Authenticator.objects.create(user=keep['mfa'], type=Authenticator.Type.TOTP, data={})

        self.assertIn('1 unverified', self.run_prune())
        self.assertFalse(User.objects.filter(pk=gone.pk).exists())
        for name, user in keep.items():
            self.assertTrue(User.objects.filter(pk=user.pk).exists(), name)
        ev = AuditEvent.objects.get(event_type='unverified_users_pruned')
        self.assertEqual(ev.data, {'count': 1, 'hours': 24})

    def test_app_owner_and_role_holder_kept(self):
        from allauth.idp.oidc.models import Client as OIDCClient

        from apps_registry.models import AppRole, AppRoleAssignment, ClientProfile

        owner, role_holder = self.make('owner@x.de'), self.make('role@x.de')
        client = OIDCClient.objects.create(name='A')
        profile = ClientProfile.objects.create(client=client)
        profile.owners.add(owner)
        role = AppRole.objects.create(profile=profile, key='r', name='R')
        AppRoleAssignment.objects.create(role=role, user=role_holder)
        self.run_prune()
        self.assertEqual(User.objects.filter(pk__in=[owner.pk, role_holder.pk]).count(), 2)
        self.assertFalse(AuditEvent.objects.filter(event_type='unverified_users_pruned').exists())
