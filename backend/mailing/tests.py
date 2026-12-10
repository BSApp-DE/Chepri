import re
import tempfile
from io import StringIO
from pathlib import Path

from allauth.account.models import EmailAddress
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings

from mailing import registry, service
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
