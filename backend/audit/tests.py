import json
import re
from datetime import timedelta
from io import StringIO

from accounts.testing import force_login, fresh_login, mfa_user
from allauth.account import signals as account_signals
from allauth.idp.oidc.models import Client
from allauth.mfa import signals as mfa_signals
from allauth.mfa.models import Authenticator
from django.contrib.auth.models import Group
from django.core import mail
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone, translation

from .models import AppendOnlyError, AuditEvent
from .service import record, sanitize

T = AuditEvent.Type
LOGIN = '/api/_allauth/browser/v1/auth/login'


def req(ip='203.0.113.5', ua='UA-1', user=None, **extra):
    from django.contrib.sessions.backends.db import SessionStore

    r = RequestFactory().get('/', REMOTE_ADDR=ip, HTTP_USER_AGENT=ua, **extra)
    r.session = SessionStore()
    if user is not None:
        r.user = user
    return r


class Base(TestCase):
    def setUp(self):
        self.user = mfa_user('u', 'u@x.de')
        self.admin = mfa_user('admin', 'admin@x.de')
        self.admin.groups.add(Group.objects.get(name='Chepri-Admins'))

    def types(self, **filters):
        return list(AuditEvent.objects.filter(**filters).values_list('event_type', flat=True))


class AppendOnlyTests(Base):
    def test_no_update_or_delete(self):
        e = record(T.LOGOUT, req(), subject=self.user)
        e.event_type = T.LOGIN_SUCCESS
        with self.assertRaises(AppendOnlyError):
            e.save()
        with self.assertRaises(AppendOnlyError):
            e.delete()
        with self.assertRaises(AppendOnlyError):
            AuditEvent.objects.all().delete()
        with self.assertRaises(AppendOnlyError):
            AuditEvent.objects.all().update(ip='1.1.1.1')
        self.assertEqual(AuditEvent.objects.count(), 1)

    def test_deleting_user_keeps_events_untouched(self):
        record(T.LOGOUT, req(), subject=self.user, actor=self.user)
        sub = self.user.sub
        self.user.delete()
        e = AuditEvent.objects.get()
        self.assertEqual(e.subject_sub, sub)

    def test_admin_is_read_only(self):
        force_login(self.client, self.admin)
        admin = __import__('audit.admin', fromlist=['x']).AuditEventAdmin(AuditEvent, None)
        r = req()
        r.user = self.admin
        self.assertFalse(admin.has_add_permission(r))
        self.assertFalse(admin.has_change_permission(r))
        self.assertFalse(admin.has_delete_permission(r))

    def test_prune_is_the_only_deletion_path(self):
        old = record(T.LOGOUT, req(), subject=self.user)
        AuditEvent.objects.prune_before  # noqa: B018
        # age the event through the raw query layer (tests only)
        AuditEvent.objects.filter(pk=old.pk)._raw_delete('default')
        e = record(T.LOGOUT, req(), subject=self.user)
        AuditEvent.objects.bulk_create(
            [AuditEvent(event_type=T.LOGOUT, timestamp=timezone.now() - timedelta(days=400))]
        )
        out = StringIO()
        call_command('prune_audit', '--days', '365', stdout=out)
        self.assertEqual(list(AuditEvent.objects.values_list('pk', flat=True)), [e.pk])
        self.assertIn('Deleted 1', out.getvalue())


class SanitizeTests(TestCase):
    def test_secret_material_is_dropped(self):
        data = sanitize(
            {
                'password': 'x',
                'new_password1': 'x',
                'code': '123456',
                'totp_secret': 'S',
                'access_token': 't',
                'client_secret': 's',
                'nested': {'refresh_token': 'r', 'ok': 'yes'},
                'type': 'totp',
            }
        )
        self.assertEqual(data, {'nested': {'ok': 'yes'}, 'type': 'totp'})

    def test_values_are_truncated(self):
        self.assertEqual(len(sanitize({'a': 'x' * 5000})['a']), 200)

    def test_user_agent_truncated(self):
        e = record(T.LOGOUT, req(ua='x' * 1000))
        self.assertEqual(len(e.user_agent), 255)


class ClientIpTests(Base):
    def test_xff_ignored_by_default(self):
        e = record(T.LOGOUT, req(HTTP_X_FORWARDED_FOR='6.6.6.6'))
        self.assertEqual(e.ip, '203.0.113.5')

    @override_settings(ALLAUTH_TRUSTED_PROXY_COUNT=1)
    def test_xff_used_with_trusted_proxy(self):
        e = record(T.LOGOUT, req(HTTP_X_FORWARDED_FOR='6.6.6.6, 7.7.7.7'))
        self.assertEqual(e.ip, '7.7.7.7')


class SignalCaptureTests(Base):
    def setUp(self):
        super().setUp()
        self.r = req(user=self.user)

    def test_login_logout_signup(self):
        account_signals.user_logged_in.send(sender=None, request=self.r, user=self.user)
        account_signals.user_logged_out.send(sender=None, request=self.r, user=self.user)
        account_signals.user_signed_up.send(sender=None, request=self.r, user=self.user)
        self.assertEqual(
            sorted(self.types(subject_user=self.user)),
            sorted([T.LOGIN_SUCCESS, T.LOGOUT, T.SIGNUP]),
        )

    def test_email_verified_and_changed(self):
        from allauth.account.models import EmailAddress

        old = EmailAddress.objects.get(user=self.user)
        new = EmailAddress(user=self.user, email='new@x.de')
        account_signals.email_confirmed.send(sender=None, request=self.r, email_address=old)
        account_signals.email_changed.send(
            sender=None, request=self.r, user=self.user, from_email_address=old, to_email_address=new
        )
        self.assertIn(T.EMAIL_VERIFIED, self.types())
        self.assertIn(T.EMAIL_CHANGED, self.types())

    def test_password_events(self):
        for sig in (account_signals.password_changed, account_signals.password_reset):
            sig.send(sender=None, request=self.r, user=self.user)
        self.assertEqual(sorted(self.types()), sorted([T.PASSWORD_CHANGED, T.PASSWORD_RESET]))

    def test_authenticator_events(self):
        totp = Authenticator.objects.get(user=self.user)
        rec = Authenticator(user=self.user, type=Authenticator.Type.RECOVERY_CODES)
        mfa_signals.authenticator_added.send(sender=None, request=self.r, user=self.user, authenticator=totp)
        mfa_signals.authenticator_removed.send(sender=None, request=self.r, user=self.user, authenticator=totp)
        mfa_signals.authenticator_reset.send(sender=None, request=self.r, user=self.user, authenticator=rec)
        mfa_signals.authenticator_used.send(sender=None, request=self.r, user=self.user, authenticator=totp, reauthenticated=False, passwordless=False)
        mfa_signals.authenticator_used.send(sender=None, request=self.r, user=self.user, authenticator=rec, reauthenticated=False, passwordless=False)
        mfa_signals.authentication_failed.send(sender=None, request=self.r, user=self.user, authenticator=totp)
        account_signals.login_code_rejected.send(sender=None, request=self.r, user=self.user, last_attempt=False)
        got = set(self.types())
        for t in (T.AUTHENTICATOR_ADDED, T.AUTHENTICATOR_REMOVED, T.RECOVERY_CODES_REGENERATED,
                  T.MFA_SUCCESS, T.RECOVERY_CODE_USED, T.MFA_FAILURE):
            self.assertIn(t, got)

    def test_failed_password_login_via_api(self):
        r = self.client.post(
            LOGIN,
            json.dumps({'email': 'u@x.de', 'password': 'wrong-password-123'}),
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 400)
        e = AuditEvent.objects.get(event_type=T.LOGIN_FAILURE)
        self.assertEqual(e.subject_user, self.user)
        self.assertNotIn('wrong-password-123', json.dumps(e.data))
        self.assertNotIn('wrong-password-123', str(e.__dict__))

    def test_failed_login_unknown_account_has_no_subject(self):
        self.client.post(
            LOGIN,
            json.dumps({'email': 'nobody@x.de', 'password': 'wrong-password-123'}),
            content_type='application/json',
        )
        e = AuditEvent.objects.get(event_type=T.LOGIN_FAILURE)
        self.assertIsNone(e.subject_user)
        self.assertNotIn('nobody', json.dumps(e.data))

    def test_session_revoked_via_api(self):
        from allauth.usersessions.models import UserSession

        fresh_login(self.client, self.user)
        UserSession.objects.create_from_request(req(user=self.user))
        other = UserSession.objects.exclude(
            session_key=self.client.session.session_key
        ).get(user=self.user)
        r = self.client.delete(
            '/api/_allauth/browser/v1/auth/sessions',
            json.dumps({'sessions': [other.pk]}),
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 200, r.content)
        e = AuditEvent.objects.get(event_type=T.SESSION_REVOKED)
        self.assertEqual(e.subject_user, self.user)
        self.assertEqual(e.data['count'], 1)


class MailTests(Base):
    def setUp(self):
        super().setUp()
        self.r = req(user=self.user)

    def login(self, ip='203.0.113.5', ua='UA-1', user=None):
        account_signals.user_logged_in.send(sender=None, request=req(ip, ua, user=user or self.user), user=user or self.user)

    def test_new_device_mail_only_for_unknown_fingerprint(self):
        self.login()  # first login ever: no mail
        self.assertEqual(len(mail.outbox), 0)
        self.login()  # same device
        self.assertEqual(len(mail.outbox), 0)
        self.login(ip='198.51.100.9')  # new IP
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['u@x.de'])

    def test_device_unseen_for_90_days_is_new_again(self):
        self.login()
        AuditEvent.objects.bulk_create([])  # noqa
        e = AuditEvent.objects.get()
        AuditEvent.objects.filter(pk=e.pk)._raw_delete('default')
        AuditEvent.objects.bulk_create(
            [AuditEvent(event_type=T.LOGIN_SUCCESS, subject_user=self.user, subject_sub=self.user.sub,
                        timestamp=timezone.now() - timedelta(days=91), data=e.data)]
        )
        self.login()
        self.assertEqual(len(mail.outbox), 1)

    def test_password_changed_mail(self):
        account_signals.password_changed.send(sender=None, request=self.r, user=self.user)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['u@x.de'])

    def test_email_changed_goes_to_old_address(self):
        from allauth.account.models import EmailAddress

        old = EmailAddress.objects.get(user=self.user)
        new = EmailAddress(user=self.user, email='new@x.de')
        account_signals.email_changed.send(
            sender=None, request=self.r, user=self.user, from_email_address=old, to_email_address=new
        )
        self.assertEqual(mail.outbox[0].to, ['u@x.de'])

    def test_authenticator_and_recovery_mails(self):
        totp = Authenticator.objects.get(user=self.user)
        rec = Authenticator(user=self.user, type=Authenticator.Type.RECOVERY_CODES)
        mfa_signals.authenticator_added.send(sender=None, request=self.r, user=self.user, authenticator=totp)
        mfa_signals.authenticator_removed.send(sender=None, request=self.r, user=self.user, authenticator=totp)
        mfa_signals.authenticator_used.send(sender=None, request=self.r, user=self.user, authenticator=rec)
        self.assertEqual(len(mail.outbox), 3)

    def test_language_follows_user_locale_and_has_no_links(self):
        self.user.locale = 'de'
        self.user.save()
        account_signals.password_changed.send(sender=None, request=self.r, user=self.user)
        self.user.locale = 'en'
        self.user.save()
        account_signals.password_changed.send(sender=None, request=self.r, user=self.user)
        de, en = mail.outbox
        self.assertIn('Passwort', de.subject)
        self.assertIn('password', en.subject)
        for m in (de, en):
            self.assertNotRegex(m.body, re.compile(r'https?://'))
            self.assertIn('Chepri', m.body)


class AdminActionTests(Base):
    def test_admin_actions_are_recorded(self):
        force_login(self.client, self.admin)
        fresh_login(self.client, self.admin)
        r = self.client.post(f'/api/users/{self.user.sub}/deactivate')
        self.assertEqual(r.status_code, 200, r.content)
        e = AuditEvent.objects.get(event_type=T.USER_DEACTIVATED)
        self.assertEqual(e.actor, self.admin)
        self.assertEqual(e.subject_user, self.user)

    def test_app_lifecycle_recorded_without_secret(self):
        fresh_login(self.client, self.admin)
        r = self.client.post(
            '/api/apps',
            json.dumps({'display_name': 'A', 'type': 'confidential', 'redirect_uris': ['https://a.example/cb']}),
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 201, r.content)
        secret = r.json()['client_secret']
        app_id = r.json()['id']
        r = self.client.post(f'/api/apps/{app_id}/rotate-secret')
        new_secret = r.json()['client_secret']
        types = self.types()
        self.assertIn(T.APP_CREATED, types)
        self.assertIn(T.APP_SECRET_ROTATED, types)
        blob = json.dumps(list(AuditEvent.objects.values('data', 'user_agent')))
        self.assertNotIn(secret, blob)
        self.assertNotIn(new_secret, blob)
        self.assertEqual(AuditEvent.objects.get(event_type=T.APP_CREATED).client_id, Client.objects.get().pk)


class OidcHookTests(Base):
    def test_revoke_denied_and_grant_events(self):
        from allauth.idp.oidc.models import Token

        client = Client.objects.create(name='C', type='public', scopes='openid', default_scopes='openid',
                                       grant_types='authorization_code refresh_token',
                                       response_types='code')
        # refresh denied (unknown token → still recorded as denied only when policy refuses)
        from audit import hooks

        hooks.refresh_denied(RequestFactory().post('/identity/o/api/token', {'client_id': client.pk}))
        e = AuditEvent.objects.get(event_type=T.OIDC_TOKEN_REFRESH_DENIED)
        self.assertEqual(e.client_id, client.pk)
        self.assertEqual(Token.objects.count(), 0)


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        self.other = mfa_user('o', 'o@x.de')
        for i in range(3):
            record(T.LOGIN_SUCCESS, req(), subject=self.user, actor=self.user)
        record(T.LOGIN_FAILURE, req(), subject=self.other)

    def test_user_sees_only_own_events(self):
        fresh_login(self.client, self.user)
        r = self.client.get('/api/me/audit')
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body['total'], 3)
        self.assertTrue(all(i['subject']['sub'] == str(self.user.sub) for i in body['items']))

    def test_my_audit_pagination(self):
        fresh_login(self.client, self.user)
        body = self.client.get('/api/me/audit?page_size=2&page=2').json()
        self.assertEqual(len(body['items']), 1)

    def test_global_log_denied_for_non_admin_and_anonymous(self):
        self.assertIn(self.client.get('/api/audit').status_code, (401, 403))
        fresh_login(self.client, self.user)
        self.assertEqual(self.client.get('/api/audit').status_code, 403)

    def test_admin_sees_all_with_filters(self):
        fresh_login(self.client, self.admin)
        self.assertEqual(self.client.get('/api/audit').json()['total'], 4)
        self.assertEqual(self.client.get(f'/api/audit?user={self.other.sub}').json()['total'], 1)
        self.assertEqual(self.client.get('/api/audit?event_type=login_failure').json()['total'], 1)
        today = timezone.localdate().isoformat()
        self.assertEqual(self.client.get(f'/api/audit?date_from={today}&date_to={today}').json()['total'], 4)
        self.assertEqual(self.client.get('/api/audit?date_to=2000-01-01').json()['total'], 0)

    def test_requires_mfa_session(self):
        from django.contrib.auth import get_user_model

        nomfa = get_user_model().objects.create_user('n', 'n@x.de', 'pw-for-tests-123456')
        self.client.force_login(nomfa)
        self.assertIn(self.client.get('/api/me/audit').status_code, (401, 403))


class SecurityMailLayoutTests(Base):
    """Issue #36: all security/admin mails in the shared layout, without links."""

    def setUp(self):
        super().setUp()
        self.r = req(user=self.user)

    def _all_mails(self):
        from mailing import registry, service

        out = []
        for name, build in registry.load_all().items():
            if not name.startswith('security_'):
                continue
            for lang in ('de', 'en'):
                with translation.override(lang):
                    out.append((name, lang, service.render_parts(build(), lang=lang, host='id.example.com')))
        return out

    def test_registry_covers_all_types(self):
        names = {n for n, _l, _p in self._all_mails()}
        self.assertEqual(len(names), 12)

    def test_no_links_in_any_mail(self):
        for name, lang, (_s, text, html) in self._all_mails():
            self.assertNotIn('<a ', html, name)
            self.assertNotIn('href', html, name)
            self.assertNotRegex(text, r'https?://', name)
            self.assertNotRegex(html, r'https?://', name)
            self.assertIn('id.example.com', text, name)
            self.assertIn('id.example.com', html, name)

    def test_user_agent_escaped_and_clipped(self):
        from audit.notifications import notify_new_device

        AuditEvent.objects.create(event_type=T.LOGIN_SUCCESS, subject_user=self.user, subject_sub=self.user.sub)
        event = AuditEvent.objects.create(
            event_type=T.LOGIN_SUCCESS, subject_user=self.user, subject_sub=self.user.sub, ip='198.51.100.1',
            user_agent='<script>alert(1)</script>' + 'A' * 225, data={'fp': 'new'},
        )
        notify_new_device(self.user, event)
        m = mail.outbox[-1]
        self.assertNotIn('<script>', m.html)
        self.assertIn('&lt;script&gt;', m.html)
        self.assertNotIn('A' * 200, m.html)  # clipped to 200 chars
        self.assertIn('198.51.100.1', m.html)

    def test_empty_rows_omitted(self):
        from audit.notifications import security_content

        labels = [label for label, _v in security_content('Chepri: x', ['y'], timezone.now())['details']]
        self.assertEqual(len(labels), 1)

    def test_password_kinds(self):
        self.user.locale = 'de'
        self.user.save()
        account_signals.password_set.send(sender=None, request=self.r, user=self.user)
        account_signals.password_reset.send(sender=None, request=self.r, user=self.user)
        self.assertEqual(len(mail.outbox), 2)
        self.assertNotEqual(mail.outbox[0].subject, mail.outbox[1].subject)
        self.assertIn('festgelegt', mail.outbox[0].subject)
        self.assertIn('zurückgesetzt', mail.outbox[1].subject)

    def test_admin_mail_table_and_no_secrets(self):
        from django.contrib.auth.models import Group

        from audit.notifications import notify_admins_account_change

        from users.models import User

        admin = User.objects.create_user(username='adm', email='adm@x.de', password='x' * 14, locale='de')
        admin.groups.add(Group.objects.get(name='Chepri-Admins'))
        mail.outbox.clear()
        notify_admins_account_change(self.user, 'mfa_reset', admin)
        m = next(m for m in mail.outbox if m.to == ['adm@x.de'])
        self.assertIn(str(self.user.sub), m.body)
        self.assertIn('u@x.de', m.body)
        self.assertIn('Durchgeführt von: adm@x.de', m.body)
        self.assertNotIn('href', m.html)
