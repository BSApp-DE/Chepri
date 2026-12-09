import logging

from audit.models import AuditEvent
from audit.service import record

from allauth.idp.oidc.adapter import get_adapter
from allauth.idp.oidc.models import Client
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from ninja import File
from ninja.errors import HttpError
from ninja.files import UploadedFile
from ninja_extra import api_controller, route
from users.api import avatar_url
from users.avatar import AvatarError, process_image

from accounts.auth import session_auth

from .models import AppRole, AppRoleAssignment, ClientProfile
from .perms import can_create_apps, can_manage, can_manage_all, manages_apps
from .schemas import (
    AppCreatedSchema,
    AppSchema,
    AssignmentsSchema,
    GroupRefSchema,
    CreateAppSchema,
    IdListSchema,
    OwnersSchema,
    SubListSchema,
    UserRefSchema,
    LogoSchema,
    RoleInSchema,
    RoleSchema,
    RoleUpdateSchema,
    SecretSchema,
    UpdateAppSchema,
    UriListSchema,
)
from .validators import validate_https_url, validate_required_scopes, validate_uri_list

User = get_user_model()
audit = logging.getLogger('chepri.audit')
T = AuditEvent.Type

MAX_LOGO_BYTES = 1024 * 1024
LOGO_SIZE = 512
# Fixed server-side: managers cannot widen scopes, grants or response types.
CLIENT_SCOPES = 'openid\nprofile\nemail\ngroups\nroles\noffline_access'
CLIENT_GRANTS = 'authorization_code\nrefresh_token'


def logo_url(profile) -> str | None:
    return f'/api/apps/{profile.client_id}/logo' if profile.logo else None


def app_dict(user, profile) -> dict:
    client = profile.client
    return {
        'id': client.id,
        'display_name': profile.display_name,
        'description': profile.description,
        'launch_url': profile.launch_url,
        'logo_url': logo_url(profile),
        'show_in_portal': profile.show_in_portal,
        'type': client.type,
        'redirect_uris': client.get_redirect_uris(),
        'post_logout_redirect_uris': client.get_post_logout_redirect_uris(),
        'restrict_to_groups': sorted(profile.restrict_to_groups.values_list('id', flat=True)),
        'owners': [user_ref(u) for u in profile.owners.order_by('email')],
        'offline_grace_hours': profile.offline_grace_hours,
        'backchannel_logout_uri': profile.backchannel_logout_uri,
        'backchannel_logout_session_required': profile.backchannel_logout_session_required,
        'require_consent': not client.skip_consent,
        'required_scopes': list(profile.required_scopes),
        'can_manage_all': can_manage_all(user),
        'can_create': can_create_apps(user),
    }


def user_ref(u) -> dict:
    return {
        'sub': str(u.sub),
        'email': u.email,
        'display_name': u.display_name,
        'avatar_url': avatar_url(u),
    }


def _users_by_subs(subs) -> list:
    subs = list(dict.fromkeys(subs))
    users = list(User.objects.filter(sub__in=subs, is_active=True))
    if len(users) != len(subs):
        raise HttpError(400, 'Unknown user in list')
    return sorted(users, key=lambda u: u.email.lower())


def get_profile(request, app_id: str) -> ClientProfile:
    """Load an app the caller may manage. Unknown AND forbidden both give 404 (no ID oracle)."""
    profile = ClientProfile.objects.select_related('client').filter(client_id=app_id).first()
    if profile is None or not can_manage(request.user, profile):
        raise HttpError(404, 'Not found')
    return profile


def require_admin(request):
    if not can_manage_all(request.user):
        raise HttpError(403, 'Forbidden')


def role_dict(role) -> dict:
    return {
        'id': role.id,
        'key': role.key,
        'name': role.name,
        'description': role.description,
        'users': [
            user_ref(a.user)
            for a in sorted(
                (a for a in role.assignments.all() if a.user_id), key=lambda a: a.user.email.lower()
            )
        ],
        'groups': [
            {'id': a.group_id, 'name': a.group.name}
            for a in sorted(
                (a for a in role.assignments.all() if a.group_id), key=lambda a: a.group.name.lower()
            )
        ],
    }


def _existing_ids(model, ids: list[int]) -> list[int]:
    ids = list(dict.fromkeys(ids))
    if model.objects.filter(pk__in=ids).count() != len(ids):
        raise HttpError(400, 'Unknown id in list')
    return ids


@api_controller('/apps', tags=['Apps'])
class AppController:

    @route.get('/user-lookup', response=list[UserRefSchema], auth=session_auth)
    def user_lookup(self, request, q: str = ''):
        """Picker search for owners/role assignments. Only for people who manage apps."""
        if not manages_apps(request.user):
            raise HttpError(404, 'Not found')
        q = q.strip()
        if len(q) < 2:
            return []
        users = (
            User.objects.filter(is_active=True)
            .filter(
                Q(email__icontains=q)
                | Q(display_name__icontains=q)
                | Q(first_name__icontains=q)
                | Q(last_name__icontains=q)
            )
            .order_by('email')[:20]
        )
        return [user_ref(u) for u in users]

    @route.get('/group-lookup', response=list[GroupRefSchema], auth=session_auth)
    def group_lookup(self, request):
        """All groups for the access/role pickers (owners may lack ``auth.view_group``)."""
        if not manages_apps(request.user):
            raise HttpError(404, 'Not found')
        return [{'id': g.id, 'name': g.name} for g in Group.objects.order_by('name')]

    @route.get('', response=list[AppSchema], auth=session_auth)
    def list_apps(self, request):
        qs = ClientProfile.objects.select_related('client').order_by('display_name')
        if not can_manage_all(request.user):
            qs = qs.filter(owners=request.user)
        return [app_dict(request.user, p) for p in qs]

    @route.post('', response={201: AppCreatedSchema}, auth=session_auth)
    def create_app(self, request, data: CreateAppSchema):
        if not can_create_apps(request.user):
            raise HttpError(403, 'Forbidden')
        launch = validate_https_url(data.launch_url, 'launch_url') if data.launch_url else ''
        backchannel = (
            validate_https_url(data.backchannel_logout_uri, 'backchannel_logout_uri')
            if data.backchannel_logout_uri
            else ''
        )
        redirects = validate_uri_list(data.redirect_uris, 'redirect_uris')
        adapter = get_adapter()
        secret = adapter.generate_client_secret()
        client = Client(
            name=data.display_name,
            type=data.type,
            scopes=CLIENT_SCOPES,
            default_scopes='openid',
            grant_types=CLIENT_GRANTS,
            response_types='code',
            allow_uri_wildcards=False,
            skip_consent=False,
            owner=None,
        )
        client.set_secret(secret)  # stored hashed; public clients never get to see it
        client.set_redirect_uris(redirects)
        with transaction.atomic():
            client.save()
            profile = ClientProfile.objects.create(
                client=client,
                display_name=data.display_name,
                description=data.description,
                launch_url=launch,
                show_in_portal=data.show_in_portal,
                offline_grace_hours=data.offline_grace_hours,
                backchannel_logout_uri=backchannel,
                backchannel_logout_session_required=data.backchannel_logout_session_required,
            )
            profile.owners.add(request.user)  # the creator owns (and may delete) the app
        audit.info('app created id=%s by user=%s', client.id, request.user.pk)
        record(T.APP_CREATED, request, actor=request.user, client=client, type=data.type)
        out = app_dict(request.user, profile)
        out['client_secret'] = secret if data.type == 'confidential' else None
        return 201, out

    @route.get('/{app_id}', response=AppSchema, auth=session_auth)
    def get_app(self, request, app_id: str):
        return app_dict(request.user, get_profile(request, app_id))

    @route.patch('/{app_id}', response=AppSchema, auth=session_auth)
    def update_app(self, request, app_id: str, data: UpdateAppSchema):
        profile = get_profile(request, app_id)
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        client = profile.client
        client_changed = False
        consent_toggled = False
        if 'require_consent' in changes:
            require = changes.pop('require_consent')
            if not require and not client.skip_consent and not can_manage_all(request.user):
                raise HttpError(403, 'Forbidden')  # switching consent off: Chepri admins only
            if client.skip_consent == require:
                client.skip_consent = not require
                client_changed = consent_toggled = True
        if 'required_scopes' in changes:
            changes['required_scopes'] = validate_required_scopes(client, changes['required_scopes'])
        if 'launch_url' in changes and changes['launch_url']:
            changes['launch_url'] = validate_https_url(changes['launch_url'], 'launch_url')
        if 'backchannel_logout_uri' in changes and changes['backchannel_logout_uri']:
            changes['backchannel_logout_uri'] = validate_https_url(
                changes['backchannel_logout_uri'], 'backchannel_logout_uri'
            )
        for field, value in changes.items():
            setattr(profile, field, value)
        profile.save()
        if 'display_name' in changes:
            client.name = profile.display_name
            client_changed = True
        if client_changed:
            client.save()
        fields = sorted({*changes, *(['require_consent'] if consent_toggled else [])})
        record(T.APP_CHANGED, request, actor=request.user, client=client, fields=fields)
        return app_dict(request.user, profile)

    @route.delete('/{app_id}', response={204: None}, auth=session_auth)
    def delete_app(self, request, app_id: str):
        profile = get_profile(request, app_id)
        profile.delete_logo_file()
        client = profile.client
        record(T.APP_DELETED, request, actor=request.user, client=client)
        client.delete()  # cascades profile, roles, tokens
        audit.info('app deleted id=%s by user=%s', app_id, request.user.pk)
        return 204, None

    @route.post('/{app_id}/rotate-secret', response=SecretSchema, auth=session_auth)
    def rotate_secret(self, request, app_id: str):
        profile = get_profile(request, app_id)
        client = profile.client
        if client.type != Client.Type.CONFIDENTIAL:
            raise HttpError(400, 'Public clients have no secret')
        secret = get_adapter().generate_client_secret()
        client.set_secret(secret)
        client.save(update_fields=['secret'])
        audit.info('app secret rotated id=%s by user=%s', client.id, request.user.pk)
        record(T.APP_SECRET_ROTATED, request, actor=request.user, client=client)
        response = SecretSchema(client_secret=secret)
        return response

    @route.put('/{app_id}/redirect-uris', response=UriListSchema, auth=session_auth)
    def set_redirect_uris(self, request, app_id: str, data: UriListSchema):
        profile = get_profile(request, app_id)
        uris = validate_uri_list(data.uris, 'redirect_uris')
        profile.client.set_redirect_uris(uris)
        profile.client.save(update_fields=['redirect_uris'])
        audit.info('redirect uris changed id=%s by user=%s', app_id, request.user.pk)
        record(T.APP_CHANGED, request, actor=request.user, client=profile.client, fields=['redirect_uris'])
        return {'uris': uris}

    @route.put('/{app_id}/post-logout-redirect-uris', response=UriListSchema, auth=session_auth)
    def set_post_logout_uris(self, request, app_id: str, data: UriListSchema):
        profile = get_profile(request, app_id)
        uris = validate_uri_list(data.uris, 'post_logout_redirect_uris')
        profile.client.set_post_logout_redirect_uris(uris)
        profile.client.save(update_fields=['data'])
        record(T.APP_CHANGED, request, actor=request.user, client=profile.client, fields=['post_logout_redirect_uris'])
        return {'uris': uris}

    @route.put('/{app_id}/owners', response=OwnersSchema, auth=session_auth)
    def set_owners(self, request, app_id: str, data: SubListSchema):
        require_admin(request)
        profile = get_profile(request, app_id)
        users = _users_by_subs(data.user_subs)
        profile.owners.set(users)
        audit.info('app owners changed id=%s by user=%s', app_id, request.user.pk)
        record(T.APP_OWNERS_CHANGED, request, actor=request.user, client=profile.client, owners=len(users))
        return {'owners': [user_ref(u) for u in users]}

    @route.put('/{app_id}/access-groups', response=IdListSchema, auth=session_auth)
    def set_access_groups(self, request, app_id: str, data: IdListSchema):
        profile = get_profile(request, app_id)
        ids = _existing_ids(Group, data.ids)
        profile.restrict_to_groups.set(ids)
        audit.info('app access groups changed id=%s by user=%s', app_id, request.user.pk)
        record(T.APP_GROUPS_CHANGED, request, actor=request.user, client=profile.client, group_ids=sorted(ids))
        return {'ids': sorted(ids)}

    # --- logo ---------------------------------------------------------------------------
    @route.post('/{app_id}/logo', response=LogoSchema, auth=session_auth)
    def upload_logo(self, request, app_id: str, file: File[UploadedFile]):
        profile = get_profile(request, app_id)
        try:
            content = process_image(file, max_bytes=MAX_LOGO_BYTES, size=LOGO_SIZE, crop=False)
        except AvatarError as e:
            raise HttpError(400, str(e))
        profile.delete_logo_file()
        profile.logo.save(content.name, content, save=True)
        return {'logo_url': logo_url(profile)}

    @route.delete('/{app_id}/logo', response=LogoSchema, auth=session_auth)
    def delete_logo(self, request, app_id: str):
        profile = get_profile(request, app_id)
        profile.delete_logo_file()
        profile.logo = None
        profile.save(update_fields=['logo'])
        return {'logo_url': None}

    @route.get('/{app_id}/logo', auth=None)
    def get_logo(self, request, app_id: str):
        profile = ClientProfile.objects.filter(client_id=app_id).first()
        if profile is None or not profile.logo:
            raise Http404
        with profile.logo.open('rb') as fh:
            response = HttpResponse(fh.read(), content_type='image/webp')
        response['X-Content-Type-Options'] = 'nosniff'
        response['Content-Disposition'] = 'inline'
        response['Cache-Control'] = 'public, max-age=3600'
        return response

    # --- roles --------------------------------------------------------------------------
    @route.get('/{app_id}/roles', response=list[RoleSchema], auth=session_auth)
    def list_roles(self, request, app_id: str):
        profile = get_profile(request, app_id)
        roles = profile.roles.prefetch_related('assignments__user', 'assignments__group').order_by('key')
        return [role_dict(r) for r in roles]

    @route.post('/{app_id}/roles', response={201: RoleSchema}, auth=session_auth)
    def create_role(self, request, app_id: str, data: RoleInSchema):
        profile = get_profile(request, app_id)
        try:
            with transaction.atomic():
                role = AppRole.objects.create(profile=profile, **data.model_dump())
        except IntegrityError:
            raise HttpError(400, 'Role key already exists')
        record(T.APP_ROLES_CHANGED, request, actor=request.user, client=profile.client, action='created', role=role.key)
        return 201, role_dict(role)

    def _role(self, profile, role_id: int) -> AppRole:
        # Scoped to the app: a role id of another app is a 404 (IDOR guard)
        role = profile.roles.prefetch_related('assignments__user', 'assignments__group').filter(pk=role_id).first()
        if role is None:
            raise HttpError(404, 'Not found')
        return role

    @route.patch('/{app_id}/roles/{role_id}', response=RoleSchema, auth=session_auth)
    def update_role(self, request, app_id: str, role_id: int, data: RoleUpdateSchema):
        role = self._role(get_profile(request, app_id), role_id)
        for field, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
            setattr(role, field, value)
        role.save()
        record(T.APP_ROLES_CHANGED, request, actor=request.user, client=role.profile.client, action='updated', role=role.key)
        return role_dict(role)

    @route.delete('/{app_id}/roles/{role_id}', response={204: None}, auth=session_auth)
    def delete_role(self, request, app_id: str, role_id: int):
        role = self._role(get_profile(request, app_id), role_id)
        record(T.APP_ROLES_CHANGED, request, actor=request.user, client=role.profile.client, action='deleted', role=role.key)
        role.delete()
        return 204, None

    @route.put(
        '/{app_id}/roles/{role_id}/assignments', response=RoleSchema, auth=session_auth
    )
    def set_assignments(self, request, app_id: str, role_id: int, data: AssignmentsSchema):
        role = self._role(get_profile(request, app_id), role_id)
        users = _users_by_subs(data.user_subs)
        group_ids = _existing_ids(Group, data.group_ids)
        with transaction.atomic():
            role.assignments.all().delete()
            AppRoleAssignment.objects.bulk_create(
                [AppRoleAssignment(role=role, user=u) for u in users]
                + [AppRoleAssignment(role=role, group_id=i) for i in group_ids]
            )
        role = self._role(role.profile, role.pk)
        record(T.APP_ROLES_CHANGED, request, actor=request.user, client=role.profile.client, action='assignments', role=role.key, users=len(users), groups=len(group_ids))
        return role_dict(role)
