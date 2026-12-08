import uuid
from typing import Literal

from pydantic import BaseModel, Field


class UserRefSchema(BaseModel):
    sub: str
    email: str
    display_name: str
    avatar_url: str | None = None


class GroupRefSchema(BaseModel):
    id: int
    name: str


class AppSchema(BaseModel):
    id: str
    display_name: str
    description: str
    launch_url: str
    logo_url: str | None
    show_in_portal: bool
    type: str
    redirect_uris: list[str]
    post_logout_redirect_uris: list[str]
    restrict_to_groups: list[int]
    owners: list[UserRefSchema]
    offline_grace_hours: int
    backchannel_logout_uri: str
    backchannel_logout_session_required: bool
    require_consent: bool = True
    required_scopes: list[str] = []
    can_manage_all: bool
    can_create: bool = False


class AppCreatedSchema(AppSchema):
    # Plaintext secret: returned exactly once (None for public clients)
    client_secret: str | None = None


class CreateAppSchema(BaseModel):
    display_name: str = Field(min_length=1, max_length=100)
    type: Literal['confidential', 'public'] = 'confidential'
    description: str = Field(default='', max_length=500)
    launch_url: str = ''
    show_in_portal: bool = True
    offline_grace_hours: int = Field(default=12, ge=0, le=24 * 365)
    backchannel_logout_uri: str = ''
    backchannel_logout_session_required: bool = False
    redirect_uris: list[str] = []


class UpdateAppSchema(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    launch_url: str | None = None
    show_in_portal: bool | None = None
    offline_grace_hours: int | None = Field(default=None, ge=0, le=24 * 365)
    backchannel_logout_uri: str | None = None
    backchannel_logout_session_required: bool | None = None
    # Consent off: Chepri admins only. Required scopes: admins and owners.
    require_consent: bool | None = None
    required_scopes: list[str] | None = None


class SecretSchema(BaseModel):
    client_secret: str


class UriListSchema(BaseModel):
    uris: list[str]


class IdListSchema(BaseModel):
    ids: list[int]


class SubListSchema(BaseModel):
    user_subs: list[uuid.UUID] = Field(default=[], max_length=200)


class OwnersSchema(BaseModel):
    owners: list[UserRefSchema]


class LogoSchema(BaseModel):
    logo_url: str | None = None


class RoleInSchema(BaseModel):
    key: str = Field(min_length=1, max_length=64, pattern=r'^[-a-zA-Z0-9_]+$')
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default='', max_length=500)


class RoleUpdateSchema(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class RoleSchema(BaseModel):
    id: int
    key: str
    name: str
    description: str
    users: list[UserRefSchema]
    groups: list[GroupRefSchema]


class AssignmentsSchema(BaseModel):
    user_subs: list[uuid.UUID] = Field(default=[], max_length=500)
    group_ids: list[int] = Field(default=[], max_length=500)
