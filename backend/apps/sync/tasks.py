from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from .models import SyncOperation


@shared_task(name="apps.sync.tasks.prune_sync_operations")
def prune_sync_operations() -> int:
    """Ledger rows older than the retention window can no longer be retried by clients."""
    cutoff = timezone.now() - timedelta(days=settings.SYNC_OPERATIONS_RETENTION_DAYS)
    deleted, _ = SyncOperation.objects.filter(created_at__lt=cutoff).delete()
    return deleted
