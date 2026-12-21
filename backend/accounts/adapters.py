from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.models import EmailAddress
from allauth.mfa.adapter import DefaultMFAAdapter
from allauth.mfa.models import Authenticator
from allauth.mfa.utils import is_mfa_enabled
from allauth.core import context as allauth_context
from django.conf import settings
from django.contrib.sites.shortcuts import get_current_site
from django.utils import translation

from mailing import service as mail_service

from . import mails
from .auth import (
    EMAIL_CODE_SESSION_KEY,
    SECOND_FACTOR_SESSION_KEY,
    SIGNUP_MARK,
    has_code_record,
    has_factor_record,
)


class AccountAdapter(DefaultAccountAdapter):
    def get_from_email(self):
        return mail_service.sender()

    def render_mail(self, template_prefix, email, context, headers=None):
        """All allauth mails go through the shared layout (Issue #34): HTML + text, inline logo,
        recipient language (profile locale, never the request's Accept-Language)."""
        request = allauth_context.request
        to = [email] if isinstance(email, str) else list(email)
        lang = mail_service.resolve_locale(email=to[0], request=request)
        with translation.override(lang):
            from django.template.loader import render_to_string

            subject = ' '.join(render_to_string(f'{template_prefix}_subject.txt', context).split())
            subject = self.format_email_subject(subject)
            content = mails.content_for(template_prefix, context, request, subject)
            msg = mail_service.build_message(to, content, lang=lang, request=request)
        if headers:
            msg.extra_headers.update(headers)
        return msg

    def send_mail(self, template_prefix, email, context):
        """Like allauth's ``send_mail`` (same context), but handed to the mail outbox instead of
        ``msg.send()`` inside the request (Issue #43): an SMTP outage must not turn signup,
        login codes or password resets into a 500. Every allauth mail goes through here."""
        request = allauth_context.request
        ctx = {'request': request, 'email': email, 'current_site': get_current_site(request)}
        ctx.update(context)
        msg = self.render_mail(template_prefix, email, ctx)
        mail_service.dispatch(msg)

    def send_password_reset_mail(self, user, email, context):
        # Variant (reset / invitation / admin reset) is set server-side via mails.mail_kind().
        context['chepri_kind'] = mails.current_kind()
        return super().send_password_reset_mail(user, email, context)

    def save_user(self, request, user, form, commit=True):
        # The model default would send German mails to English-speaking self-registrants.
        lang = translation.get_language_from_request(request)[:2] if request is not None else ''
        user.locale = lang if lang in ('de', 'en') else user.locale
        return super().save_user(request, user, form, commit)

    def is_open_for_signup(self, request):
        return bool(settings.ALLOW_REGISTRATION)

    def is_login_by_code_required(self, login):
        """E-mail code is the mandatory 2nd factor iff the user has no TOTP/WebAuthn.

        Users with TOTP/WebAuthn get allauth's MFA stage instead (never downgraded to an
        e-mail code). A fresh signup needs no further code: its mandatory e-mail verification
        (by code) already is the e-mail-code factor, see ``post_login``.
        """
        user = login.user
        if user is None or getattr(login, 'signup', False):
            return False
        addresses = EmailAddress.objects.filter(user=user)
        primary = addresses.filter(primary=True).first()
        # allauth aims every e-mail stage (this one *and* the verification stage that follows) at
        # the address typed into the login form – which may be an unverified side address or
        # ``User.email``. Pin it to the primary address so that password + proof of mailbox
        # ownership of the primary address is always required (Issue #29).
        if primary is not None:
            login.email = primary.email
        if is_mfa_enabled(user, [Authenticator.Type.TOTP, Authenticator.Type.WEBAUTHN]):
            return False
        if primary is None:
            # No primary address on record: fall back to any verified one, never password-only.
            fallback = addresses.filter(verified=True).order_by('pk').first()
            if fallback is None:
                return False
            login.email = fallback.email
        elif not primary.verified:
            # The (mandatory) e-mail verification of the primary address runs instead; that
            # session has no 2nd-factor mark, so session_auth keeps protected endpoints closed
            # until the next full login.
            return False
        # Passwordless e-mail-code login cannot start (blocked in middleware), so this stage
        # is only reached after a password authentication.
        return super().is_login_by_code_required(login)

    def authentication_failed(self, request, **credentials):
        from audit.signals import record_login_failure

        record_login_failure(request, credentials)
        super().authentication_failed(request, **credentials)

    def post_login(self, request, user, *, signup, **kwargs):
        # Reached only after every login stage (incl. the e-mail-code stage) completed.
        # Mark the session so session_auth accepts it without TOTP/WebAuthn.
        if signup:
            # Mandatory e-mail verification (by code) completed before this login, so a fresh signup
            # is password + e-mail code: the same 2nd factor as any login without TOTP/WebAuthn.
            if EmailAddress.objects.filter(user=user, primary=True, verified=True).exists():
                request.session[EMAIL_CODE_SESSION_KEY] = SIGNUP_MARK
                request.session[SECOND_FACTOR_SESSION_KEY] = True
        else:
            if has_code_record(request, user):
                request.session[EMAIL_CODE_SESSION_KEY] = True
            if has_factor_record(request, user):
                request.session[SECOND_FACTOR_SESSION_KEY] = True
        return super().post_login(request, user, signup=signup, **kwargs)


class MFAAdapter(DefaultMFAAdapter):
    def get_public_key_credential_rp_entity(self):
        entity = super().get_public_key_credential_rp_entity()
        entity['id'] = settings.WEBAUTHN_RP_ID
        return entity
