from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from ninja.errors import HttpError
from ninja_extra import api_controller, route
from ninja_jwt.authentication import JWTAuth

from accounts.mfa import get_mfa_method
from accounts.models import MFAConfig

from .schemas import (
    CreateGroupSchema,
    CreateUserSchema,
    GroupDetailSchema,
    PermissionSchema,
    UpdateGroupSchema,
    UpdateUserAdminSchema,
    UserAdminSchema,
)

User = get_user_model()

_EXCLUDED_APPS = {'admin', 'contenttypes', 'sessions'}


def _user_to_dict(user) -> dict:
    return {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'is_staff': user.is_staff,
        'is_active': user.is_active,
        'groups': list(user.groups.values_list('name', flat=True)),
        'mfa_method': get_mfa_method(user),
    }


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
    }


@api_controller('/users', tags=['Users'])
class UserController:

    @route.get('', response=list[UserAdminSchema], auth=JWTAuth())
    def list_users(self, request):
        if not (request.user.is_staff or request.user.has_perm('auth.view_user')):
            raise HttpError(403, 'Forbidden')
        return [
            _user_to_dict(u)
            for u in User.objects.prefetch_related('groups').order_by('username')
        ]

    @route.post('', response=UserAdminSchema, auth=JWTAuth())
    def create_user(self, request, data: CreateUserSchema):
        if not (request.user.is_staff or request.user.has_perm('auth.add_user')):
            raise HttpError(403, 'Forbidden')
        if User.objects.filter(username=data.username).exists():
            raise HttpError(400, 'Username already taken')
        if data.email and User.objects.filter(email__iexact=data.email).exists():
            raise HttpError(400, 'Email already in use')
        try:
            validate_password(data.password)
        except DjangoValidationError as e:
            raise HttpError(400, ' '.join(e.messages))
        user = User.objects.create_user(
            username=data.username,
            email=data.email,
            password=data.password,
            is_staff=data.is_staff,
            is_active=data.is_active,
        )
        if data.groups:
            user.groups.set(Group.objects.filter(pk__in=data.groups))
        return _user_to_dict(user)

    @route.patch('/{user_id}', response=UserAdminSchema, auth=JWTAuth())
    def update_user(self, request, user_id: int, data: UpdateUserAdminSchema):
        if not (request.user.is_staff or request.user.has_perm('auth.change_user')):
            raise HttpError(403, 'Forbidden')
        try:
            user = User.objects.prefetch_related('groups').get(pk=user_id)
        except User.DoesNotExist:
            raise HttpError(404, 'User not found')

        if data.is_staff is not None:
            user.is_staff = data.is_staff
        if data.is_active is not None:
            user.is_active = data.is_active
        user.save()

        if data.groups is not None:
            user.groups.set(Group.objects.filter(pk__in=data.groups))

        return _user_to_dict(user)

    @route.delete('/{user_id}/totp', response={200: UserAdminSchema}, auth=JWTAuth())
    def reset_user_totp(self, request, user_id: int):
        """Remove TOTP from a user so they fall back to email-based MFA."""
        if not (request.user.is_staff or request.user.has_perm('auth.change_user')):
            raise HttpError(403, 'Forbidden')
        try:
            user = User.objects.prefetch_related('groups').get(pk=user_id)
        except User.DoesNotExist:
            raise HttpError(404, 'User not found')
        try:
            cfg = user.mfa_config
            cfg.totp_secret = ''
            cfg.totp_enabled = False
            cfg.save()
        except MFAConfig.DoesNotExist:
            pass  # no TOTP configured — nothing to reset
        return 200, _user_to_dict(user)

    @route.delete('/{user_id}', response={204: None}, auth=JWTAuth())
    def delete_user(self, request, user_id: int):
        if not (request.user.is_staff or request.user.has_perm('auth.delete_user')):
            raise HttpError(403, 'Forbidden')
        if request.user.id == user_id:
            raise HttpError(400, 'Cannot delete your own account')
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            raise HttpError(404, 'User not found')
        user.delete()
        return 204, None


@api_controller('/groups', tags=['Roles'])
class GroupController:

    @route.get('', response=list[GroupDetailSchema], auth=JWTAuth())
    def list_groups(self, request):
        if not (request.user.is_staff or request.user.has_perm('auth.view_group')):
            raise HttpError(403, 'Forbidden')
        return [
            _group_to_dict(g)
            for g in Group.objects.prefetch_related(
                'permissions__content_type'
            ).order_by('name')
        ]

    @route.post('', response=GroupDetailSchema, auth=JWTAuth())
    def create_group(self, request, data: CreateGroupSchema):
        if not (request.user.is_staff or request.user.has_perm('auth.add_group')):
            raise HttpError(403, 'Forbidden')
        if Group.objects.filter(name=data.name).exists():
            raise HttpError(400, 'Role name already taken')
        group = Group.objects.create(name=data.name)
        if data.permissions:
            group.permissions.set(Permission.objects.filter(pk__in=data.permissions))
        return _group_to_dict(group)

    @route.patch('/{group_id}', response=GroupDetailSchema, auth=JWTAuth())
    def update_group(self, request, group_id: int, data: UpdateGroupSchema):
        if not (request.user.is_staff or request.user.has_perm('auth.change_group')):
            raise HttpError(403, 'Forbidden')
        try:
            group = Group.objects.get(pk=group_id)
        except Group.DoesNotExist:
            raise HttpError(404, 'Role not found')
        if data.name is not None:
            group.name = data.name
            group.save()
        if data.permissions is not None:
            group.permissions.set(Permission.objects.filter(pk__in=data.permissions))
        return _group_to_dict(group)

    @route.delete('/{group_id}', response={204: None}, auth=JWTAuth())
    def delete_group(self, request, group_id: int):
        if not (request.user.is_staff or request.user.has_perm('auth.delete_group')):
            raise HttpError(403, 'Forbidden')
        try:
            group = Group.objects.get(pk=group_id)
        except Group.DoesNotExist:
            raise HttpError(404, 'Role not found')
        group.delete()
        return 204, None


@api_controller('/permissions', tags=['Permissions'])
class PermissionController:

    @route.get('', response=list[PermissionSchema], auth=JWTAuth())
    def list_permissions(self, request):
        if not (
            request.user.is_staff
            or request.user.has_perm('auth.add_group')
            or request.user.has_perm('auth.change_group')
        ):
            raise HttpError(403, 'Forbidden')
        return [
            {
                'id': p.id,
                'name': p.name,
                'codename': p.codename,
                'app_label': p.content_type.app_label,
            }
            for p in Permission.objects.select_related('content_type')
            .exclude(content_type__app_label__in=_EXCLUDED_APPS)
            .order_by('content_type__app_label', 'codename')
        ]
