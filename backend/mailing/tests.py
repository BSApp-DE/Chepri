import json
import re
import smtplib
import tempfile
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from allauth.account.models import EmailAddress
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from audit.models import AuditEvent
from mailing import outbox, registry, service
from mailing.models import OutboundMail
from signup_protection.testing import protection_fields
from users.models import User


class MailFoundationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='u1', email='anna@example.com', password='x' * 14, locale='de')
        EmailAddress.objects.create(user=self.user, email='anna@example.com', primary=True, verified=True)
        EmailAddress.objects.create(user=self.user, email='side@example.com', primary=False, verified=True)

    def _send(self, to='anna@example.com', **kw):
        return service.send(to, lambda: {'subject': 'Hi', 'heading': 'H', 'paragraphs': ['p'], 'code': 'ABCD-EFGH'}, **kw)

    def test_mime_tree(self):
        self._send(user=self.user)
        msg = mail.outbox[0].message()
        self.assertEqual(msg.get_content_type(), 'multipart/alternative')
        text, related = msg.get_payload()
        self.assertEqual(text.get_content_type(), 'text/plain')
        self.assertEqual(related.get_content_type(), 'multipart/related')
        html, logo = related.get_payload()
        self.assertEqual(html.get_content_type(), 'text/html')
        self.assertEqual(logo.get_content_type(), 'image/png')
        self.assertEqual(logo['Content-ID'], '<chepri-logo>')
        self.assertEqual(logo.get_content_disposition(), 'inline')
        self.assertIn('cid:chepri-logo', html.get_content())
        self.assertIn('ABCD-EFGH', text.get_content())

    def test_html_has_no_remote_resources(self):
        self._send(user=self.user)
        html = mail.outbox[0].html
        self.assertNotRegex(html, r'(src|background|url\()\s*[=(]?\s*["\']?https?:')
        self.assertNotIn('data:', html)
        self.assertIn('alt="Chepri"', html)
        self.assertIn('lang="de"', html)

    @override_settings(DEFAULT_FROM_EMAIL='noreply@chepri.local')
    def test_sender_gets_display_name(self):
        self._send(user=self.user)
        self.assertEqual(mail.outbox[0].from_email, 'Chepri <noreply@chepri.local>')

    @override_settings(DEFAULT_FROM_EMAIL='Acme ID <id@acme.test>')
    def test_configured_name_is_kept(self):
        self._send(user=self.user)
        self.assertEqual(mail.outbox[0].from_email, 'Acme ID <id@acme.test>')

    def test_locale_by_secondary_address_ignores_accept_language(self):
        from django.test import RequestFactory

        request = RequestFactory().get('/', headers={'Accept-Language': 'en'})
        self.assertEqual(service.resolve_locale(email='SIDE@example.com', request=request), 'de')
        self.assertEqual(service.resolve_locale(email='unknown@example.com', request=request), 'en')

    def test_allauth_mail_language_follows_profile(self):
        from accounts.adapters import AccountAdapter

        msg = AccountAdapter().render_mail(
            'account/email/login_code', 'anna@example.com', {'code': 'ABCD-EFGH'}
        )
        self.assertIn('Dein Anmeldecode', msg.body)
        self.assertEqual(msg.subject, 'Dein Chepri-Anmeldecode')  # no "[domain]" prefix
        self.assertEqual(msg.from_email.split('<')[0].strip(), 'Chepri')
        self.assertEqual(msg.message().get_content_type(), 'multipart/alternative')

    def test_html_escaping(self):
        evil = '<script>alert(1)</script>'
        service.send(
            'anna@example.com',
            lambda: {
                'subject': 'S', 'heading': evil, 'paragraphs': [evil], 'code': evil,
                'details': [(evil, evil)], 'button': {'label': evil, 'url': 'https://x.test/?a=1&b="2"'},
            },
            user=self.user,
        )
        html = mail.outbox[0].html
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('&amp;b=&quot;2&quot;', html)
        self.assertIn('<script>', mail.outbox[0].body)  # plain text stays literal

    def test_security_mail_escapes_user_agent(self):
        from audit.models import AuditEvent

        event = AuditEvent.objects.create(
            event_type=AuditEvent.Type.LOGIN_SUCCESS, subject_user=self.user, ip='203.0.113.7',
            user_agent='<img src=x onerror=1>',
        )
        from audit.notifications import notify_new_device

        AuditEvent.objects.create(event_type=AuditEvent.Type.LOGIN_SUCCESS, subject_user=self.user)
        event.data = {'fp': 'zzz'}
        notify_new_device(self.user, event)
        html = mail.outbox[-1].html
        self.assertNotIn('<img src=x', html)
        self.assertIn('&lt;img src=x onerror=1&gt;', html)

    def test_preview_command_writes_all_types(self):
        with tempfile.TemporaryDirectory() as d:
            call_command('preview_mails', '--output', d, stdout=StringIO())
            names = registry.load_all()
            self.assertGreaterEqual(len(names), 8)
            for name in names:
                for lang in ('de', 'en'):
                    for ext in ('html', 'txt'):
                        self.assertTrue((Path(d) / f'{name}.{lang}.{ext}').exists(), (name, lang, ext))
            self.assertIn('Anmeldecode', (Path(d) / 'login_code.de.html').read_text(encoding='utf-8'))
            self.assertIn('sign-in code', (Path(d) / 'login_code.en.html').read_text(encoding='utf-8'))
            call_command('preview_mails', '--output', d, '--locale', 'en', stdout=StringIO())


class AccountMailVariantTests(TestCase):
    """Issue #35: invitation / admin reset / reset mails, recipient language, no injected names."""

    def setUp(self):
        from accounts.testing import fresh_login, mfa_user
        from django.contrib.auth.models import Group

        self.admin = mfa_user('admin', 'admin@x.de')
        self.admin.groups.add(Group.objects.get(name='Chepri-Admins'))
        self.admin.locale = 'de'
        self.admin.save()
        self.victim = mfa_user('victim', 'victim@x.de')
        self.victim.locale = 'en'
        self.victim.save()
        fresh_login(self.client, self.admin)

    def _json(self, method, path, data=None):
        import json

        return getattr(self.client, method)(
            path, json.dumps(data or {}), content_type='application/json', HTTP_ACCEPT_LANGUAGE='de'
        )

    def test_invitation_is_english_for_en_user_and_not_a_reset_mail(self):
        r = self._json('post', f'/api/users/{self.victim.sub}/resend-verification')
        self.assertEqual(r.status_code, 204)
        msg = mail.outbox[-1]
        self.assertIn('invited', msg.subject)
        self.assertIn('Set password', msg.html)
        self.assertNotIn('requested a password reset', msg.body)
        self.assertIn('/reset-password/', msg.body)

    def test_create_user_sends_invitation_in_chosen_locale(self):
        r = self._json('post', '/api/users', {'email': 'n@x.de', 'locale': 'en'})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn('invited', mail.outbox[-1].subject)

    def test_admin_reset_mail(self):
        from user_management.tests import reauthenticate

        reauthenticate(self.client, self.admin)
        mail.outbox.clear()
        r = self._json('post', f'/api/users/{self.victim.sub}/force-password-reset')
        self.assertEqual(r.status_code, 204)
        msg = next(m for m in mail.outbox if m.to == ['victim@x.de'] and 'administrator' in m.subject)
        self.assertIn('signed out of all devices', msg.body)

    def test_self_service_reset_mail_and_marker_does_not_leak(self):
        from accounts import mails

        self._json('post', f'/api/users/{self.victim.sub}/resend-verification')
        self.assertEqual(mails.current_kind(), 'reset')
        mail.outbox.clear()
        self.client.logout()
        r = self.client.post(
            '/api/_allauth/browser/v1/auth/password/request',
            '{"email": "victim@x.de"}',
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn('Reset your Chepri password', mail.outbox[-1].subject)

    def test_reset_link_validity_follows_setting(self):
        from accounts import mails
        from django.utils import translation

        translation.activate('en')
        self.addCleanup(translation.deactivate)
        with override_settings(PASSWORD_RESET_TIMEOUT=3600 * 5):
            self.assertIn('5 hours', mails.password_reset('https://x/y')['validity'])
        self.assertIn('3 days', mails.invitation('https://x/y')['validity'])
        self.assertIn('3 minutes', mails.login_code('ABCD-EFGH')['validity'])
        from django.contrib.auth.tokens import default_token_generator

        key = default_token_generator.make_token(self.victim)
        with override_settings(PASSWORD_RESET_TIMEOUT=-1):
            self.assertFalse(default_token_generator.check_token(self.victim, key))

    def test_no_user_chosen_names_for_unverified_addresses(self):
        from django.test import RequestFactory

        from accounts import mails

        evil = 'Click http://evil.example'
        self.victim.display_name = self.victim.first_name = self.victim.username = evil
        self.victim.save()
        ctx = {'user': self.victim, 'code': 'ABCD-EFGH', 'activate_url': 'https://x/y', 'signup_url': 'https://x/s',
               'password_reset_url': 'https://x/r'}
        for prefix in ('account/email/email_confirmation', 'account/email/email_confirmation_signup',
                       'account/email/unknown_account', 'account/email/account_already_exists'):
            content = mails.content_for(prefix, ctx, RequestFactory().get('/'), 'S')
            self.assertNotIn('evil', repr(content), prefix)

    @override_settings(ALLOW_REGISTRATION=False)
    def test_unknown_account_has_no_signup_link_when_registration_disabled(self):
        from accounts import mails

        self.assertNotIn('button', mails.unknown_account('https://x/signup'))
        with override_settings(ALLOW_REGISTRATION=True):
            self.assertEqual(mails.unknown_account('https://x/signup')['button']['url'], 'https://x/signup')

    def test_unknown_account_mail_via_flow_and_enumeration_equal(self):
        self.client.logout()
        post = lambda e: self.client.post(  # noqa: E731
            '/api/_allauth/browser/v1/auth/password/request', '{"email": "%s"}' % e, content_type='application/json')
        known, unknown = post('victim@x.de'), post('nobody@x.de')
        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))

    @override_settings(ALLOW_REGISTRATION=True)
    def test_signup_stores_request_language(self):
        self.client.logout()
        for lang, email, expected in (('en', 'e@x.de', 'en'), ('de', 'd@x.de', 'de'), ('fr', 'f@x.de', 'de')):
            self.client.post(
                '/api/_allauth/browser/v1/auth/signup',
                json.dumps({'email': email, 'password': 'a-very-long-passphrase-42', **protection_fields()}),
                content_type='application/json',
                HTTP_ACCEPT_LANGUAGE=lang,
            )
            self.assertEqual(User.objects.get(email=email).locale, expected)


@override_settings(MAIL_ASYNC=True, MAIL_INLINE_WORKER=False, MAIL_MAX_AGE_SECONDS=3600)
class AsyncOutboxTests(TestCase):
    """Issue #38: mails go to an encrypted outbox and are delivered by the worker."""

    def _send(self, to='anna@example.com'):
        return service.send(
            to, lambda: {'subject': 'Hi', 'heading': 'H', 'paragraphs': ['p'], 'code': 'ABCD-EFGH'}
        )

    def test_send_does_not_deliver_inline(self):
        self._send()
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(OutboundMail.objects.filter(status='pending').count(), 1)

    def test_payload_encrypted_and_cleared_after_delivery(self):
        self._send()
        row = OutboundMail.objects.get()
        self.assertNotIn('ABCD-EFGH', row.payload)
        self.assertNotIn('anna', row.payload)
        self.assertEqual(row.recipient_domain, 'example.com')
        self.assertEqual(outbox.process_due(), 1)
        row.refresh_from_db()
        self.assertEqual((row.status, row.payload, row.attempts), ('sent', '', 1))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('ABCD-EFGH', mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ['anna@example.com'])
        self.assertEqual(outbox.process_due(), 0)  # nothing sent twice

    def test_retry_with_backoff_then_success(self):
        self._send()
        with mock.patch.object(service.ChepriMail, 'send', side_effect=OSError('down')):
            outbox.process_due()
        row = OutboundMail.objects.get()
        self.assertEqual((row.status, row.attempts, row.last_error), ('pending', 1, 'OSError'))
        self.assertTrue(row.payload)
        self.assertEqual(outbox.process_due(), 0)  # backoff not over yet
        OutboundMail.objects.update(next_attempt_at=timezone.now())
        outbox.process_due()
        row.refresh_from_db()
        self.assertEqual((row.status, row.payload), ('sent', ''))

    def test_final_failure_audits_without_secrets(self):
        self._send()
        with mock.patch.object(service.ChepriMail, 'send', side_effect=OSError('down')):
            for _ in range(outbox.MAX_ATTEMPTS):
                OutboundMail.objects.update(next_attempt_at=timezone.now())
                outbox.process_due()
        row = OutboundMail.objects.get()
        self.assertEqual((row.status, row.payload), ('failed', ''))
        event = AuditEvent.objects.get(event_type='mail_delivery_failed')
        self.assertEqual(event.data['recipient_domain'], 'example.com')
        self.assertEqual(event.data['reason'], 'OSError')
        self.assertNotIn('anna', str(event.data))
        self.assertNotIn('ABCD', str(event.data))

    def test_permanent_error_fails_immediately(self):
        self._send()
        err = smtplib.SMTPRecipientsRefused({'anna@example.com': (550, b'no')})
        with mock.patch.object(service.ChepriMail, 'send', side_effect=err):
            outbox.process_due()
        self.assertEqual(OutboundMail.objects.get().status, 'failed')

    def test_expired_mail_is_dropped(self):
        self._send()
        OutboundMail.objects.update(created_at=timezone.now() - timedelta(hours=2))
        outbox.process_due()
        row = OutboundMail.objects.get()
        self.assertEqual((row.status, row.last_error, row.payload), ('failed', 'expired', ''))
        self.assertEqual(len(mail.outbox), 0)

    def test_claimed_mail_is_not_taken_by_second_worker(self):
        self._send()
        OutboundMail.objects.update(next_attempt_at=timezone.now() + timedelta(seconds=60))
        self.assertEqual(outbox.process_due(), 0)

    def test_enqueue_failure_respects_fail_silently(self):
        with mock.patch.object(outbox, 'enqueue', side_effect=RuntimeError('db')):
            with self.assertRaises(RuntimeError):
                self._send()
            service.send('a@b.de', lambda: {'subject': 's', 'heading': 'h'}, fail_silently=True)

    def test_inline_thread_is_scheduled_after_commit(self):
        with override_settings(MAIL_INLINE_WORKER=True), mock.patch.object(outbox.threading, 'Thread') as thread:
            with self.captureOnCommitCallbacks(execute=True):
                self._send()
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()

    def test_command_runs_and_prunes(self):
        self._send()
        # close_old_connections would close the test transaction's connection
        with mock.patch('mailing.management.commands.process_outbound_mails.close_old_connections'):
            call_command('process_outbound_mails', stdout=StringIO())
            self.assertEqual(len(mail.outbox), 1)
            OutboundMail.objects.update(created_at=timezone.now() - timedelta(days=8))
            call_command('process_outbound_mails', stdout=StringIO())
        self.assertEqual(OutboundMail.objects.count(), 0)
