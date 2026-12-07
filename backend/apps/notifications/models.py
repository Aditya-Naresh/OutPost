import uuid

from django.conf import settings
from django.db import models


class Platform(models.TextChoices):
    IOS = "ios"
    ANDROID = "android"


class Device(models.Model):
    """One row per FCM registration token."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="devices")
    fcm_token = models.CharField(max_length=512, unique=True)
    platform = models.CharField(max_length=10, choices=Platform.choices)
    last_seen_at = models.DateTimeField()

    class Meta:
        db_table = "devices"

    def __str__(self) -> str:
        return f"{self.platform} device of {self.user_id}"


class PushDelivery(models.Model):
    """Idempotency record for push notifications: one row per (outbox event, device).

    Celery is at-least-once, so the push task claims this row before sending. A second
    run of the same task finds the row and sends nothing. Not in the original schema
    draft; see project log.
    """

    id = models.BigAutoField(primary_key=True)
    outbox_event_id = models.BigIntegerField()
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="+")
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "push_deliveries"
        constraints = [
            models.UniqueConstraint(fields=["outbox_event_id", "device"],
                                    name="uq_push_delivery_event_device"),
        ]

    def __str__(self) -> str:
        return f"event {self.outbox_event_id} -> {self.device_id}"
