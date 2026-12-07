import uuid

import pytest

from apps.notifications import tasks as push_tasks
from apps.notifications.fcm import SendResult
from apps.notifications.models import Device, PushDelivery
from infrastructure.events.models import OutboxEvent

from .conftest import client_for, op, push

pytestmark = pytest.mark.django_db


class FakeGateway:
    def __init__(self, invalid_tokens=()):
        self.sent: list[str] = []
        self.invalid = set(invalid_tokens)

    def send(self, token, *, title, body, data):
        if token in self.invalid:
            return SendResult.INVALID_TOKEN
        self.sent.append(token)
        return SendResult.SENT


@pytest.fixture
def gateway(monkeypatch, settings):
    settings.FCM_ENABLED = True
    fake = FakeGateway(invalid_tokens={"dead-token"})
    monkeypatch.setattr(push_tasks, "get_gateway", lambda: fake)
    return fake


def _assignment_event(team, owner, member) -> OutboxEvent:
    push(client_for(owner), op(team.id, uuid.uuid4(), "create", base_version=0,
                               patch={"title": "Fix gate", "assignee_id": str(member.id)}))
    return OutboxEvent.objects.filter(event_type="task.created").latest("id")


def test_device_register_is_upsert(member):
    client = client_for(member)
    first = client.post("/api/v1/devices", {"fcm_token": "tok-1", "platform": "android"},
                        format="json")
    assert first.status_code == 201
    again = client.post("/api/v1/devices", {"fcm_token": "tok-1", "platform": "android"},
                        format="json")
    assert again.status_code == 200
    assert again.json()["id"] == first.json()["id"]
    assert Device.objects.count() == 1


def test_device_delete_is_scoped_to_owner(member, outsider):
    device_id = client_for(member).post(
        "/api/v1/devices", {"fcm_token": "tok-2", "platform": "ios"}, format="json").json()["id"]
    assert client_for(outsider).delete(f"/api/v1/devices/{device_id}").status_code == 404
    assert client_for(member).delete(f"/api/v1/devices/{device_id}").status_code == 204


def test_push_sent_once_for_duplicate_task_run(team, owner, member, gateway):
    Device.objects.create(user=member, fcm_token="live-token", platform="android",
                          last_seen_at="2026-12-06T00:00:00Z")
    event = _assignment_event(team, owner, member)
    first = push_tasks.push_assignment(event.id)
    second = push_tasks.push_assignment(event.id)
    assert first["sent"] == 1
    assert second["sent"] == 0 and second["skipped"] == 1
    assert gateway.sent == ["live-token"]
    assert PushDelivery.objects.count() == 1


def test_invalid_fcm_token_is_removed(team, owner, member, gateway):
    Device.objects.create(user=member, fcm_token="dead-token", platform="android",
                          last_seen_at="2026-12-06T00:00:00Z")
    Device.objects.create(user=member, fcm_token="live-token", platform="ios",
                          last_seen_at="2026-12-06T00:00:00Z")
    event = _assignment_event(team, owner, member)
    summary = push_tasks.push_assignment(event.id)
    assert summary["invalid"] == 1 and summary["sent"] == 1
    assert list(Device.objects.values_list("fcm_token", flat=True)) == ["live-token"]
    assert gateway.sent == ["live-token"]


def test_no_push_when_fcm_disabled(team, owner, member, settings):
    settings.FCM_ENABLED = False
    event = _assignment_event(team, owner, member)
    assert push_tasks.push_assignment(event.id) == {"sent": 0, "skipped": 0, "invalid": 0,
                                                    "retry": 0}
