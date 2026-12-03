from pydantic import BaseModel


class AvatarSchema(BaseModel):
    avatar_url: str | None = None
