from django.conf import settings
from django.db import models


class SyncStatus(models.TextChoices):
    APPLIED = "applied"
    PARTIAL_CONFLICT = "partial_conflict"
    CONFLICT = "conflict"
    REJECTED = "rejected"


class SyncOperation(models.Model):
    """Idempotency ledger. One row per (user, op_id); its stored response is replayed on retry."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    device = models.ForeignKey("notifications.Device", on_delete=models.SET_NULL, null=True,
                               blank=True, related_name="+")
    op_id = models.UUIDField()
    entity_type = models.CharField(max_length=30)
    entity_id = models.UUIDField()
    base_version = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=SyncStatus.choices)
    response = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "sync_operations"
        constraints = [
            models.UniqueConstraint(fields=["user", "op_id"], name="uq_sync_ops_user_op"),
        ]
        indexes = [models.Index(fields=["created_at"], name="idx_sync_ops_created")]

    def __str__(self) -> str:
        return f"{self.op_id} ({self.status})"
