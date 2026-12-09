import uuid
from datetime import date, datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone
from ninja import Schema
from ninja.errors import HttpError
from ninja_extra import api_controller, route

from accounts.auth import session_auth
from user_management.perms import is_chepri_admin

from .models import AuditEvent

User = get_user_model()
MAX_PAGE_SIZE = 100


class AuditUserSchema(Schema):
    sub: uuid.UUID
    email: str | None = None
    display_name: str | None = None


class AuditClientSchema(Schema):
    id: str
    name: str


class AuditEventSchema(Schema):
    id: uuid.UUID
    timestamp: datetime
    event_type: str
    actor: AuditUserSchema | None = None
    subject: AuditUserSchema | None = None
    client: AuditClientSchema | None = None
    ip: str | None = None
    user_agent: str = ''
    data: dict


class AuditPageSchema(Schema):
    items: list[AuditEventSchema]
    total: int
    page: int
    page_size: int


def _user(user, sub):
    if sub is None:
        return None
    if user is None:  # account deleted: only the immutable sub remains
        return {'sub': sub}
    return {'sub': user.sub, 'email': user.email, 'display_name': user.display_name}


def _to_dict(e: AuditEvent) -> dict:
    client = None
    if e.client_id:
        client = {'id': e.client_id, 'name': e.data.get('client_name', '')}
    return {
        'id': e.id,
        'timestamp': e.timestamp,
        'event_type': e.event_type,
        'actor': _user(e.actor, e.actor_sub),
        'subject': _user(e.subject_user, e.subject_sub),
        'client': client,
        'ip': e.ip,
        'user_agent': e.user_agent,
        'data': e.data,
    }


def _page(qs, page: int, page_size: int) -> dict:
    page_size = max(1, min(page_size, MAX_PAGE_SIZE))
    page = max(1, page)
    start = (page - 1) * page_size
    items = list(qs.select_related('actor', 'subject_user')[start : start + page_size])
    return {
        'items': [_to_dict(e) for e in items],
        'total': qs.count(),
        'page': page,
        'page_size': page_size,
    }


def _day_start(d: date):
    return timezone.make_aware(datetime.combine(d, time.min))


@api_controller('/me', tags=['Audit'])
class MyAuditController:

    @route.get('/audit', response=AuditPageSchema, auth=session_auth)
    def my_events(self, request, page: int = 1, page_size: int = 25, event_type: str = ''):
        """Own security events only (never other users')."""
        qs = AuditEvent.objects.filter(subject_user=request.user)
        if event_type:
            qs = qs.filter(event_type=event_type)
        return _page(qs, page, page_size)


@api_controller('/audit', tags=['Audit'])
class AuditController:

    @route.get('', response=AuditPageSchema, auth=session_auth)
    def list_events(
        self,
        request,
        page: int = 1,
        page_size: int = 25,
        user: uuid.UUID | None = None,
        event_type: str = '',
        client: str = '',
        date_from: date | None = None,
        date_to: date | None = None,
    ):
        if not is_chepri_admin(request.user):
            raise HttpError(403, 'Forbidden')
        qs = AuditEvent.objects.all()
        if user is not None:
            qs = qs.filter(Q(subject_sub=user) | Q(actor_sub=user))
        if event_type:
            qs = qs.filter(event_type=event_type)
        if client:
            qs = qs.filter(client_id=client[:255])
        if date_from:
            qs = qs.filter(timestamp__gte=_day_start(date_from))
        if date_to:
            qs = qs.filter(timestamp__lt=_day_start(date_to) + timedelta(days=1))
        return _page(qs, page, page_size)
