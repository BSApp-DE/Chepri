"""Test helpers: a solved proof-of-work payload, like the browser would send (Issue #42)."""

import base64
import json

import altcha
from django.test import override_settings

from . import challenge

# Cheap proof of work for tests (the check itself stays fully active).
CHEAP_POW = override_settings(SIGNUP_POW_COST=1, SIGNUP_POW_MIN_COUNTER=1, SIGNUP_POW_MAX_COUNTER=20)


def encode(challenge_dict: dict, solution: dict) -> str:
    return base64.b64encode(json.dumps({'challenge': challenge_dict, 'solution': solution}).encode()).decode()


def solved_payload() -> str:
    with CHEAP_POW:
        data = challenge.create()
    solution = altcha.solve_challenge(altcha.Challenge.from_dict(data))
    return encode(data, solution.to_dict())


def protection_fields() -> dict:
    """Extra body fields for a headless signup POST (valid proof of work, empty honeypot)."""
    return {'altcha': solved_payload(), 'website': ''}
