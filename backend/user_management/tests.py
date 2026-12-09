import json
import time
import uuid

from accounts.testing import force_login, fresh_login, mfa_user
from allauth.idp.oidc.models import Client, Token
from allauth.mfa.models import Authenticator
from allauth.usersessions.models import UserSession
from apps_registry.models import AppRole, AppRoleAssignment, ClientProfile
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.test import TestCase
from django.utils import timezone

User = get_user_model()


def reauthenticate(client, user):
    session = client.session
    session['account_authentication_methods_user'] = str(user.pk)
    session['account_authentication_methods'] = [
        {'method': 'password', 'at': time.time(), 'username': user.username, 'reauthenticated': True}
    ]
    session.save()


class Base(TestCase):
    def setUp(self):
        self.admin = mfa_user('admin', 'admin@x.de')
        self.admin.groups.add(Group.objects.get(name='Chepri-Admins'))
        self.victim = mfa_user('victim', 'victim@x.de')
        self.plain = mfa_user('plain', 'plain@x.de')

    def as_(self, user):
        self.client.logout()
        fresh_login(self.client, user)

    def call(self, method, path, data=None):
        fn = getattr(self.client, method)
        if data is None:
            return fn(path)
        return fn(path, json.dumps(data), content_type='application/json')

    def grant(self, user, *codenames):
        for c in codenames:
            app, code = c.split('.')
            user.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=code))
        user = User.objects.get(pk=user.pk)  # drop perm cache
        return user


class PermissionMatrixTests(Base):
    def test_anonymous_and_plain_user_are_denied(self):
        sub = self.victim.sub
        calls = [
            ('get', '/api/users'),
            ('post', '/api/users', {'email': 'n@x.de'}),
            ('get', f'/api/users/{sub}'),
            ('patch', f'/api/users/{sub}', {'display_name': 'x'}),
            ('post', f'/api/users/{sub}/deactivate'),
            ('post', f'/api/users/{sub}/reset-mfa'),
            ('post', f'/api/users/{sub}/resend-verification'),
            ('delete', f'/api/users/{sub}'),
            ('get', '/api/groups'),
            ('post', '/api/groups', {'name': 'N'}),
            ('get', '/api/permissions'),
        ]
        for who in (None, self.plain):
            self.client.logout()
            if who:
                fresh_login(self.client, who)
            for c in calls:
                r = self.call(*c)
                self.assertIn(r.status_code, (401, 403), (who, c, r.status_code))

    def test_single_permission_grants_only_its_action(self):
        user = self.grant(self.plain, 'users.view_user')
        self.as_(user)
        self.assertEqual(self.call('get', '/api/users').status_code, 200)
        self.assertEqual(self.call('patch', f'/api/users/{self.victim.sub}', {'display_name': 'x'}).status_code, 403)
        self.assertEqual(self.call('delete', f'/api/users/{self.victim.sub}').status_code, 403)
        self.assertEqual(self.call('get', '/api/groups').status_code, 403)

    def test_non_admin_cannot_touch_admin_group(self):
        user = self.grant(self.plain, 'users.change_user', 'auth.change_group', 'users.add_user')
        self.as_(user)
        gid = Group.objects.get(name='Chepri-Admins').pk
        r = self.call('patch', f'/api/users/{self.victim.sub}', {'groups': [gid]})
        self.assertEqual(r.status_code, 403)
        r = self.call('put', f'/api/groups/{gid}/members', {'user_subs': [str(user.sub)]})
        self.assertEqual(r.status_code, 403)
        r = self.call('patch', f'/api/groups/{gid}', {'name': 'x'})
        self.assertEqual(r.status_code, 403)
        r = self.call('post', '/api/users', {'email': 'new@x.de', 'groups': [gid]})
        self.assertEqual(r.status_code, 403)

    def test_permissions_list_hides_internal_apps(self):
        self.as_(self.admin)
        labels = {p['app_label'] for p in self.call('get', '/api/permissions').json()}
        self.assertTrue(labels <= {'users', 'auth', 'apps_registry'}, labels)
        self.assertIn('apps_registry', labels)


class UserListTests(Base):
    def test_list_shape_search_and_pagination(self):
        g = Group.objects.create(name='Team')
        self.victim.groups.add(g)
        Authenticator.objects.create(user=self.victim, type=Authenticator.Type.WEBAUTHN, data={})
        client = Client(id='c1', name='A', type='confidential', redirect_uris='')
        client.set_secret('x')
        client.save()
        profile = ClientProfile.objects.create(client=client, display_name='App One')
        role = AppRole.objects.create(profile=profile, key='editor', name='Editor')
        AppRoleAssignment.objects.create(role=role, group=g)
        self.as_(self.admin)
        data = self.call('get', '/api/users?q=victim').json()
        self.assertEqual(data['total'], 1)
        u = data['items'][0]
        self.assertEqual(u['sub'], str(self.victim.sub))
        self.assertNotIn('id', u)
        self.assertTrue(u['email_verified'])
        self.assertEqual(sorted(u['mfa_methods']), ['totp', 'webauthn'])
        self.assertEqual(u['groups'][0]['name'], 'Team')
        self.assertEqual(u['app_roles'][0]['via'], 'Team')
        self.assertEqual(u['app_roles'][0]['app_id'], 'c1')
        page = self.call('get', '/api/users?page_size=1&page=2').json()
        self.assertEqual((len(page['items']), page['total']), (1, 3))


class CreateUserTests(Base):
    def test_create_sends_invitation_without_password(self):
        self.as_(self.admin)
        r = self.call('post', '/api/users', {'email': 'New@X.de', 'display_name': 'Neu'})
        self.assertEqual(r.status_code, 200, r.content)
        user = User.objects.get(email='New@X.de')
        self.assertFalse(user.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['New@X.de'])
        self.assertFalse(r.json()['email_verified'])

    def test_duplicate_and_invalid_email(self):
        self.as_(self.admin)
        self.assertEqual(self.call('post', '/api/users', {'email': 'VICTIM@x.de'}).status_code, 400)
        self.assertEqual(self.call('post', '/api/users', {'email': 'nope'}).status_code, 400)
        self.assertEqual(self.call('post', '/api/users', {'email': 'a@b.de', 'groups': [9999]}).status_code, 400)


class DeactivationTests(Base):
    def test_deactivate_ends_sessions_and_revokes_tokens(self):
        client = Client(id='c1', name='A', type='confidential', redirect_uris='')
        client.set_secret('x')
        client.save()
        Token.objects.create(type='rt', hash='h1', client=client, user=self.victim)
        Token.objects.create(type='at', hash='h2', client=client, user=self.victim)
        force_login(self.client, self.victim)
        key = self.client.session.session_key
        UserSession.objects.create(user=self.victim, ip='127.0.0.1', session_key=key, user_agent='t')
        self.as_(self.admin)
        r = self.call('post', f'/api/users/{self.victim.sub}/deactivate')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['is_active'])
        self.assertFalse(User.objects.get(pk=self.victim.pk).is_active)
        self.assertFalse(Token.objects.filter(user=self.victim).exists())
        self.assertFalse(UserSession.objects.filter(user=self.victim).exists())
        from django.contrib.sessions.models import Session

        self.assertFalse(Session.objects.filter(session_key=key).exists())

    def test_patch_is_active_false_also_deactivates(self):
        Token.objects.create(type='rt', hash='h1', user=self.victim)
        self.as_(self.admin)
        r = self.call('patch', f'/api/users/{self.victim.sub}', {'is_active': False})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Token.objects.filter(user=self.victim).exists())

    def test_cannot_deactivate_or_delete_self(self):
        self.as_(self.admin)
        self.assertEqual(self.call('post', f'/api/users/{self.admin.sub}/deactivate').status_code, 400)
        self.assertEqual(self.call('delete', f'/api/users/{self.admin.sub}').status_code, 400)

    def test_last_admin_protected(self):
        second = mfa_user('second', 'second@x.de')
        second.groups.add(Group.objects.get(name='Chepri-Admins'))
        gid = Group.objects.get(name='Chepri-Admins').pk
        self.as_(self.admin)
        # remove the second admin: fine; then the admin is last. Another admin is needed to act:
        self.assertEqual(self.call('patch', f'/api/users/{second.sub}', {'groups': []}).status_code, 200)
        # the only remaining admin cannot be removed from the group, deactivated or deleted
        self.assertEqual(self.call('patch', f'/api/users/{self.admin.sub}', {'groups': []}).status_code, 400)
        self.assertEqual(self.call('put', f'/api/groups/{gid}/members', {'user_subs': []}).status_code, 400)
        self.assertEqual(self.call('delete', f'/api/groups/{gid}').status_code, 400)
        self.assertTrue(User.objects.get(pk=self.admin.pk).groups.filter(pk=gid).exists())

    def test_last_admin_cannot_be_removed_by_other_user_with_perms(self):
        user = self.grant(self.plain, 'users.change_user', 'users.delete_user')
        user.groups.add(Group.objects.get(name='Chepri-Admins'))  # is admin, so allowed to act
        user.groups.remove(Group.objects.get(name='Chepri-Admins'))
        self.admin.refresh_from_db()
        self.as_(user)
        # admin is the last active admin; non-admin may not modify membership at all
        gid = Group.objects.get(name='Chepri-Admins').pk
        self.assertEqual(self.call('patch', f'/api/users/{self.admin.sub}', {'groups': []}).status_code, 403)
        self.assertEqual(self.call('post', f'/api/users/{self.admin.sub}/deactivate').status_code, 403)
        self.assertEqual(self.call('delete', f'/api/users/{self.admin.sub}').status_code, 403)
        self.assertTrue(self.admin.groups.filter(pk=gid).exists())


class ResetMfaTests(Base):
    def test_requires_reauthentication(self):
        self.as_(self.admin)
        r = self.call('post', f'/api/users/{self.victim.sub}/reset-mfa')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()['detail'], 'reauth_required')
        self.assertTrue(Authenticator.objects.filter(user=self.victim).exists())

    def test_reset_after_reauth(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        r = self.call('post', f'/api/users/{self.victim.sub}/reset-mfa')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['mfa_methods'], [])
        self.assertFalse(Authenticator.objects.filter(user=self.victim).exists())

    def test_cannot_reset_self_and_needs_permission(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        self.assertEqual(self.call('post', f'/api/users/{self.admin.sub}/reset-mfa').status_code, 400)
        self.as_(self.plain)
        reauthenticate(self.client, self.plain)
        self.assertEqual(self.call('post', f'/api/users/{self.victim.sub}/reset-mfa').status_code, 403)


class ResendAndGroupTests(Base):
    def test_resend_invitation(self):
        self.as_(self.admin)
        r = self.call('post', f'/api/users/{self.victim.sub}/resend-verification')
        self.assertEqual(r.status_code, 204)
        self.assertEqual(len(mail.outbox), 1)

    def test_unknown_sub_404(self):
        self.as_(self.admin)
        self.assertEqual(self.call('get', f'/api/users/{uuid.uuid4()}').status_code, 404)

    def test_group_crud_and_members(self):
        self.as_(self.admin)
        perm = Permission.objects.get(codename='view_user', content_type__app_label='users')
        bad = Permission.objects.get(codename='view_session')
        r = self.call('post', '/api/groups', {'name': 'Team', 'permissions': [perm.pk, bad.pk]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([p['codename'] for p in r.json()['permissions']], ['view_user'])
        gid = r.json()['id']
        self.assertEqual(self.call('post', '/api/groups', {'name': 'team'}).status_code, 400)
        r = self.call('put', f'/api/groups/{gid}/members', {'user_subs': [str(self.victim.sub)]})
        self.assertEqual(r.json()['members_count'], 1)
        members = self.call('get', f'/api/groups/{gid}/members').json()
        self.assertEqual(members[0]['sub'], str(self.victim.sub))
        self.assertEqual(self.call('put', f'/api/groups/{gid}/members', {'user_subs': [str(uuid.uuid4())]}).status_code, 400)
        self.assertEqual(self.call('delete', f'/api/groups/{gid}').status_code, 204)


class AdminFullManagementTests(Base):
    """Issue #25: e-mail addresses, authenticators, forced password reset, avatar, username."""

    def u(self, user, tail=''):
        return f'/api/users/{user.sub}{tail}'

    def test_all_new_endpoints_denied_without_permission(self):
        sub = self.victim.sub
        calls = [
            ('get', f'/api/users/{sub}/emails'),
            ('post', f'/api/users/{sub}/emails', {'email': 'n@x.de'}),
            ('post', f'/api/users/{sub}/emails/1/verify'),
            ('post', f'/api/users/{sub}/emails/1/primary'),
            ('delete', f'/api/users/{sub}/emails/1'),
            ('get', f'/api/users/{sub}/authenticators'),
            ('delete', f'/api/users/{sub}/authenticators/1'),
            ('post', f'/api/users/{sub}/force-password-reset'),
            ('post', f'/api/users/{sub}/avatar/remove'),
        ]
        for who in (None, self.plain):
            self.client.logout()
            if who:
                fresh_login(self.client, who)
            for c in calls:
                self.assertIn(self.call(*c).status_code, (401, 403), (who, c))

    def test_sensitive_actions_need_reauth(self):
        self.as_(self.admin)
        for c in (
            ('post', self.u(self.victim, '/emails'), {'email': 'n@x.de'}),
            ('post', self.u(self.victim, '/force-password-reset')),
            ('delete', self.u(self.victim, '/authenticators/1')),
        ):
            r = self.call(*c)
            self.assertEqual(r.status_code, 401, c)
            self.assertEqual(r.json()['detail'], 'reauth_required')

    def test_email_lifecycle(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        r = self.call('post', self.u(self.victim, '/emails'), {'email': 'new@x.de'})
        self.assertEqual(r.status_code, 200)
        new = next(e for e in r.json() if e['email'] == 'new@x.de')
        self.assertFalse(new['verified'])
        # unverified cannot become primary
        r = self.call('post', self.u(self.victim, f'/emails/{new["id"]}/primary'))
        self.assertEqual(r.status_code, 400)
        self.call('post', self.u(self.victim, f'/emails/{new["id"]}/verify'))
        mail.outbox.clear()
        r = self.call('post', self.u(self.victim, f'/emails/{new["id"]}/primary'))
        self.assertEqual(r.status_code, 200)
        self.victim.refresh_from_db()
        self.assertEqual(self.victim.email, 'new@x.de')
        self.assertEqual([m.to for m in mail.outbox], [['victim@x.de']])  # notice to the old address
        # duplicates rejected, primary not deletable, old address deletable
        self.assertEqual(
            self.call('post', self.u(self.victim, '/emails'), {'email': 'NEW@x.de'}).status_code, 400
        )
        self.assertEqual(
            self.call('delete', self.u(self.victim, f'/emails/{new["id"]}')).status_code, 400
        )
        old = next(e for e in self.call('get', self.u(self.victim, '/emails')).json() if not e['primary'])
        self.assertEqual(self.call('delete', self.u(self.victim, f'/emails/{old["id"]}')).status_code, 200)

    def test_email_of_other_user_is_404(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        foreign = self.plain.emailaddress_set.first()
        self.assertEqual(
            self.call('delete', self.u(self.victim, f'/emails/{foreign.pk}')).status_code, 404
        )

    def test_remove_single_authenticator(self):
        self.as_(self.admin)
        auth = Authenticator.objects.get(user=self.victim, type='totp')
        listed = self.call('get', self.u(self.victim, '/authenticators')).json()
        self.assertIn('totp', {a['type'] for a in listed})
        reauthenticate(self.client, self.admin)
        mail.outbox.clear()
        self.assertEqual(
            self.call('delete', self.u(self.victim, f'/authenticators/{auth.pk}')).status_code, 204
        )
        self.assertFalse(Authenticator.objects.filter(pk=auth.pk).exists())
        self.assertEqual(len(mail.outbox), 1)
        # recovery codes are not removable one by one
        rc = Authenticator.objects.filter(user=self.victim, type='recovery_codes').first()
        if rc:
            self.assertEqual(
                self.call('delete', self.u(self.victim, f'/authenticators/{rc.pk}')).status_code, 404
            )

    def test_force_password_reset(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        mail.outbox.clear()
        r = self.call('post', self.u(self.victim, '/force-password-reset'))
        self.assertEqual(r.status_code, 204)
        self.victim.refresh_from_db()
        self.assertFalse(self.victim.has_usable_password())
        self.assertGreaterEqual(len(mail.outbox), 1)

    def test_not_against_self_and_admin_protected(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        self.assertEqual(
            self.call('post', self.u(self.admin, '/force-password-reset')).status_code, 400
        )
        helper = self.grant(self.plain, 'users.change_user')
        self.as_(helper)
        reauthenticate(self.client, helper)
        self.assertEqual(
            self.call('post', self.u(self.admin, '/force-password-reset')).status_code, 403
        )

    def test_username_change_and_conflict(self):
        self.as_(self.admin)
        r = self.call('patch', self.u(self.victim), {'username': 'new.name'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['username'], 'new.name')
        self.assertEqual(
            self.call('patch', self.u(self.victim), {'username': 'PLAIN'}).status_code, 400
        )
        self.assertEqual(
            self.call('patch', self.u(self.victim), {'username': 'bad name!'}).status_code, 400
        )

    def test_avatar_removal_and_readonly_flags(self):
        self.as_(self.admin)
        r = self.call('post', self.u(self.victim, '/avatar/remove'))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()['avatar_url'])
        body = self.call('get', self.u(self.victim)).json()
        self.assertFalse(body['is_superuser'])
        # is_staff / is_superuser cannot be set through the API
        self.call('patch', self.u(self.victim), {'is_staff': True, 'is_superuser': True})
        self.victim.refresh_from_db()
        self.assertFalse(self.victim.is_staff or self.victim.is_superuser)


class AdminAccountProtectionTests(Base):
    """Issue #28: delegated rights must never reach Chepri-Admin accounts (active or not)."""

    def setUp(self):
        super().setUp()
        self.admin2 = mfa_user('admin2', 'admin2@x.de')
        self.admin2.groups.add(Group.objects.get(name='Chepri-Admins'))
        self.helpdesk = self.grant(
            mfa_user('help', 'help@x.de'), 'users.view_user', 'users.change_user', 'users.delete_user'
        )

    def _calls(self, sub):
        return [
            ('post', f'/api/users/{sub}/reset-mfa'),
            ('post', f'/api/users/{sub}/deactivate'),
            ('patch', f'/api/users/{sub}', {'is_active': True}),
            ('patch', f'/api/users/{sub}', {'display_name': 'x'}),
            ('post', f'/api/users/{sub}/resend-verification'),
            ('post', f'/api/users/{sub}/emails', {'email': 'evil@attacker.test'}),
            ('post', f'/api/users/{sub}/force-password-reset'),
            ('get', f'/api/users/{sub}/emails'.replace('get', 'get')),
            ('delete', f'/api/users/{sub}/sessions'),
            ('delete', f'/api/users/{sub}/grants/abc'),
            ('delete', f'/api/users/{sub}'),
        ]

    def _assert_denied(self):
        self.as_(self.helpdesk)
        reauthenticate(self.client, self.helpdesk)
        for call in self._calls(self.admin2.sub):
            r = self.call(*call)
            if call[0] == 'get':
                continue
            self.assertEqual(r.status_code, 403, call)
        self.admin2.refresh_from_db()
        self.assertTrue(Authenticator.objects.filter(user=self.admin2).exists())

    def test_active_admin_is_protected(self):
        self._assert_denied()
        self.assertTrue(User.objects.filter(pk=self.admin2.pk).exists())

    def test_deactivated_admin_is_protected(self):
        self.admin2.is_active = False
        self.admin2.save()
        self._assert_denied()
        self.admin2.refresh_from_db()
        self.assertFalse(self.admin2.is_active)

    def test_admin_may_still_manage_admin_and_others_are_notified(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        mail.outbox.clear()
        self.assertEqual(self.call('post', f'/api/users/{self.admin2.sub}/reset-mfa').status_code, 200)
        self.assertTrue(mail.outbox)
        self.assertEqual(self.call('post', f'/api/users/{self.admin2.sub}/deactivate').status_code, 200)
        r = self.call('patch', f'/api/users/{self.admin2.sub}', {'is_active': True})
        self.assertEqual(r.status_code, 200)

    def test_helpdesk_still_manages_normal_users(self):
        self.as_(self.helpdesk)
        reauthenticate(self.client, self.helpdesk)
        self.assertEqual(self.call('post', f'/api/users/{self.victim.sub}/reset-mfa').status_code, 200)
        self.assertEqual(self.call('post', f'/api/users/{self.victim.sub}/deactivate').status_code, 200)


class PrivilegedAccountProtectionTests(Base):
    """Issue #28 (Rest): accounts holding privileged rights are protected like Chepri-Admins."""

    def setUp(self):
        super().setUp()
        self.helpdesk = self.grant(
            mfa_user('help', 'help@x.de'), 'users.view_user', 'users.change_user', 'users.delete_user'
        )
        self.targets = {}
        grp = Group.objects.create(name='AppManagers')
        grp.permissions.add(
            Permission.objects.get(content_type__app_label='apps_registry', codename='manage_all_clients')
        )
        via_group = mfa_user('appmgr', 'appmgr@x.de')
        via_group.groups.add(grp)
        self.targets['group'] = via_group
        self.targets['direct'] = self.grant(mfa_user('ua', 'ua@x.de'), 'users.change_user')
        su = mfa_user('su', 'su@x.de')
        su.is_superuser = True
        su.save()
        self.targets['superuser'] = su

    def _assert_denied(self, target):
        self.as_(self.helpdesk)
        reauthenticate(self.client, self.helpdesk)
        sub = target.sub
        for call in (
            ('post', f'/api/users/{sub}/reset-mfa'),
            ('post', f'/api/users/{sub}/emails', {'email': 'evil@attacker.test'}),
            ('post', f'/api/users/{sub}/force-password-reset'),
            ('post', f'/api/users/{sub}/avatar/remove'),
            ('post', f'/api/users/{sub}/deactivate'),
            ('patch', f'/api/users/{sub}', {'display_name': 'x'}),
            ('get', f'/api/users/{sub}/emails'),
            ('get', f'/api/users/{sub}/authenticators'),
        ):
            self.assertEqual(self.call(*call).status_code, 403, (target.username, call))
        self.assertTrue(Authenticator.objects.filter(user=target).exists())

    def test_privileged_accounts_protected_active(self):
        for target in self.targets.values():
            self._assert_denied(target)

    def test_privileged_accounts_protected_when_deactivated(self):
        for target in self.targets.values():
            target.is_active = False
            target.save()
            self._assert_denied(target)

    def test_admin_may_manage_and_admins_are_notified(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        mail.outbox.clear()
        sub = self.targets['group'].sub
        self.assertEqual(self.call('post', f'/api/users/{sub}/reset-mfa').status_code, 200)
        self.assertTrue(mail.outbox)

    def test_unprivileged_target_still_manageable(self):
        self.as_(self.helpdesk)
        reauthenticate(self.client, self.helpdesk)
        self.assertEqual(self.call('post', f'/api/users/{self.victim.sub}/avatar/remove').status_code, 200)
        self.assertEqual(self.call('get', f'/api/users/{self.victim.sub}/emails').status_code, 200)


class GroupEscalationTests(Base):
    """Issue #30: delegated rights must not lead to Chepri-Admin via groups."""

    def setUp(self):
        super().setUp()
        self.priv = Group.objects.create(name='Priv')
        self.priv.permissions.add(
            Permission.objects.get(content_type__app_label='apps_registry', codename='manage_all_clients')
        )
        self.dev = Group.objects.create(name='Devs')
        self.dev.permissions.add(
            Permission.objects.get(content_type__app_label='apps_registry', codename='create_clients')
        )
        self.helpdesk = self.grant(
            mfa_user('help', 'help@x.de'), 'users.view_user', 'users.change_user', 'users.add_user'
        )
        self.gm = self.grant(
            mfa_user('gm', 'gm@x.de'), 'auth.view_group', 'auth.change_group', 'auth.add_group'
        )

    def _perm_id(self, app, code):
        return Permission.objects.get(content_type__app_label=app, codename=code).pk

    def test_change_user_cannot_self_assign_privileged_group(self):
        self.as_(self.helpdesk)
        r = self.call('patch', f'/api/users/{self.helpdesk.sub}', {'groups': [self.priv.pk]})
        self.assertEqual(r.status_code, 403)
        r = self.call('patch', f'/api/users/{self.victim.sub}', {'groups': [self.priv.pk]})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(self.helpdesk.groups.exists() or self.victim.groups.exists())

    def test_cannot_assign_group_with_rights_actor_lacks_or_to_self(self):
        self.as_(self.helpdesk)
        r = self.call('patch', f'/api/users/{self.victim.sub}', {'groups': [self.dev.pk]})
        self.assertEqual(r.status_code, 403)  # helpdesk lacks create_clients
        helpdesk = self.grant(self.helpdesk, 'apps_registry.create_clients')
        self.as_(helpdesk)
        self.assertEqual(
            self.call('patch', f'/api/users/{self.victim.sub}', {'groups': [self.dev.pk]}).status_code, 200
        )
        self.assertEqual(
            self.call('patch', f'/api/users/{helpdesk.sub}', {'groups': [self.dev.pk]}).status_code, 403
        )

    def test_add_user_cannot_create_into_privileged_group(self):
        self.as_(self.helpdesk)
        r = self.call('post', '/api/users', {'email': 'n@x.de', 'groups': [self.priv.pk]})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(User.objects.filter(email='n@x.de').exists())

    def test_change_group_cannot_escalate_own_group(self):
        own = Group.objects.create(name='Own')
        self.gm.groups.add(own)
        self.as_(self.gm)
        for code in (('apps_registry', 'manage_all_clients'), ('users', 'change_user')):
            r = self.call('patch', f'/api/groups/{own.pk}', {'permissions': [self._perm_id(*code)]})
            self.assertEqual(r.status_code, 403)
        self.assertEqual(self.call('patch', f'/api/groups/{self.priv.pk}', {'name': 'x'}).status_code, 403)
        r = self.call('post', '/api/groups', {'name': 'New', 'permissions': [self._perm_id('users', 'change_user')]})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(own.permissions.exists())

    def test_set_members_privileged_or_self_denied(self):
        self.as_(self.gm)
        r = self.call('put', f'/api/groups/{self.priv.pk}/members', {'user_subs': [str(self.gm.sub)]})
        self.assertEqual(r.status_code, 403)
        r = self.call('put', f'/api/groups/{self.dev.pk}/members', {'user_subs': [str(self.victim.sub)]})
        self.assertEqual(r.status_code, 403)  # gm lacks create_clients
        self.assertFalse(self.priv.user_set.exists())

    def test_admin_may_still_do_everything(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        self.assertEqual(
            self.call('patch', f'/api/users/{self.victim.sub}', {'groups': [self.priv.pk]}).status_code, 200
        )
        r = self.call('put', f'/api/groups/{self.dev.pk}/members', {'user_subs': [str(self.victim.sub)]})
        self.assertEqual(r.status_code, 200)
        r = self.call('patch', f'/api/groups/{self.dev.pk}', {'permissions': [self._perm_id('users', 'change_user')]})
        self.assertEqual(r.status_code, 200)


class AppBoundGroupTests(Base):
    """Issue #30 (review): groups that carry app roles/access are not freely assignable, and an
    access group in use cannot be deleted (it would open the app for everybody)."""

    def setUp(self):
        super().setUp()
        from apps_registry.models import AppRole, AppRoleAssignment, ClientProfile
        from allauth.idp.oidc.models import Client

        self.helpdesk = self.grant(
            mfa_user('help', 'help@x.de'), 'users.view_user', 'users.add_user', 'users.change_user'
        )
        client = Client.objects.create(
            id='crm', name='crm', type='confidential', scopes='openid', grant_types='authorization_code',
            redirect_uris='https://crm.example.com/cb',
        )
        self.profile = ClientProfile.objects.create(client=client, display_name='CRM')
        self.crm_admins = Group.objects.create(name='CRM-Admins')
        role = AppRole.objects.create(profile=self.profile, key='admin', name='Admin')
        AppRoleAssignment.objects.create(role=role, group=self.crm_admins)
        self.access = Group.objects.create(name='ERP-Users')
        self.profile.restrict_to_groups.add(self.access)

    def test_role_group_not_assignable_by_helpdesk(self):
        self.as_(self.helpdesk)
        for group in (self.crm_admins, self.access):
            r = self.call('post', '/api/users', {'email': f'p{group.pk}@attacker.test', 'groups': [group.pk]})
            self.assertEqual(r.status_code, 403, group.name)
            r = self.call('patch', f'/api/users/{self.victim.sub}', {'groups': [group.pk]})
            self.assertEqual(r.status_code, 403, group.name)
        self.assertFalse(self.victim.groups.exists())

    def test_owner_with_user_rights_may_assign(self):
        self.profile.owners.add(self.helpdesk)
        self.as_(self.helpdesk)
        r = self.call('patch', f'/api/users/{self.victim.sub}', {'groups': [self.crm_admins.pk]})
        self.assertEqual(r.status_code, 200)

    def test_admin_may_assign(self):
        self.as_(self.admin)
        r = self.call('patch', f'/api/users/{self.victim.sub}', {'groups': [self.crm_admins.pk]})
        self.assertEqual(r.status_code, 200)

    def test_group_without_app_binding_stays_assignable(self):
        free = Group.objects.create(name='Free')
        self.as_(self.helpdesk)
        r = self.call('patch', f'/api/users/{self.victim.sub}', {'groups': [free.pk]})
        self.assertEqual(r.status_code, 200)

    def test_access_group_in_use_cannot_be_deleted(self):
        deleter = self.grant(mfa_user('del', 'del@x.de'), 'auth.view_group', 'auth.delete_group')
        for actor in (deleter, self.admin):
            self.as_(actor)
            r = self.call('delete', f'/api/groups/{self.access.pk}')
            self.assertEqual(r.status_code, 400, actor.username)
            self.assertTrue(Group.objects.filter(pk=self.access.pk).exists())
        from apps_registry.perms import user_may_access

        self.assertFalse(user_may_access(self.plain, self.profile))
        free = Group.objects.create(name='Free')
        self.as_(deleter)
        self.assertEqual(self.call('delete', f'/api/groups/{free.pk}').status_code, 204)


class OwnerAndDeveloperProtectionTests(Base):
    """Issue #28 (review): app owners and developers are protected accounts, reads included."""

    def setUp(self):
        super().setUp()
        from allauth.idp.oidc.models import Client
        from apps_registry.models import ClientProfile

        self.helpdesk = self.grant(
            mfa_user('help', 'help@x.de'), 'users.view_user', 'users.change_user'
        )
        self.owner = mfa_user('owner', 'owner@x.de')
        client = Client.objects.create(
            id='crm', name='crm', type='confidential', scopes='openid',
            grant_types='authorization_code', redirect_uris='https://crm.example.com/cb',
        )
        ClientProfile.objects.create(client=client, display_name='CRM').owners.add(self.owner)
        self.dev = self.grant(mfa_user('dev', 'dev@x.de'), 'apps_registry.create_clients')

    def test_owner_and_developer_cannot_be_taken_over_by_helpdesk(self):
        self.as_(self.helpdesk)
        reauthenticate(self.client, self.helpdesk)
        for target in (self.owner, self.dev):
            sub = target.sub
            for call in (
                ('post', f'/api/users/{sub}/reset-mfa'),
                ('post', f'/api/users/{sub}/emails', {'email': 'evil@attacker.test'}),
                ('post', f'/api/users/{sub}/force-password-reset'),
                ('get', f'/api/users/{sub}/sessions'),
                ('get', f'/api/users/{sub}/grants'),
                ('get', f'/api/users/{sub}/emails'),
            ):
                self.assertEqual(self.call(*call).status_code, 403, (target.username, call))
        self.assertTrue(Authenticator.objects.filter(user=self.owner).exists())

    def test_group_members_cannot_smuggle_in_privileged_accounts(self):
        free = Group.objects.create(name='Free')
        manager = self.grant(
            mfa_user('gm', 'gm@x.de'), 'auth.view_group', 'auth.change_group', 'users.view_user'
        )
        self.as_(manager)
        r = self.call('put', f'/api/groups/{free.pk}/members', {'user_subs': [str(self.owner.sub)]})
        self.assertEqual(r.status_code, 403)
        r = self.call('put', f'/api/groups/{free.pk}/members', {'user_subs': [str(self.victim.sub)]})
        self.assertEqual(r.status_code, 200)

    def test_admin_may_still_manage_owner(self):
        self.as_(self.admin)
        reauthenticate(self.client, self.admin)
        self.assertEqual(self.call('post', f'/api/users/{self.owner.sub}/reset-mfa').status_code, 200)
