from pydantic import BaseModel, model_validator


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
    username: str
    email: str
    is_staff: bool

    model_config = {'from_attributes': True}
