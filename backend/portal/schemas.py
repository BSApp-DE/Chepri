from ninja import Schema


class PortalAppSchema(Schema):
    id: str
    display_name: str
    description: str
    launch_url: str
    logo_url: str | None = None
