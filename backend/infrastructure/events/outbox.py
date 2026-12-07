"""Transactional outbox writer.

Call write_event inside the transaction that makes the change. The row commits or
rolls back with that change. After commit the dispatcher publishes it; nothing is
sent to Redis while the transaction is still open.
"""

from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import transaction

from .models import OutboxEvent


class EventType:
    TASK_CREATED = "task.created"
    TASK_UPDATED = "task.updated"
    LOCATION_UPDATED = "location.updated"
    LOCATION_REMOVED = "location.removed"
    MEMBER_JOINED = "member.joined"
    MEMBER_REMOVED = "member.removed"


def write_event(team_id: UUID, event_type: str, payload: dict[str, Any]) -> OutboxEvent:
    conn = transaction.get_connection()
    if not conn.in_atomic_block:
        raise RuntimeError("write_event must run inside the transaction that makes the change")
    event = OutboxEvent.objects.create(team_id=team_id, event_type=event_type, payload=payload)
    if settings.OUTBOX_DISPATCH_ON_COMMIT:
        # Low-latency path. The Celery beat sweep is the safety net if this fails.
        from .dispatcher import dispatch_pending_safely

        transaction.on_commit(dispatch_pending_safely)
    return event
