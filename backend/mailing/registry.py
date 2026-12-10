"""Registry of mail types for ``manage.py preview_mails``. Follow-up issues register theirs here.

A builder takes no arguments and returns a content dict (see ``mailing.service``); it is called
inside the target language and must use dummy data only.
"""

REGISTRY: dict = {}


def register(name):
    def deco(fn):
        REGISTRY[name] = fn
        return fn

    return deco


def load_all():
    """Import every module that registers mail types."""
    import accounts.mails  # noqa: F401
    import audit.notifications  # noqa: F401

    return REGISTRY
