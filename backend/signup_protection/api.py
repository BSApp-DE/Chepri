from django.http import HttpRequest
from ninja.errors import HttpError
from ninja_extra import api_controller, route

from . import challenge, limits
from .schemas import ChallengeSchema


@api_controller('/signup', tags=['Signup'], auth=None)
class SignupProtectionController:
    @route.get('/challenge', response=ChallengeSchema, auth=None, exclude_none=True)
    def get_challenge(self, request: HttpRequest):
        """Fresh proof-of-work challenge (self-hosted ALTCHA) for the signup form.

        Public by design (the visitor has no account yet), rate-limited per IP. The returned
        parameters are signed: they must be sent back unchanged (no ``null`` fields)."""
        if not limits.consume(request, 'signup_challenge', limit_get=True):
            raise HttpError(429, 'rate_limited')
        return challenge.create()
