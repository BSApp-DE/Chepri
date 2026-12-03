import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class User(AbstractUser):
    LOCALE_CHOICES = [('de', 'Deutsch'), ('en', 'English')]

    # Immutable OIDC subject identifier: never reused, never exposes the sequential pk
    sub = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    display_name = models.CharField(max_length=150, blank=True)
    locale = models.CharField(max_length=2, choices=LOCALE_CHOICES, default='de')
    avatar = models.ImageField(upload_to='avatars/', null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower('email'),
                condition=~models.Q(email=''),
                name='users_user_email_ci_unique',
            ),
        ]

    def delete_avatar_file(self) -> None:
        if self.avatar:
            self.avatar.delete(save=False)
