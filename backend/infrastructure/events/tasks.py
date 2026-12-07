from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from .dispatcher import dispatch_all
from .models import OutboxEvent


@shared_task(name="infrastructure.events.tasks.sweep_outbox")
def sweep_outbox() -> int:
    """Safety net for events whose on_commit dispatch did not run or failed."""
    return dispatch_all()


@shared_task(name="infrastructure.events.tasks.prune_published_events")
def prune_published_events() -> int:
    cutoff = timezone.now() - timedelta(days=settings.OUTBOX_RETENTION_DAYS)
    deleted, _ = OutboxEvent.objects.filter(published_at__lt=cutoff).delete()
    return deleted
