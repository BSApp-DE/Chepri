from ninja import Schema


class ClientInfoSchema(Schema):
    display_name: str
    logo_url: str | None = None
