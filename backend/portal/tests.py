from accounts.testing import fresh_login, mfa_user
from apps_registry.models import ClientProfile
from apps_registry.tests import make_app
from django.contrib.auth.models import Group
from django.test import TestCase

URL = '/api/portal/apps'


class PortalTests(TestCase):
    def setUp(self):
        self.user = mfa_user('u', 'u@x.de')
        self.group = Group.objects.create(name='Team')

    def app(self, name, **kw):
        p = make_app(name)
        kw.setdefault('launch_url', f'https://{name.lower()}.example.com')
        for k, v in kw.items():
            setattr(p, k, v)
        p.save()
        return p

    def names(self):
        fresh_login(self.client, self.user)
        r = self.client.get(URL)
        self.assertEqual(r.status_code, 200)
        return [a['display_name'] for a in r.json()]

    def test_anonymous_rejected(self):
        self.assertIn(self.client.get(URL).status_code, (401, 403))

    def test_visible_and_hidden(self):
        self.app('Shown')
        self.app('Hidden', show_in_portal=False)
        self.app('NoUrl', launch_url='')
        self.assertEqual(self.names(), ['Shown'])

    def test_group_restriction(self):
        restricted = self.app('Restricted')
        restricted.restrict_to_groups.set([self.group])
        self.app('Open')
        self.assertEqual(self.names(), ['Open'])
        self.user.groups.add(self.group)
        self.assertEqual(self.names(), ['Open', 'Restricted'])

    def test_other_group_not_enough(self):
        other = Group.objects.create(name='Other')
        self.app('Restricted').restrict_to_groups.set([other])
        self.assertEqual(self.names(), [])

    def test_no_duplicates_with_several_groups(self):
        g2 = Group.objects.create(name='G2')
        self.app('Multi').restrict_to_groups.set([self.group, g2])
        self.user.groups.add(self.group, g2)
        self.assertEqual(self.names(), ['Multi'])

    def test_no_sensitive_fields(self):
        self.app('Shown')
        fresh_login(self.client, self.user)
        data = self.client.get(URL).json()[0]
        self.assertEqual(set(data), {'id', 'display_name', 'description', 'launch_url', 'logo_url'})
