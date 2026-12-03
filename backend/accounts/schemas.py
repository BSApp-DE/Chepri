from pydantic import BaseModel, model_validator


class UpdateProfileSchema(BaseModel):
    email: str | None = None


class ChangePasswordSchema(BaseModel):
    current_password: str
    new_password: str
    new_password_confirm: str

    @model_validator(mode='after')
    def passwords_match(self) -> 'ChangePasswordSchema':
        if self.new_password != self.new_password_confirm:
            raise ValueError('Passwords do not match')
        return self


class RegisterSchema(BaseModel):
    username: str
    email: str
    password: str
    password_confirm: str

    @model_validator(mode='after')
    def passwords_match(self) -> 'RegisterSchema':
        if self.password != self.password_confirm:
            raise ValueError('Passwords do not match')
        return self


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
    mfa_method: str = 'email'

    model_config = {'from_attributes': True}


# ── MFA schemas ──────────────────────────────────────────────────────────────

class LoginSchema(BaseModel):
    username: str
    password: str


class MFAChallengeSchema(BaseModel):
    mfa_token: str
    method: str  # 'email' | 'totp'


class MFAVerifySchema(BaseModel):
    mfa_token: str
    pin: str


class TokenPairSchema(BaseModel):
    access: str
    refresh: str


class TOTPSetupSchema(BaseModel):
    secret: str
    uri: str


class TOTPConfirmSchema(BaseModel):
    pin: str
