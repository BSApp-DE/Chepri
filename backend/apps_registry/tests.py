import io
import tempfile

from accounts.testing import fresh_login, mfa_user
from allauth.idp.oidc.models import Client, Token
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from oidc.tests import OIDCTestBase
from PIL import Image

from .models import AppRole, ClientProfile

_MEDIA = tempfile.mkdtemp()
URIS = {'uris': ['https://app.example.com/cb']}


def make_app(name='App', owners=()):
    client = Client(id=f'cid-{name}', name=name, type='confidential', redirect_uris='')
    client.set_secret('x')
    client.save()
    profile = ClientProfile.objects.create(client=client, display_name=name)
    profile.owners.set(owners)
    return profile


def png(size=(40, 20)):
    buf = io.BytesIO()
    Image.new('RGB', size, 'red').save(buf, 'PNG')
    return buf.getvalue()


@override_settings(MEDIA_ROOT=_MEDIA)
class PermissionMatrixTests(TestCase):
    def setUp(self):
        self.counter = __import__('itertools').count()
        self.admin = mfa_user('admin', 'admin@x.de')
        self.admin.groups.add(Group.objects.get(name='Chepri-Admins'))
        self.owner = mfa_user('owner', 'owner@x.de')
        self.other = mfa_user('other', 'other@x.de')
        self.app = make_app('Mine', owners=[self.owner])
        self.foreign = make_app('Foreign')
        self.role = AppRole.objects.create(profile=self.app, key='editor', name='Editor')
        self.group = Group.objects.create(name='G')

    def as_(self, user):
        self.client.logout()
        if user:
            fresh_login(self.client, user)

    def call(self, method, path, data=None):
        import json

        client = getattr(self.client, method)
        if data is None:
            return client(path)
        return client(path, json.dumps(data), content_type='application/json')

    def endpoints(self, app='cid-Mine'):
        b = f'/api/apps/{app}'
        return [
            ('get', b, None),
            ('patch', b, {'description': 'd'}),
            ('post', b + '/rotate-secret', None),
            ('put', b + '/redirect-uris', URIS),
            ('put', b + '/post-logout-redirect-uris', URIS),
            ('put', b + '/access-groups', {'ids': []}),
            ('get', b + '/roles', None),
            ('post', b + '/roles', {'key': f'k{next(self.counter)}', 'name': 'K'}),
            ('patch', f'{b}/roles/{self.role.id}', {'name': 'N'}),
            ('put', f'{b}/roles/{self.role.id}/assignments', {}),
            ('delete', b + '/logo', None),
        ]

    def test_anonymous_gets_401_everywhere(self):
        self.as_(None)
        for m, p, d in self.endpoints() + [('get', '/api/apps', None)]:
            self.assertEqual(self.call(m, p, d).status_code, 401, (m, p))

    def test_admin_and_owner_can_manage(self):
        for user in (self.admin, self.owner):
            self.as_(user)
            for m, p, d in self.endpoints():
                self.assertIn(self.call(m, p, d).status_code, (200, 201), (user.username, m, p))

    def test_other_user_gets_404_everywhere(self):
        self.as_(self.other)
        for m, p, d in self.endpoints():
            self.assertEqual(self.call(m, p, d).status_code, 404, (m, p))
        # unknown app is indistinguishable
        self.assertEqual(self.call('get', '/api/apps/nope').status_code, 404)

    def test_owner_cannot_touch_foreign_app_or_role(self):
        self.as_(self.owner)
        for m, p, d in self.endpoints('cid-Foreign'):
            if '/roles/' in p:
                continue
            self.assertEqual(self.call(m, p, d).status_code, 404, (m, p))
        # role of own app addressed through another app → 404
        r = self.call('patch', f'/api/apps/cid-Foreign/roles/{self.role.id}', {'name': 'x'})
        self.assertEqual(r.status_code, 404)
        self.role.refresh_from_db()
        self.assertEqual(self.role.name, 'Editor')

    def test_admin_only_endpoints(self):
        body = {'display_name': 'New', 'redirect_uris': ['https://n.example.com/cb']}
        for user, expected in ((self.owner, 403), (self.other, 403), (self.admin, 201)):
            self.as_(user)
            self.assertEqual(self.call('post', '/api/apps', body).status_code, expected)
        self.as_(self.owner)
        self.assertEqual(self.call('put', '/api/apps/cid-Mine/owners', {'user_subs': []}).status_code, 403)
        self.assertEqual(self.call('delete', '/api/apps/cid-Foreign').status_code, 404)
        self.as_(self.other)
        self.assertEqual(self.call('delete', '/api/apps/cid-Mine').status_code, 404)
        self.as_(self.admin)
        self.assertEqual(
            self.call(
                'put', '/api/apps/cid-Mine/owners', {'user_subs': [str(self.other.sub)]}
            ).status_code,
            200,
        )
        self.assertEqual(self.call('delete', '/api/apps/cid-Mine').status_code, 204)
        self.assertFalse(Client.objects.filter(pk='cid-Mine').exists())

    def test_list_is_filtered(self):
        self.as_(self.admin)
        self.assertEqual(len(self.call('get', '/api/apps').json()), 2)
        self.as_(self.owner)
        self.assertEqual([a['id'] for a in self.call('get', '/api/apps').json()], ['cid-Mine'])
        self.as_(self.other)
        self.assertEqual(self.call('get', '/api/apps').json(), [])

    def test_user_lookup_only_for_managers(self):
        mfa_user('alice', 'alice-search@x.de').groups.clear()
        url = '/api/apps/user-lookup?q=alice-search'
        for user, expected in ((self.admin, 200), (self.owner, 200), (self.other, 404)):
            self.as_(user)
            self.assertEqual(self.call('get', url).status_code, expected)
        self.as_(self.owner)
        found = self.call('get', url).json()
        self.assertEqual([u['email'] for u in found], ['alice-search@x.de'])
        self.assertEqual(set(found[0]), {'sub', 'email', 'display_name', 'avatar_url'})
        self.assertEqual(self.call('get', '/api/apps/user-lookup?q=a').json(), [])
        self.client.logout()
        self.assertEqual(self.call('get', url).status_code, 401)

    def test_group_lookup_only_for_managers(self):
        for user, expected in ((self.admin, 200), (self.owner, 200), (self.other, 404)):
            self.as_(user)
            self.assertEqual(self.call('get', '/api/apps/group-lookup').status_code, expected)
        self.as_(self.owner)
        self.assertIn('G', [g['name'] for g in self.call('get', '/api/apps/group-lookup').json()])

    def test_me_reports_manages_apps(self):
        for user, expected in ((self.admin, True), (self.owner, True), (self.other, False)):
            self.as_(user)
            self.assertEqual(self.call('get', '/api/auth/me').json()['manages_apps'], expected)

    def test_chepri_admins_group_has_permission(self):
        self.assertTrue(self.admin.has_perm('apps_registry.manage_all_clients'))
        self.assertFalse(self.owner.has_perm('apps_registry.manage_all_clients'))


@override_settings(MEDIA_ROOT=_MEDIA)
class AppApiTests(TestCase):
    def setUp(self):
        self.admin = mfa_user('admin', 'admin@x.de')
        self.admin.groups.add(Group.objects.get(name='Chepri-Admins'))
        fresh_login(self.client, self.admin)

    def post(self, path, data):
        import json

        return self.client.post(path, json.dumps(data), content_type='application/json')

    def put(self, path, data):
        import json

        return self.client.put(path, json.dumps(data), content_type='application/json')

    def test_secret_shown_once_and_stored_hashed(self):
        r = self.post('/api/apps', {'display_name': 'A'})
        self.assertEqual(r.status_code, 201)
        secret = r.json()['client_secret']
        self.assertTrue(secret)
        client = Client.objects.get(pk=r.json()['id'])
        self.assertNotEqual(client.secret, secret)
        self.assertTrue(client.check_secret(secret))
        self.assertNotIn('client_secret', self.client.get(f'/api/apps/{client.id}').json())
        r2 = self.post(f'/api/apps/{client.id}/rotate-secret', {})
        new = r2.json()['client_secret']
        client.refresh_from_db()
        self.assertTrue(client.check_secret(new))
        self.assertFalse(client.check_secret(secret))

    def test_public_client_has_no_secret_and_cannot_rotate(self):
        r = self.post('/api/apps', {'display_name': 'SPA', 'type': 'public'})
        self.assertIsNone(r.json()['client_secret'])
        self.assertEqual(self.post(f"/api/apps/{r.json()['id']}/rotate-secret", {}).status_code, 400)

    def test_client_is_hardened_by_default(self):
        c = Client.objects.get(pk=self.post('/api/apps', {'display_name': 'A'}).json()['id'])
        self.assertFalse(c.allow_uri_wildcards)
        self.assertEqual(c.get_response_types(), ['code'])
        self.assertEqual(c.get_grant_types(), ['authorization_code', 'refresh_token'])

    @override_settings(DEBUG=False)
    def test_uri_validation(self):
        app = self.post('/api/apps', {'display_name': 'A'}).json()['id']
        bad = [
            'http://app.example.com/cb',
            'http://localhost:3000/cb',
            'https://*.example.com/cb',
            'https://app.example.com/cb#frag',
            'https://app.example.com/a b',
            'https://app.example.com/cb\nhttps://evil.example.com',
            'https://user:pw@app.example.com/cb',
            'javascript:alert(1)',
            '/relative',
            'https://',
        ]
        for uri in bad:
            for path in ('redirect-uris', 'post-logout-redirect-uris'):
                r = self.put(f'/api/apps/{app}/{path}', {'uris': [uri]})
                self.assertEqual(r.status_code, 400, (path, uri))
        r = self.put(f'/api/apps/{app}/redirect-uris', {'uris': ['https://a.example.com/cb'] * 2})
        self.assertEqual(r.json()['uris'], ['https://a.example.com/cb'])
        self.assertEqual(
            Client.objects.get(pk=app).get_redirect_uris(), ['https://a.example.com/cb']
        )
        self.assertEqual(self.post('/api/apps', {'display_name': 'x', 'launch_url': 'http://x.de'}).status_code, 400)

    @override_settings(DEBUG=True)
    def test_localhost_allowed_only_in_debug(self):
        app = self.post('/api/apps', {'display_name': 'A'}).json()['id']
        r = self.put(f'/api/apps/{app}/redirect-uris', {'uris': ['http://localhost:3000/cb']})
        self.assertEqual(r.status_code, 200)
        r = self.put(f'/api/apps/{app}/redirect-uris', {'uris': ['http://evil.example.com/cb']})
        self.assertEqual(r.status_code, 400)

    def get(self, path):
        return self.client.get(path)

    def test_owners_round_trip_resolved_users(self):
        app = self.post('/api/apps', {'display_name': 'A'}).json()['id']
        other = mfa_user('o2', 'o2@x.de')
        r = self.put(f'/api/apps/{app}/owners', {'user_subs': [str(other.sub)]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['owners'][0]['email'], 'o2@x.de')
        self.assertNotIn('id', r.json()['owners'][0])
        self.assertEqual(self.get(f'/api/apps/{app}').json()['owners'][0]['sub'], str(other.sub))
        other.is_active = False
        other.save()
        r = self.put(f'/api/apps/{app}/owners', {'user_subs': [str(other.sub)]})
        self.assertEqual(r.status_code, 400)

    def test_roles_crud_and_assignments(self):
        app = self.post('/api/apps', {'display_name': 'A'}).json()['id']
        r = self.post(f'/api/apps/{app}/roles', {'key': 'admin', 'name': 'Admin'})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.post(f'/api/apps/{app}/roles', {'key': 'admin', 'name': 'x'}).status_code, 400)
        self.assertEqual(self.post(f'/api/apps/{app}/roles', {'key': 'a b', 'name': 'x'}).status_code, 422)
        rid = r.json()['id']
        g = Group.objects.create(name='G')
        r = self.put(
            f'/api/apps/{app}/roles/{rid}/assignments',
            {'user_subs': [str(self.admin.sub)], 'group_ids': [g.id]},
        )
        self.assertEqual([u['sub'] for u in r.json()['users']], [str(self.admin.sub)])
        self.assertEqual(r.json()['groups'], [{'id': g.id, 'name': 'G'}])
        unknown = {'user_subs': ['00000000-0000-4000-8000-000000000000']}
        self.assertEqual(
            self.put(f'/api/apps/{app}/roles/{rid}/assignments', unknown).status_code, 400
        )
        self.assertEqual(self.get(f'/api/apps/{app}/roles').json()[0]['users'][0]['email'], self.admin.email)
        self.assertEqual(self.client.delete(f'/api/apps/{app}/roles/{rid}').status_code, 204)

    def test_assignment_requires_exactly_one_target(self):
        from django.db import IntegrityError, transaction

        from .models import AppRoleAssignment

        profile = make_app('X')
        role = AppRole.objects.create(profile=profile, key='r', name='R')
        for kwargs in ({}, {'user': self.admin, 'group': Group.objects.create(name='Q')}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                AppRoleAssignment.objects.create(role=role, **kwargs)

    def test_logo_pipeline(self):
        app = self.post('/api/apps', {'display_name': 'A'}).json()['id']
        url = f'/api/apps/{app}/logo'
        big = png((1200, 600))
        r = self.client.post(url, {'file': SimpleUploadedFile('l.png', big, 'image/png')})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['logo_url'], url)
        self.client.logout()  # public
        r = self.client.get(url)
        self.assertEqual(r['Content-Type'], 'image/webp')
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')
        img = Image.open(io.BytesIO(r.content))
        self.assertEqual(img.format, 'WEBP')
        self.assertEqual(img.size, (512, 256))  # scaled to fit, not cropped
        fresh_login(self.client, self.admin)

    def test_logo_rejects_bad_input(self):
        app = self.post('/api/apps', {'display_name': 'A'}).json()['id']
        url = f'/api/apps/{app}/logo'
        svg = SimpleUploadedFile('l.png', b'<svg xmlns="http://www.w3.org/2000/svg"/>', 'image/png')
        self.assertEqual(self.client.post(url, {'file': svg}).status_code, 400)
        huge = SimpleUploadedFile('l.png', png() + b'0' * (1024 * 1024), 'image/png')
        self.assertEqual(self.client.post(url, {'file': huge}).status_code, 400)
        r = self.client.post(url, b'x', content_type='multipart/form-data; boundary=x',
                             CONTENT_LENGTH=str(5 * 1024 * 1024))
        self.assertEqual(r.status_code, 413)
        self.assertEqual(self.client.get(url).status_code, 404)


class OIDCIntegrationTests(OIDCTestBase):
    def setUp(self):
        super().setUp()
        self.profile = ClientProfile.objects.create(
            client=self.client_obj, display_name='Conf'
        )
        self.trainer = Group.objects.get(name='Trainer')

    def test_no_restriction_allows_everyone(self):
        self.get_code()

    def test_group_restriction_blocks_authorize(self):
        self.profile.restrict_to_groups.set([Group.objects.create(name='Other')])
        verifier, challenge = __import__('oidc.tests', fromlist=['x']).pkce_pair()
        r = self.authorize('confidential-app', challenge)
        self.assertEqual(r.status_code, 403)

    def test_group_member_allowed_authorize(self):
        self.profile.restrict_to_groups.set([self.trainer])
        self.get_code()

    def test_restriction_blocks_refresh_with_invalid_grant(self):
        self.profile.restrict_to_groups.set([self.trainer])
        code, verifier = self.get_code()
        r = self.token(
            grant_type='authorization_code', code=code,
            redirect_uri='https://app.example.com/callback', code_verifier=verifier,
        )
        refresh = r.json()['refresh_token']
        self.user.groups.remove(self.trainer)
        r = self.token(grant_type='refresh_token', refresh_token=refresh)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['error'], 'invalid_grant')
        self.assertTrue(Token.objects.filter(type=Token.Type.REFRESH_TOKEN).exists())

    def test_refresh_still_works_for_members(self):
        self.profile.restrict_to_groups.set([self.trainer])
        code, verifier = self.get_code()
        r = self.token(
            grant_type='authorization_code', code=code,
            redirect_uri='https://app.example.com/callback', code_verifier=verifier,
        )
        r = self.token(grant_type='refresh_token', refresh_token=r.json()['refresh_token'])
        self.assertEqual(r.status_code, 200, r.content)

    def test_roles_claim_direct_group_and_client_scoped(self):
        from allauth.idp.oidc.adapter import get_adapter

        from .models import AppRoleAssignment

        direct = AppRole.objects.create(profile=self.profile, key='direct', name='D')
        via_group = AppRole.objects.create(profile=self.profile, key='viagroup', name='G')
        unassigned = AppRole.objects.create(profile=self.profile, key='nobody', name='N')
        AppRoleAssignment.objects.create(role=direct, user=self.user)
        AppRoleAssignment.objects.create(role=via_group, group=self.trainer)
        AppRoleAssignment.objects.create(role=via_group, user=self.user)  # dedupe
        other = make_app('Other')
        foreign = AppRole.objects.create(profile=other, key='foreign', name='F')
        AppRoleAssignment.objects.create(role=foreign, user=self.user)
        roles = get_adapter().get_app_roles(self.user, self.client_obj)
        self.assertEqual(roles, ['direct', 'viagroup'])
        self.assertNotIn(unassigned.key, roles)
        self.assertEqual(get_adapter().get_app_roles(self.user, other.client), ['foreign'])


@override_settings(MEDIA_ROOT=_MEDIA)
class ConsentSettingsTests(TestCase):
    """Issue #26: consent switch (admins only to turn it off) and required scopes."""

    def setUp(self):
        import json

        self.json = json
        self.admin = mfa_user('admin', 'admin@x.de')
        self.admin.groups.add(Group.objects.get(name='Chepri-Admins'))
        self.owner = mfa_user('owner', 'owner@x.de')
        self.profile = make_app('A', owners=[self.owner])
        self.profile.client.scopes = 'openid\nprofile\nemail\ngroups\nroles\noffline_access'
        self.profile.client.save()
        self.url = f'/api/apps/{self.profile.client_id}'

    def patch(self, user, body):
        self.client.logout()
        fresh_login(self.client, user)
        return self.client.patch(self.url, self.json.dumps(body), content_type='application/json')

    def test_defaults_consent_required_and_no_required_scopes(self):
        self.client.logout()
        fresh_login(self.client, self.admin)
        data = self.client.get(self.url).json()
        self.assertTrue(data['require_consent'])
        self.assertEqual(data['required_scopes'], [])

    def test_admin_switches_consent_off_and_on(self):
        r = self.patch(self.admin, {'require_consent': False})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['require_consent'])
        self.profile.client.refresh_from_db()
        self.assertTrue(self.profile.client.skip_consent)
        self.assertTrue(self.patch(self.admin, {'require_consent': True}).json()['require_consent'])

    def test_owner_cannot_switch_consent_off_but_may_leave_it_off_or_on(self):
        self.assertEqual(self.patch(self.owner, {'require_consent': False}).status_code, 403)
        self.profile.client.refresh_from_db()
        self.assertFalse(self.profile.client.skip_consent)
        self.assertEqual(self.patch(self.owner, {'require_consent': True}).status_code, 200)
        self.patch(self.admin, {'require_consent': False})
        # saving the form unchanged (off → off) must not fail for the owner
        self.assertEqual(self.patch(self.owner, {'require_consent': False}).status_code, 200)

    def test_required_scopes_set_by_owner_normalized(self):
        r = self.patch(self.owner, {'required_scopes': ['roles', 'email', 'openid', 'email']})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['required_scopes'], ['email', 'roles'])  # canonical, openid implicit

    def test_unknown_required_scope_rejected(self):
        self.assertEqual(self.patch(self.owner, {'required_scopes': ['admin']}).status_code, 400)

    def test_foreign_user_gets_404(self):
        stranger = mfa_user('s', 's@x.de')
        self.assertEqual(self.patch(stranger, {'require_consent': True}).status_code, 404)

    def test_change_is_audited(self):
        from audit.models import AuditEvent

        self.patch(self.admin, {'require_consent': False, 'required_scopes': ['email']})
        event = AuditEvent.objects.filter(event_type='app_changed').latest('timestamp')
        self.assertEqual(sorted(event.data['fields']), ['require_consent', 'required_scopes'])


class DeveloperRoleTests(TestCase):
    """Role ``Chepri-Entwickler``: register apps, manage and delete only their own."""

    BODY = {'display_name': 'Dev App', 'redirect_uris': ['https://n.example.com/cb']}

    def setUp(self):
        self.dev = mfa_user('dev', 'dev@x.de')
        self.dev.groups.add(Group.objects.get(name='Chepri-Entwickler'))
        self.dev2 = mfa_user('dev2', 'dev2@x.de')
        self.dev2.groups.add(Group.objects.get(name='Chepri-Entwickler'))
        self.plain = mfa_user('plain', 'plain@x.de')

    def post(self, user, path='/api/apps', body=None):
        import json

        self.client.logout()
        fresh_login(self.client, user)
        return self.client.post(path, json.dumps(body or self.BODY), content_type='application/json')

    def test_developer_creates_app_and_becomes_owner(self):
        r = self.post(self.dev)
        self.assertEqual(r.status_code, 201)
        profile = ClientProfile.objects.get(client_id=r.json()['id'])
        self.assertEqual(list(profile.owners.all()), [self.dev])
        self.assertFalse(r.json()['can_manage_all'])
        self.assertTrue(r.json()['can_create'])

    def test_plain_user_cannot_create(self):
        self.assertEqual(self.post(self.plain).status_code, 403)

    def test_developer_sees_only_own_apps_and_can_delete_them(self):
        own = self.post(self.dev).json()['id']
        foreign = self.post(self.dev2).json()['id']
        self.client.logout()
        fresh_login(self.client, self.dev)
        ids = [a['id'] for a in self.client.get('/api/apps').json()]
        self.assertEqual(ids, [own])
        self.assertEqual(self.client.delete(f'/api/apps/{foreign}').status_code, 404)
        self.assertEqual(self.client.delete(f'/api/apps/{own}').status_code, 204)
        self.assertFalse(ClientProfile.objects.filter(client_id=own).exists())

    def test_developer_cannot_change_owners(self):
        import json

        own = self.post(self.dev).json()['id']
        r = self.client.put(
            f'/api/apps/{own}/owners', json.dumps({'user_subs': []}), content_type='application/json'
        )
        self.assertEqual(r.status_code, 403)

    def test_developer_gets_navigation_entry(self):
        self.client.logout()
        fresh_login(self.client, self.dev)
        self.assertTrue(self.client.get('/api/auth/me').json()['manages_apps'])
