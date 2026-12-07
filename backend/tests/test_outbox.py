import uuid

import pytest
from django.db import transaction

from apps.tasks.models import Task
from infrastructure.events import dispatcher
from infrastructure.events.dispatcher import dispatch_all
from infrastructure.events.groups import team_group
from infrastructure.events.models import OutboxEvent
from infrastructure.events.outbox import write_event

from .conftest import client_for, op, push


class RecordingLayer:
    def __init__(self):
        self.sent: list[tuple[str, dict]] = []

    async def group_send(self, group, message):
        self.sent.append((group, message["event"]))

    def events(self, team_id):
        return [event for group, event in self.sent if group == team_group(team_id)]


@pytest.fixture
def layer(monkeypatch):
    recorder = RecordingLayer()
    monkeypatch.setattr(dispatcher, "get_channel_layer", lambda: recorder)
    return recorder


@pytest.mark.django_db(transaction=True)
def test_write_event_outside_a_transaction_is_refused(team):
    with pytest.raises(RuntimeError):
        write_event(team.id, "task.updated", {})


@pytest.mark.django_db
def test_event_published_only_after_commit(team, member, layer,
                                           django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        push(client_for(member), op(team.id, uuid.uuid4(), "create", base_version=0,
                                    patch={"title": "x"}))
    assert layer.sent == [], "nothing may be sent before commit"
    assert callbacks, "dispatch must be scheduled with on_commit"
    for callback in callbacks:
        callback()
    [event] = layer.events(team.id)
    assert event["type"] == "task.created"
    stored = OutboxEvent.objects.get()
    assert event["outbox_id"] == stored.id
    assert stored.published_at is not None


@pytest.mark.django_db
def test_no_event_for_rolled_back_change(team, layer, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with pytest.raises(ZeroDivisionError):
            with transaction.atomic():
                write_event(team.id, "task.updated", {"n": 1})
                1 / 0  # noqa: B018 - injected failure after the outbox insert
    assert callbacks == []
    assert not OutboxEvent.objects.exists()
    assert dispatch_all() == 0
    assert layer.sent == []


@pytest.mark.django_db
def test_live_task_update_reaches_team_group(team, owner, member, layer,
                                             django_capture_on_commit_callbacks):
    task_id = uuid.uuid4()
    with django_capture_on_commit_callbacks(execute=True):
        push(client_for(owner), op(team.id, task_id, "create", base_version=0,
                                   patch={"title": "x"}))
        push(client_for(member), op(team.id, task_id, base_version=1, patch={"status": "done"}))
    events = layer.events(team.id)
    assert [e["type"] for e in events] == ["task.created", "task.updated"]
    assert events[1]["payload"]["task"]["status"] == "done"
    assert events[1]["payload"]["task"]["version"] == Task.objects.get(pk=task_id).version


@pytest.mark.django_db
def test_sweep_publishes_leftovers_in_order(team, layer):
    with transaction.atomic():
        for n in range(3):
            write_event(team.id, "task.updated", {"n": n})
    assert dispatch_all() == 3
    assert [e["payload"]["n"] for e in layer.events(team.id)] == [0, 1, 2]
    assert dispatch_all() == 0
