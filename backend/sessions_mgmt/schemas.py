from datetime import datetime

from ninja import Schema


class SessionSchema(Schema):
    id: int
    user_agent: str
    ip: str
    created_at: datetime
    last_seen_at: datetime
    is_current: bool


class GrantSchema(Schema):
    client_id: str
    name: str
    logo_url: str | None = None
    granted_at: datetime
    last_used_at: datetime
    scopes: list[str]
