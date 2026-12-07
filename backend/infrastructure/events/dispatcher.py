"""Publishes committed outbox rows to team channel groups, in id order.

A transaction-scoped advisory lock lets only one dispatcher run at a time, which
keeps per-team event order intact (for example member.removed is delivered before
any later task.updated). Delivery is at-least-once: clients de-duplicate on outbox_id.
"""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import connection, transaction
from django.utils import timezone

from .groups import OUTBOX_MESSAGE_TYPE, team_group
from .models import OutboxEvent

logger = logging.getLogger(__name__)

# Arbitrary constant identifying the dispatcher's advisory lock.
DISPATCH_LOCK_KEY = 7_340_118_201


def dispatch_pending(batch_size: int = 200) -> int:
    """Publish up to batch_size unpublished events. Returns the number published."""
    layer = get_channel_layer()
    published = 0
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [DISPATCH_LOCK_KEY])
            (acquired,) = cursor.fetchone()
        if not acquired:
            return 0
        events = list(
            OutboxEvent.objects.filter(published_at__isnull=True).order_by("id")[:batch_size]
        )
        if not events:
            return 0
        for event in events:
            async_to_sync(layer.group_send)(
                team_group(event.team_id),
                {"type": OUTBOX_MESSAGE_TYPE, "event": event.as_message()},
            )
            published += 1
        OutboxEvent.objects.filter(id__in=[e.id for e in events]).update(
            published_at=timezone.now()
        )
    return published


def dispatch_pending_safely() -> None:
    """on_commit hook. Failures are logged; the beat sweep retries unpublished rows."""
    try:
        dispatch_pending()
    except Exception:
        logger.exception("Outbox dispatch after commit failed; the sweep will retry")


def dispatch_all(batch_size: int = 200) -> int:
    total = 0
    while True:
        sent = dispatch_pending(batch_size)
        total += sent
        if sent < batch_size:
            return total
