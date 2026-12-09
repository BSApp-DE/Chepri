import datetime
import uuid

from pydantic import BaseModel


class PermissionSchema(BaseModel):
    id: int
    name: str
    codename: str
    app_label: str


class GroupRefSchema(BaseModel):
    id: int
    name: str


class GroupDetailSchema(BaseModel):
    id: int
    name: str
    permissions: list[PermissionSchema] = []
    members_count: int = 0
    protected: bool = False


class MemberSchema(BaseModel):
    sub: uuid.UUID
    email: str
    display_name: str
    is_active: bool


class AppRoleRefSchema(BaseModel):
    app_id: str
    app_name: str
    role_key: str
    role_name: str
    via: str  # 'user' or the group name


class UserAdminSchema(BaseModel):
    sub: uuid.UUID
    username: str
    email: str
    email_verified: bool
    display_name: str
    first_name: str
    last_name: str
    locale: str
    avatar_url: str | None = None
    is_active: bool
    is_staff: bool = False  # read-only: never changed through the UI
    is_superuser: bool = False  # read-only
    is_self: bool = False
    groups: list[GroupRefSchema] = []
    mfa_methods: list[str] = []  # totp / webauthn / recovery_codes
    last_login: datetime.datetime | None = None
    date_joined: datetime.datetime
    app_roles: list[AppRoleRefSchema] = []


class AdminEmailSchema(BaseModel):
    id: int
    email: str
    primary: bool
    verified: bool


class AddEmailSchema(BaseModel):
    email: str


class AdminAuthenticatorSchema(BaseModel):
    id: int
    type: str  # totp / webauthn
    name: str = ''
    created_at: datetime.datetime
    last_used_at: datetime.datetime | None = None


class UserPageSchema(BaseModel):
    items: list[UserAdminSchema]
    total: int
    page: int
    page_size: int


class UpdateUserAdminSchema(BaseModel):
    username: str | None = None
    display_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    locale: str | None = None
    is_active: bool | None = None
    groups: list[int] | None = None


class CreateUserSchema(BaseModel):
    email: str
    display_name: str = ''
    first_name: str = ''
    last_name: str = ''
    locale: str = 'de'
    is_active: bool = True
    groups: list[int] = []


class CreateGroupSchema(BaseModel):
    name: str
    permissions: list[int] = []


class UpdateGroupSchema(BaseModel):
    name: str | None = None
    permissions: list[int] | None = None


class MembersInSchema(BaseModel):
    user_subs: list[uuid.UUID]
