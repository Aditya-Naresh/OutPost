from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from infrastructure.errors import NotFound

from .models import Device, PushDelivery


def register_device(user: User, *, fcm_token: str, platform: str) -> tuple[Device, bool]:
    """Upsert by token. A token seen under another account moves to this one, because the
    phone has changed hands or accounts. Returns (device, created)."""
    now = timezone.now()
    with transaction.atomic():
        device = Device.objects.select_for_update().filter(fcm_token=fcm_token).first()
        if device is not None:
            device.user = user
            device.platform = platform
            device.last_seen_at = now
            device.save(update_fields=["user", "platform", "last_seen_at"])
            return device, False
        try:
            with transaction.atomic():
                device = Device.objects.create(user=user, fcm_token=fcm_token, platform=platform,
                                               last_seen_at=now)
        except IntegrityError:
            device = Device.objects.get(fcm_token=fcm_token)
            device.user, device.platform, device.last_seen_at = user, platform, now
            device.save(update_fields=["user", "platform", "last_seen_at"])
            return device, False
        return device, True


def remove_device(user: User, device_id: UUID | str) -> None:
    deleted, _ = Device.objects.filter(user=user, id=device_id).delete()
    if not deleted:
        raise NotFound("Device not found.")


def queue_assignment_push(outbox_event_id: int) -> None:
    """Enqueue the push only after the surrounding transaction commits."""
    if not settings.FCM_ENABLED:
        return
    from .tasks import push_assignment

    transaction.on_commit(lambda: push_assignment.delay(outbox_event_id))


def claim_delivery(outbox_event_id: int, device: Device) -> bool:
    """True if this run owns the delivery; False if another run already sent it."""
    try:
        with transaction.atomic():
            PushDelivery.objects.create(outbox_event_id=outbox_event_id, device=device)
    except IntegrityError:
        return False
    return True


def release_delivery(outbox_event_id: int, device: Device) -> None:
    PushDelivery.objects.filter(outbox_event_id=outbox_event_id, device=device).delete()
