from pydantic import BaseModel


class PermissionSchema(BaseModel):
    id: int
    name: str
    codename: str
    app_label: str


class GroupDetailSchema(BaseModel):
    id: int
    name: str
    permissions: list[PermissionSchema] = []


class UserAdminSchema(BaseModel):
    id: int
    username: str
    email: str
    is_staff: bool
    is_active: bool
    groups: list[str] = []
    mfa_method: str = 'email'


class UpdateUserAdminSchema(BaseModel):
    is_staff: bool | None = None
    is_active: bool | None = None
    groups: list[int] | None = None


class CreateUserSchema(BaseModel):
    username: str
    email: str = ''
    password: str
    is_staff: bool = False
    is_active: bool = True
    groups: list[int] = []


class CreateGroupSchema(BaseModel):
    name: str
    permissions: list[int] = []


class UpdateGroupSchema(BaseModel):
    name: str | None = None
    permissions: list[int] | None = None