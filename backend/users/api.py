from django.http import Http404, HttpResponse
from ninja import File
from ninja.errors import HttpError
from ninja.files import UploadedFile
from ninja_extra import api_controller, route
from accounts.auth import session_auth
from accounts.schemas import UpdateProfileSchema, UserSchema

from django.contrib.auth import get_user_model

from .avatar import AvatarError, process_avatar
from .schemas import AvatarSchema

User = get_user_model()


def avatar_url(user) -> str | None:
    return f'/api/users/{user.sub}/avatar' if user.avatar else None


@api_controller('/me', tags=['Profile'])
class MeController:

    @route.patch('/profile', response=UserSchema, auth=session_auth)
    def update_profile(self, request, data: UpdateProfileSchema):
        from accounts.api import user_schema  # lazy: accounts.api imports this module

        # No ID in the URL: users can only modify themselves.
        user = request.user
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        for field, value in changes.items():
            setattr(user, field, value)
        if changes:
            user.save(update_fields=list(changes))
        return user_schema(request, user)

    @route.post('/avatar', response=AvatarSchema, auth=session_auth)
    def upload_avatar(self, request, file: File[UploadedFile]):
        try:
            content = process_avatar(file)
        except AvatarError as e:
            raise HttpError(400, str(e))
        user = request.user
        user.delete_avatar_file()
        user.avatar.save(content.name, content, save=True)
        return {'avatar_url': avatar_url(user)}

    @route.delete('/avatar', response=AvatarSchema, auth=session_auth)
    def delete_avatar(self, request):
        user = request.user
        user.delete_avatar_file()
        user.avatar = None
        user.save(update_fields=['avatar'])
        return {'avatar_url': None}


@api_controller('/users', tags=['Profile'])
class AvatarController:

    @route.get('/{sub}/avatar', auth=None)
    def get_avatar(self, request, sub: str):
        import uuid

        try:
            key = uuid.UUID(sub)
            user = User.objects.get(sub=key)
        except (ValueError, User.DoesNotExist):
            raise Http404
        if not user.avatar:
            raise Http404
        with user.avatar.open('rb') as fh:
            response = HttpResponse(fh.read(), content_type='image/webp')
        response['X-Content-Type-Options'] = 'nosniff'
        response['Content-Disposition'] = 'inline'
        response['Cache-Control'] = 'public, max-age=3600'
        return response
