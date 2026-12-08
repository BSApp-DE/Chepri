from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django.contrib.auth import get_user_model


def enable_totp(user):
    """Give a test user an enrolled TOTP factor (MFA is mandatory for protected endpoints)."""
    Authenticator.objects.create(
        user=user, type=Authenticator.Type.TOTP, data={'secret': 'JBSWY3DPEHPK3PXP'}
    )
    return user


def mfa_user(username='a', email='a@x.de', password='pw-for-tests-123456', **kw):
    user = get_user_model().objects.create_user(username, email, password, **kw)
    verify_email(user)
    return enable_totp(user)


def verify_email(user):
    EmailAddress.objects.create(user=user, email=user.email, verified=True, primary=True)
    return user


def fresh_login(client, user):
    """Session login that counts as a recent password authentication (no reauth prompt)."""
    import time

    force_login(client, user)
    session = client.session
    session['account_authentication_methods'] = [
        {'method': 'password', 'at': time.time(), 'username': user.username}
    ]
    session.save()



def force_login(client, user):
    """``client.force_login`` plus the session proof of a completed 2nd factor (Issue #29)."""
    from .auth import SECOND_FACTOR_SESSION_KEY

    client.force_login(user)
    session = client.session
    session[SECOND_FACTOR_SESSION_KEY] = True
    session.save()
