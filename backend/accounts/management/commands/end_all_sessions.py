from allauth.usersessions.models import UserSession
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        'End every browser session (Django sessions + allauth user sessions). Run once when '
        'deploying Issue #29: sessions created before the 2nd-factor proof existed (e.g. via the '
        'old Django-admin login) must not survive. All users have to sign in again.'
    )

    def handle(self, *args, **options):
        # Per-instance deletion so the Back-Channel-Logout signal (UserSession post_delete) fires.
        user_sessions = 0
        for user_session in UserSession.objects.all():
            user_session.delete()
            user_sessions += 1
        sessions, _ = Session.objects.all().delete()
        self.stdout.write(f'Ended {sessions} sessions ({user_sessions} tracked user sessions).')
