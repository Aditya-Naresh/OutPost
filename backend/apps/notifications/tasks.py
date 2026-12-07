import logging

from celery import shared_task
from django.conf import settings

from apps.teams.selectors import is_member
from infrastructure.events.models import OutboxEvent

from .fcm import SendResult, get_gateway
from .models import Device
from .services import claim_delivery, release_delivery

logger = logging.getLogger(__name__)


class TransientPushError(Exception):
    pass


@shared_task(
    name="apps.notifications.tasks.push_assignment",
    autoretry_for=(TransientPushError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def push_assignment(outbox_event_id: int) -> dict:
    """Notify the assignee's devices about a task assignment.

    Safe to run more than once: each (event, device) delivery is claimed in the database
    before sending, so a duplicate run sends nothing. Tokens FCM reports as unregistered
    or invalid are deleted.
    """
    summary = {"sent": 0, "skipped": 0, "invalid": 0, "retry": 0}
    if not settings.FCM_ENABLED:
        return summary
    event = OutboxEvent.objects.filter(id=outbox_event_id).first()
    if event is None:
        return summary
    task = event.payload.get("task") or {}
    assignee_id = task.get("assignee_id")
    if not assignee_id or not is_member(assignee_id, event.team_id) or task.get("deleted_at"):
        return summary

    gateway = get_gateway()
    data = {"type": "task.assigned", "task_id": task["id"], "team_id": str(event.team_id)}
    needs_retry = False
    for device in Device.objects.filter(user_id=assignee_id):
        if not claim_delivery(event.id, device):
            summary["skipped"] += 1
            continue
        result = gateway.send(device.fcm_token, title="New task assigned",
                              body=task.get("title", ""), data=data)
        if result is SendResult.SENT:
            summary["sent"] += 1
        elif result is SendResult.INVALID_TOKEN:
            summary["invalid"] += 1
            device.delete()
        else:
            summary["retry"] += 1
            release_delivery(event.id, device)
            needs_retry = True
    if needs_retry:
        raise TransientPushError(f"Retry push for outbox event {event.id}")
    return summary
