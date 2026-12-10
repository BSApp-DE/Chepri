import logging
import uuid

from allauth.account.adapter import get_adapter
from accounts.mails import mail_kind
from allauth.account.internal.flows.password_reset import request_password_reset
from allauth.account.internal.flows.reauthentication import (
    did_recently_reauthenticate,
    get_reauthentication_flows,
)
from allauth.account.models import EmailAddress
from allauth.idp.oidc.models import Token
from oidc.models import ConsentGrant
from allauth.mfa.models import Authenticator
from allauth.usersessions.models import UserSession
from apps_registry.models import ADMIN_GROUP, AppRoleAssignment
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from ninja.errors import HttpError
from ninja_extra import api_controller, route
from users.api import avatar_url

from accounts.auth import session_auth

from .perms import (
    active_admin_count,
    admin_group,
    is_active_admin,
    is_privileged_account,
    is_chepri_admin,
    require_can_assign_group,
    require_can_change_memberships,
    require_can_edit_group,
    require_can_grant_permissions,
    require_can_manage_account,
    require_perm,
)
from .schemas import (
    CreateGroupSchema,
    CreateUserSchema,
    GroupDetailSchema,
    MembersInSchema,
    MemberSchema,
    PermissionSchema,
    UpdateGroupSchema,
    UpdateUserAdminSchema,
    UserAdminSchema,
    UserPageSchema,
)

from audit import notifications
from audit.models import AuditEvent
from audit.service import record
from backchannel.service import notify_user

User = get_user_model()
audit = logging.getLogger('chepri.audit')
T = AuditEvent.Type

MAX_PAGE_SIZE = 100
LOCALES = {code for code, _ in User.LOCALE_CHOICES}
MFA_ORDER = {
    Authenticator.Type.TOTP: 'totp',
    Authenticator.Type.WEBAUTHN: 'webauthn',
    Authenticator.Type.RECOVERY_CODES: 'recovery_codes',
}
# Only these permissions are assignable to groups (no allauth/oidc/session internals).
ASSIGNABLE = (
    Q(content_type__app_label='users', content_type__model='user')
    | Q(content_type__app_label='auth', content_type__model='group')
    | Q(
        content_type__app_label='apps_registry',
        codename__in=('manage_all_clients', 'create_clients'),
    )
)


# ── helpers ──────────────────────────────────────────────────────────────────


def _users_to_dicts(users, viewer) -> list[dict]:
    ids = [u.pk for u in users]
    verified = set(
        EmailAddress.objects.filter(user_id__in=ids, verified=True, primary=True).values_list(
            'user_id', flat=True
        )
    )
    mfa: dict[int, set] = {}
    for uid, typ in Authenticator.objects.filter(user_id__in=ids).values_list('user_id', 'type'):
        if typ in MFA_ORDER:
            mfa.setdefault(uid, set()).add(MFA_ORDER[typ])
    group_ids: dict[int, list[int]] = {}
    for u in users:
        group_ids[u.pk] = [g.pk for g in u.groups.all()]
    all_group_ids = {gid for gids in group_ids.values() for gid in gids}
    roles: dict[int, list[dict]] = {}
    assignments = (
        AppRoleAssignment.objects.filter(
            Q(user_id__in=ids) | Q(group_id__in=all_group_ids)
        )
        .select_related('role__profile', 'group')
        .order_by('role__profile__display_name', 'role__key')
    )
    for a in assignments:
        targets = [a.user_id] if a.user_id else [u for u, g in group_ids.items() if a.group_id in g]
        for uid in targets:
            if uid not in ids:
                continue
            roles.setdefault(uid, []).append(
                {
                    'app_id': str(a.role.profile.client_id),
                    'app_name': a.role.profile.display_name,
                    'role_key': a.role.key,
                    'role_name': a.role.name,
                    'via': 'user' if a.user_id else a.group.name,
                }
            )
    return [
        {
            'sub': u.sub,
            'username': u.username,
            'email': u.email,
            'email_verified': u.pk in verified,
            'display_name': u.display_name,
            'first_name': u.first_name,
            'last_name': u.last_name,
            'locale': u.locale,
            'avatar_url': avatar_url(u),
            'is_active': u.is_active,
            'is_staff': u.is_staff,
            'is_superuser': u.is_superuser,
            'is_self': u.pk == viewer.pk,
            'groups': [{'id': g.pk, 'name': g.name} for g in u.groups.all()],
            'mfa_methods': sorted(mfa.get(u.pk, ())),
            'last_login': u.last_login,
            'date_joined': u.date_joined,
            'app_roles': roles.get(u.pk, []),
        }
        for u in users
    ]


def _one(user_pk, viewer) -> dict:
    user = User.objects.prefetch_related('groups').get(pk=user_pk)
    return _users_to_dicts([user], viewer)[0]


def _get_user(sub: uuid.UUID):
    try:
        return User.objects.prefetch_related('groups').get(sub=sub)
    except User.DoesNotExist:
        raise HttpError(404, 'User not found')


def _group_to_dict(group) -> dict:
    return {
        'id': group.id,
        'name': group.name,
        'permissions': [
            {
                'id': p.id,
                'name': p.name,
                'codename': p.codename,
                'app_label': p.content_type.app_label,
            }
            for p in group.permissions.select_related('content_type').all()
        ],
        'members_count': group.user_set.count(),
        'protected': group.name == ADMIN_GROUP,
    }


def _end_sessions_and_tokens(user, reason: str) -> None:
    notify_user(user, reason)  # before the tokens are gone: tells every app the user is in
    for s in UserSession.objects.filter(user=user):
        s.end()
    Token.objects.filter(user=user).delete()
    ConsentGrant.objects.filter(user=user).delete()  # remembered consent ends with the tokens


def _deactivate(request, user) -> None:
    if user.pk == request.user.pk:
        raise HttpError(400, 'cannot_deactivate_self')
    if is_active_admin(user) and active_admin_count(exclude_pk=user.pk) == 0:
        raise HttpError(400, 'last_admin')
    user.is_active = False
    user.save(update_fields=['is_active'])
    _end_sessions_and_tokens(user, 'user_deactivated')
    audit.info('user deactivated sub=%s by user=%s', user.sub, request.user.pk)
    record(T.USER_DEACTIVATED, request, actor=request.user, subject=user)


def _check_admin_group_change(request, user, new_ids: set[int]) -> None:
    """Membership of Chepri-Admins is privileged: admins only; the last active admin stays."""
    group = admin_group()
    if group is None:
        return
    had = user.groups.filter(pk=group.pk).exists()
    will = group.pk in new_ids
    if had == will:
        return
    if not is_chepri_admin(request.user):
        raise HttpError(403, 'Forbidden')
    if had and not will and user.is_active and active_admin_count(exclude_pk=user.pk) == 0:
        raise HttpError(400, 'last_admin')


def _valid_groups(ids: list[int]) -> list[Group]:
    groups = list(Group.objects.filter(pk__in=ids))
    if len(groups) != len(set(ids)):
        raise HttpError(400, 'unknown_group')
    return groups


def _send_invite(request, user, kind: str = 'invitation') -> None:
    """``kind`` ('invitation' | 'admin_reset') is chosen by the calling endpoint, never by input."""
    with mail_kind(kind):
        request_password_reset(request, user.email, [user], None)


# ── users ────────────────────────────────────────────────────────────────────


@api_controller('/users', tags=['Users'])
class UserController:

    @route.get('', response=UserPageSchema, auth=session_auth)
    def list_users(
        self, request, q: str = '', page: int = 1, page_size: int = 25, group: int | None = None
    ):
        require_perm(request, 'users.view_user')
        page_size = max(1, min(page_size, MAX_PAGE_SIZE))
        page = max(1, page)
        qs = User.objects.all()
        q = q.strip()[:100]
        if q:
            qs = qs.filter(
                Q(email__icontains=q)
                | Q(username__icontains=q)
                | Q(display_name__icontains=q)
                | Q(first_name__icontains=q)
                | Q(last_name__icontains=q)
            )
        if group is not None:
            qs = qs.filter(groups__pk=group)
        total = qs.count()
        start = (page - 1) * page_size
        users = list(
            qs.prefetch_related('groups').order_by('email', 'pk')[start : start + page_size]
        )
        return {
            'items': _users_to_dicts(users, request.user),
            'total': total,
            'page': page,
            'page_size': page_size,
        }

    @route.post('', response=UserAdminSchema, auth=session_auth)
    def create_user(self, request, data: CreateUserSchema):
        """Create an account without password; the user gets a link to set one (invitation)."""
        require_perm(request, 'users.add_user')
        email = data.email.strip()
        try:
            validate_email(email)
        except DjangoValidationError:
            raise HttpError(400, 'invalid_email')
        if User.objects.filter(email__iexact=email).exists() or EmailAddress.objects.filter(
            email__iexact=email
        ).exists():
            raise HttpError(400, 'email_in_use')
        if data.locale not in LOCALES:
            raise HttpError(400, 'invalid_locale')
        groups = _valid_groups(data.groups)
        for g in groups:
            require_can_assign_group(request, g)
        with transaction.atomic():
            user = User(
                email=email,
                display_name=data.display_name.strip(),
                first_name=data.first_name.strip(),
                last_name=data.last_name.strip(),
                locale=data.locale,
                is_active=data.is_active,
                username=get_adapter().generate_unique_username([email]),
            )
            user.set_unusable_password()
            user.save()
            user.groups.set(groups)
            EmailAddress.objects.create(user=user, email=email, primary=True, verified=False)
            if user.is_active:
                _send_invite(request, user)
        audit.info('user created sub=%s by user=%s', user.sub, request.user.pk)
        record(T.USER_CREATED, request, actor=request.user, subject=user)
        return _one(user.pk, request.user)

    @route.get('/{user_sub}', response=UserAdminSchema, auth=session_auth)
    def get_user(self, request, user_sub: uuid.UUID):
        require_perm(request, 'users.view_user')
        return _one(_get_user(user_sub).pk, request.user)

    @route.patch('/{user_sub}', response=UserAdminSchema, auth=session_auth)
    def update_user(self, request, user_sub: uuid.UUID, data: UpdateUserAdminSchema):
        require_perm(request, 'users.change_user')
        user = _get_user(user_sub)
        require_can_manage_account(request, user)
        if data.locale is not None and data.locale not in LOCALES:
            raise HttpError(400, 'invalid_locale')
        groups = None
        if data.groups is not None:
            groups = _valid_groups(data.groups)
            new_ids = {g.pk for g in groups}
            require_can_change_memberships(
                request, user, {g.pk for g in user.groups.all()}, new_ids
            )
            _check_admin_group_change(request, user, new_ids)
        username = None
        if data.username is not None:
            username = data.username.strip()
            try:
                User.username_validator(username)
            except DjangoValidationError:
                raise HttpError(400, 'invalid_username')
            if (
                not username
                or len(username) > 150
                or User.objects.filter(username__iexact=username).exclude(pk=user.pk).exists()
            ):
                raise HttpError(400, 'username_in_use')
        with transaction.atomic():
            if data.is_active is False and user.is_active:
                _deactivate(request, user)
            elif data.is_active is True and not user.is_active:
                user.is_active = True
                user.save(update_fields=['is_active'])
                if is_privileged_account(user):
                    notifications.notify_admins_account_change(user, 'reactivated', request.user)
            changed = []
            if username is not None and username != user.username:
                user.username = username
                changed.append('username')
            for field in ('display_name', 'first_name', 'last_name', 'locale'):
                value = getattr(data, field)
                if value is not None:
                    setattr(user, field, value.strip() if field != 'locale' else value)
                    changed.append(field)
            if changed:
                user.save(update_fields=changed)
            if groups is not None:
                user.groups.set(groups)
        audit.info('user updated sub=%s by user=%s', user.sub, request.user.pk)
        record(T.USER_UPDATED, request, actor=request.user, subject=user, fields=changed)
        return _one(user.pk, request.user)

    @route.post('/{user_sub}/deactivate', response=UserAdminSchema, auth=session_auth)
    def deactivate_user(self, request, user_sub: uuid.UUID):
        require_perm(request, 'users.change_user')
        user = _get_user(user_sub)
        require_can_manage_account(request, user)
        with transaction.atomic():
            if user.is_active:
                _deactivate(request, user)
        return _one(user.pk, request.user)

    @route.post('/{user_sub}/reset-mfa', response=UserAdminSchema, auth=session_auth)
    def reset_mfa(self, request, user_sub: uuid.UUID):
        """Delete all authenticators. The admin must have re-authenticated recently."""
        require_perm(request, 'users.change_user')
        user = _get_user(user_sub)
        if user.pk == request.user.pk:
            raise HttpError(400, 'cannot_reset_self')
        require_can_manage_account(request, user)
        if not did_recently_reauthenticate(request):
            return JsonResponse(
                {
                    'detail': 'reauth_required',
                    'flows': get_reauthentication_flows(request.user),
                },
                status=401,
            )
        with transaction.atomic():
            Authenticator.objects.filter(user=user).delete()
            _end_sessions_and_tokens(user, 'mfa_reset')
        if is_privileged_account(user):
            notifications.notify_admins_account_change(user, 'mfa_reset', request.user)
        audit.warning('user mfa reset sub=%s by user=%s', user.sub, request.user.pk)
        record(T.MFA_RESET, request, actor=request.user, subject=user)
        return _one(user.pk, request.user)

    @route.post('/{user_sub}/resend-verification', response={204: None}, auth=session_auth)
    def resend_verification(self, request, user_sub: uuid.UUID):
        """E-mail verification is a login-time code bound to the user's own browser session, so
        the admin cannot trigger it. Instead resend the invitation (set-password link); the next
        login then runs the verification/e-mail-code stage."""
        require_perm(request, 'users.change_user')
        user = _get_user(user_sub)
        require_can_manage_account(request, user)
        if not user.is_active or not user.email:
            raise HttpError(400, 'user_not_invitable')
        _send_invite(request, user)
        audit.info('invitation resent sub=%s by user=%s', user.sub, request.user.pk)
        return 204, None

    @route.delete('/{user_sub}', response={204: None}, auth=session_auth)
    def delete_user(self, request, user_sub: uuid.UUID):
        require_perm(request, 'users.delete_user')
        user = _get_user(user_sub)
        if user.pk == request.user.pk:
            raise HttpError(400, 'cannot_delete_self')
        require_can_manage_account(request, user)
        if is_active_admin(user) and active_admin_count(exclude_pk=user.pk) == 0:
            raise HttpError(400, 'last_admin')
        user.delete_avatar_file()
        user.delete()
        audit.warning('user deleted sub=%s by user=%s', user_sub, request.user.pk)
        record(T.USER_DELETED, request, actor=request.user, subject_sub=user_sub)
        return 204, None


# ── groups ───────────────────────────────────────────────────────────────────


@api_controller('/groups', tags=['Roles'])
class GroupController:

    @route.get('', response=list[GroupDetailSchema], auth=session_auth)
    def list_groups(self, request):
        require_perm(request, 'auth.view_group')
        return [
            _group_to_dict(g)
            for g in Group.objects.prefetch_related('permissions__content_type').order_by('name')
        ]

    @route.post('', response=GroupDetailSchema, auth=session_auth)
    def create_group(self, request, data: CreateGroupSchema):
        require_perm(request, 'auth.add_group')
        name = data.name.strip()
        if not name or len(name) > 150:
            raise HttpError(400, 'invalid_name')
        if Group.objects.filter(name__iexact=name).exists():
            raise HttpError(400, 'name_taken')
        perms = Permission.objects.filter(ASSIGNABLE, pk__in=data.permissions)
        require_can_grant_permissions(request, perms)
        group = Group.objects.create(name=name)
        record(T.GROUP_CHANGED, request, actor=request.user, action='created', group_id=group.pk, group=name)
        group.permissions.set(perms)
        return _group_to_dict(group)

    @route.patch('/{group_id}', response=GroupDetailSchema, auth=session_auth)
    def update_group(self, request, group_id: int, data: UpdateGroupSchema):
        require_perm(request, 'auth.change_group')
        group = self._get(group_id)
        require_can_edit_group(request, group)
        if data.name is not None:
            name = data.name.strip()
            if group.name == ADMIN_GROUP and name != ADMIN_GROUP:
                raise HttpError(400, 'protected_group')
            if not name or len(name) > 150:
                raise HttpError(400, 'invalid_name')
            if Group.objects.filter(name__iexact=name).exclude(pk=group.pk).exists():
                raise HttpError(400, 'name_taken')
            group.name = name
            group.save()
        if data.permissions is not None:
            perms = Permission.objects.filter(ASSIGNABLE, pk__in=data.permissions)
            require_can_grant_permissions(request, perms)
            if group.name == ADMIN_GROUP and not perms.filter(
                codename='manage_all_clients'
            ).exists():
                raise HttpError(400, 'protected_group')  # admins must keep managing apps
            group.permissions.set(perms)
        record(T.GROUP_CHANGED, request, actor=request.user, action='updated', group_id=group.pk, group=group.name)
        return _group_to_dict(group)

    @route.delete('/{group_id}', response={204: None}, auth=session_auth)
    def delete_group(self, request, group_id: int):
        require_perm(request, 'auth.delete_group')
        group = self._get(group_id)
        if group.name == ADMIN_GROUP:
            raise HttpError(400, 'protected_group')
        require_can_edit_group(request, group)
        # Deleting the last access group would open a restricted app to every user (Issue #30).
        if group.restricted_apps.exists():
            raise HttpError(400, 'group_in_use')
        gid, gname = group.pk, group.name
        group.delete()
        record(T.GROUP_CHANGED, request, actor=request.user, action='deleted', group_id=gid, group=gname)
        return 204, None

    @route.get('/{group_id}/members', response=list[MemberSchema], auth=session_auth)
    def list_members(self, request, group_id: int):
        require_perm(request, 'auth.view_group')
        group = self._get(group_id)
        return list(group.user_set.order_by('email').values(
            'sub', 'email', 'display_name', 'is_active'
        ))

    @route.put('/{group_id}/members', response=GroupDetailSchema, auth=session_auth)
    def set_members(self, request, group_id: int, data: MembersInSchema):
        require_perm(request, 'auth.change_group')
        group = self._get(group_id)
        members = list(User.objects.filter(sub__in=data.user_subs))
        if len(members) != len(set(data.user_subs)):
            raise HttpError(400, 'unknown_user')
        old_pks = set(group.user_set.values_list('pk', flat=True))
        diff = old_pks ^ {m.pk for m in members}
        if diff and not is_chepri_admin(request.user):
            require_can_assign_group(request, group)
            if request.user.pk in diff:
                raise HttpError(403, 'Forbidden')
            for changed in User.objects.filter(pk__in=diff):
                require_can_manage_account(request, changed)  # privileged accounts: admins only
        if group.name == ADMIN_GROUP:
            if not is_chepri_admin(request.user):
                raise HttpError(403, 'Forbidden')
            if not any(m.is_active for m in members):
                raise HttpError(400, 'last_admin')
        group.user_set.set(members)
        audit.info('group members set id=%s by user=%s', group.pk, request.user.pk)
        record(T.GROUP_CHANGED, request, actor=request.user, action='members', group_id=group.pk, group=group.name, members=len(members))
        return _group_to_dict(group)

    @staticmethod
    def _get(group_id: int) -> Group:
        try:
            return Group.objects.get(pk=group_id)
        except Group.DoesNotExist:
            raise HttpError(404, 'Role not found')


@api_controller('/permissions', tags=['Permissions'])
class PermissionController:

    @route.get('', response=list[PermissionSchema], auth=session_auth)
    def list_permissions(self, request):
        require_perm(request, 'auth.add_group', 'auth.change_group')
        return [
            {
                'id': p.id,
                'name': p.name,
                'codename': p.codename,
                'app_label': p.content_type.app_label,
            }
            for p in Permission.objects.select_related('content_type')
            .filter(ASSIGNABLE)
            .order_by('content_type__app_label', 'codename')
        ]
