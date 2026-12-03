import secrets
import string

import pyotp
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import MFAChallenge, MFAConfig

_EXPIRY = getattr(settings, 'MFA_CHALLENGE_EXPIRY_MINUTES', 5)
_APP_NAME = getattr(settings, 'MFA_APP_NAME', 'Chepri')


def get_mfa_method(user) -> str:
    try:
        cfg = user.mfa_config
        if cfg.totp_enabled and cfg.totp_secret:
            return MFAChallenge.METHOD_TOTP
    except MFAConfig.DoesNotExist:
        pass
    return MFAChallenge.METHOD_EMAIL


def _new_challenge(user, method: str, pin: str = '') -> MFAChallenge:
    MFAChallenge.objects.filter(user=user, used=False).update(used=True)
    return MFAChallenge.objects.create(
        token=secrets.token_urlsafe(32),
        user=user,
        pin=pin,
        method=method,
        expires_at=timezone.now() + timezone.timedelta(minutes=_EXPIRY),
    )


def create_email_challenge(user) -> MFAChallenge:
    pin = ''.join(secrets.choice(string.digits) for _ in range(6))
    challenge = _new_challenge(user, MFAChallenge.METHOD_EMAIL, pin)
    _send_pin_email(user, pin)
    return challenge


def create_totp_challenge(user) -> MFAChallenge:
    return _new_challenge(user, MFAChallenge.METHOD_TOTP)


def _send_pin_email(user, pin: str) -> None:
    send_mail(
        subject='Ihr Anmeldecode',
        message=(
            f'Hallo {user.username},\n\n'
            f'Ihr Anmeldecode lautet: {pin}\n\n'
            f'Der Code ist {_EXPIRY} Minuten gültig.\n\n'
            f'Falls Sie sich nicht angemeldet haben, ignorieren Sie diese E-Mail.'
        ),
        from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@chepri.local'),
        recipient_list=[user.email],
        fail_silently=False,
    )


def verify_mfa_challenge(token: str, pin: str):
    """Verify token + PIN/TOTP. Returns the user on success, None on failure.

    Failed attempts are counted; after MAX_ATTEMPTS the challenge is invalidated
    so the user must request a new code (prevents brute-force).
    """
    try:
        challenge = MFAChallenge.objects.select_related('user').get(token=token)
    except MFAChallenge.DoesNotExist:
        return None

    if not challenge.is_valid():
        return None

    user = challenge.user
    correct = False

    if challenge.method == MFAChallenge.METHOD_EMAIL:
        correct = challenge.pin == pin
    elif challenge.method == MFAChallenge.METHOD_TOTP:
        correct = _verify_totp(user, pin)

    if not correct:
        challenge.failed_attempts += 1
        if challenge.failed_attempts >= MFAChallenge.MAX_ATTEMPTS:
            challenge.used = True  # lock out after MAX_ATTEMPTS wrong guesses
        challenge.save(update_fields=['failed_attempts', 'used'])
        return None

    challenge.used = True
    challenge.save(update_fields=['used'])
    return user


def _verify_totp(user, pin: str) -> bool:
    try:
        cfg = user.mfa_config
    except MFAConfig.DoesNotExist:
        return False
    if not cfg.totp_enabled or not cfg.totp_secret:
        return False
    return pyotp.TOTP(cfg.totp_secret).verify(pin, valid_window=1)


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def get_totp_uri(user, secret: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(
        name=user.email or user.username,
        issuer_name=_APP_NAME,
    )


def confirm_totp(user, secret: str, pin: str) -> bool:
    """Verify the PIN against the pending secret (before enabling TOTP)."""
    return pyotp.TOTP(secret).verify(pin, valid_window=1)
