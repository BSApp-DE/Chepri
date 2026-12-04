from typing import Literal

from pydantic import BaseModel, Field


class UpdateProfileSchema(BaseModel):
    # E-mail and password changes go through allauth (verification + reauthentication).
    display_name: str | None = Field(default=None, max_length=150)
    first_name: str | None = Field(default=None, max_length=150)
    last_name: str | None = Field(default=None, max_length=150)
    locale: Literal['de', 'en'] | None = None


class UserSchema(BaseModel):
    id: int
    sub: str
    username: str
    email: str
    first_name: str = ''
    last_name: str = ''
    display_name: str = ''
    locale: str = 'de'
    avatar_url: str | None = None
    is_staff: bool
    groups: list[str] = []
    permissions: list[str] = []
    mfa_enabled: bool = False
    has_usable_password: bool = True
    manages_apps: bool = False

    model_config = {'from_attributes': True}
