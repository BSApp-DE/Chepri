from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from ninja.errors import HttpError
from ninja_extra import api_controller, route
from ninja_jwt.authentication import JWTAuth
from ninja_jwt.tokens import RefreshToken

from .mfa import (
    confirm_totp,
    create_email_challenge,
    create_totp_challenge,
    generate_totp_secret,
    get_mfa_method,
    get_totp_uri,
    verify_mfa_challenge,
)
from users.api import avatar_url

from .models import MFAConfig
from .schemas import (
    ChangePasswordSchema,
    LoginSchema,
    MFAChallengeSchema,
    MFAVerifySchema,
    RegisterSchema,
    TOTPConfirmSchema,
    TOTPSetupSchema,
    TokenPairSchema,
    UpdateProfileSchema,
    UserSchema,
)

User = get_user_model()


def _user_schema(user) -> dict:
    return {
        'id': user.id,
        'sub': str(user.sub),
        'username': user.username,
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'display_name': user.display_name,
        'locale': user.locale,
        'avatar_url': avatar_url(user),
        'is_staff': user.is_staff,
        'groups': list(user.groups.values_list('name', flat=True)),
        'permissions': sorted(user.get_all_permissions()),
        'mfa_method': get_mfa_method(user),
    }


def _tokens_for(user) -> dict:
    refresh = RefreshToken.for_user(user)
    return {'access': str(refresh.access_token), 'refresh': str(refresh)}


@api_controller('/auth', tags=['Auth'])
class AuthController:

    # ── Registration ─────────────────────────────────────────────────────────

    @route.post('/register', response=UserSchema, auth=None)
    def register(self, request, data: RegisterSchema):
        if not getattr(settings, 'ALLOW_REGISTRATION', True):
            raise HttpError(403, 'Registration is disabled')
        if User.objects.filter(username=data.username).exists():
            raise HttpError(400, 'Username already taken')
        if User.objects.filter(email__iexact=data.email).exists():
            raise HttpError(400, 'Email already in use')
        try:
            validate_password(data.password)
        except DjangoValidationError as e:
            raise HttpError(400, ' '.join(e.messages))

        user = User.objects.create_user(
            username=data.username, email=data.email, password=data.password
        )
        return _user_schema(user)

    # ── MFA login flow ───────────────────────────────────────────────────────

    @route.post('/login', response=MFAChallengeSchema, auth=None)
    def login(self, request, data: LoginSchema):
        user = authenticate(request, username=data.username, password=data.password)
        if user is None or not user.is_active:
            raise HttpError(401, 'Invalid credentials')

        method = get_mfa_method(user)
        challenge = (
            create_email_challenge(user) if method == 'email' else create_totp_challenge(user)
        )
        return {'mfa_token': challenge.token, 'method': method}

    @route.post('/mfa/verify', response=TokenPairSchema, auth=None)
    def mfa_verify(self, request, data: MFAVerifySchema):
        user = verify_mfa_challenge(data.mfa_token, data.pin)
        if user is None:
            raise HttpError(401, 'Invalid or expired code')
        return _tokens_for(user)

    # ── Authenticated endpoints ───────────────────────────────────────────────

    @route.get('/me', response=UserSchema, auth=JWTAuth())
    def me(self, request):
        return _user_schema(request.user)

    @route.patch('/profile', response=UserSchema, auth=JWTAuth())
    def update_profile(self, request, data: UpdateProfileSchema):
        user = request.user
        if data.email and data.email != user.email:
            if User.objects.filter(email__iexact=data.email).exclude(pk=user.pk).exists():
                raise HttpError(400, 'Email already in use')
            user.email = data.email
            user.save()
        return _user_schema(user)

    @route.post('/change-password', auth=JWTAuth())
    def change_password(self, request, data: ChangePasswordSchema):
        user = request.user
        if not user.check_password(data.current_password):
            raise HttpError(400, 'Current password is incorrect')
        try:
            validate_password(data.new_password)
        except DjangoValidationError as e:
            raise HttpError(400, ' '.join(e.messages))
        user.set_password(data.new_password)
        user.save()
        return {'detail': 'ok'}

    # ── TOTP management ───────────────────────────────────────────────────────

    @route.post('/totp/setup', response=TOTPSetupSchema, auth=JWTAuth())
    def totp_setup(self, request):
        """Generate a new TOTP secret (not yet enabled). Call totp/confirm to activate."""
        user = request.user
        secret = generate_totp_secret()
        cfg, _ = MFAConfig.objects.get_or_create(user=user)
        cfg.totp_secret = secret
        cfg.totp_enabled = False
        cfg.save()
        return {'secret': secret, 'uri': get_totp_uri(user, secret)}

    @route.post('/totp/confirm', auth=JWTAuth())
    def totp_confirm(self, request, data: TOTPConfirmSchema):
        """Verify the TOTP code and enable TOTP for this account."""
        user = request.user
        try:
            cfg = user.mfa_config
        except MFAConfig.DoesNotExist:
            raise HttpError(400, 'Run totp/setup first')
        if not cfg.totp_secret:
            raise HttpError(400, 'Run totp/setup first')
        if not confirm_totp(user, cfg.totp_secret, data.pin):
            raise HttpError(400, 'Invalid code')
        cfg.totp_enabled = True
        cfg.save()
        return {'detail': 'ok', 'mfa_method': 'totp'}

    @route.delete('/totp', auth=JWTAuth())
    def totp_disable(self, request):
        """Disable TOTP; the account reverts to email-based MFA."""
        user = request.user
        try:
            cfg = user.mfa_config
            cfg.totp_secret = ''
            cfg.totp_enabled = False
            cfg.save()
        except MFAConfig.DoesNotExist:
            pass
        return {'detail': 'ok', 'mfa_method': 'email'}
