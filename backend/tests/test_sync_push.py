import uuid

import pytest

from apps.sync.models import SyncOperation
from apps.tasks.models import Task, TaskChange

from .conftest import client_for, create_task, op, push

pytestmark = pytest.mark.django_db


def test_create_then_update(team, member):
    client = client_for(member)
    task_id = uuid.uuid4()
    [created] = push(client, op(team.id, task_id, "create", base_version=0,
                                patch={"title": "Check pump"}))
    assert created["status"] == "applied" and created["entity_version"] == 1
    [updated] = push(client, op(team.id, task_id, base_version=1, patch={"status": "done"}))
    assert updated["status"] == "applied" and updated["entity_version"] == 2
    detail = client.get(f"/api/v1/tasks/{task_id}").json()
    assert detail["status"] == "done"
    assert detail["version"] == 2


def test_auto_merges_independent_fields(team, owner, member):
    task_id = create_task(client_for(owner), team.id, "Original")
    # Another member sets the assignee: task moves to version 2.
    push(client_for(owner), op(team.id, task_id, base_version=1,
                               patch={"assignee_id": str(member.id)}))
    client = client_for(member)
    [title] = push(client, op(team.id, task_id, base_version=1, patch={"title": "Renamed"}))
    [priority] = push(client, op(team.id, task_id, base_version=1, patch={"priority": "high"}))
    assert title["status"] == "applied"
    assert priority["status"] == "applied"
    task = Task.objects.get(pk=task_id)
    assert (task.title, task.priority, task.assignee_id) == ("Renamed", "high", member.id)


def test_competing_status_edit_returns_conflict(team, owner, member):
    task_id = create_task(client_for(member), team.id)
    push(client_for(member), op(team.id, task_id, base_version=1, patch={"title": "v2"}))
    push(client_for(owner), op(team.id, task_id, base_version=2, patch={"status": "review"}))
    assert Task.objects.get(pk=task_id).version == 3

    [result] = push(client_for(member), op(team.id, task_id, base_version=2,
                                           patch={"status": "done"}))
    assert result["status"] == "conflict"
    [conflict] = result["conflicts"]
    assert conflict["field"] == "status"
    assert conflict["server_value"] == "review"
    assert conflict["server_version"] == 3
    assert Task.objects.get(pk=task_id).status == "review"


def test_partial_conflict_applies_free_fields(team, owner, member):
    task_id = create_task(client_for(member), team.id)
    push(client_for(owner), op(team.id, task_id, base_version=1, patch={"priority": "low"}))
    [result] = push(client_for(member), op(team.id, task_id, base_version=1,
                                           patch={"priority": "critical", "status": "done"}))
    assert result["status"] == "partial_conflict"
    assert [c["field"] for c in result["conflicts"]] == ["priority"]
    task = Task.objects.get(pk=task_id)
    assert (task.status, task.priority) == ("done", "low")


def test_title_is_last_write_wins(team, owner, member):
    task_id = create_task(client_for(member), team.id)
    push(client_for(owner), op(team.id, task_id, base_version=1, patch={"title": "Owner's"}))
    [result] = push(client_for(member), op(team.id, task_id, base_version=1,
                                           patch={"title": "Member's"}))
    assert result["status"] == "applied"
    assert Task.objects.get(pk=task_id).title == "Member's"


def test_own_queued_edits_do_not_conflict_with_each_other(team, member):
    client = client_for(member)
    task_id = create_task(client, team.id)
    results = push(
        client,
        op(team.id, task_id, base_version=1, patch={"status": "in_progress"}),
        op(team.id, task_id, base_version=1, patch={"status": "done"}),
    )
    assert [r["status"] for r in results] == ["applied", "applied"]
    assert Task.objects.get(pk=task_id).status == "done"


def test_replay_returns_stored_response_without_new_rows(team, member):
    client = client_for(member)
    task_id = create_task(client, team.id)
    operation = op(team.id, task_id, base_version=1, patch={"status": "done"})
    first = push(client, operation)
    changes_before = TaskChange.objects.count()
    second = push(client, operation)
    assert second == first
    assert SyncOperation.objects.filter(op_id=operation["op_id"]).count() == 1
    assert TaskChange.objects.count() == changes_before


def test_update_to_tombstoned_task_rejected(team, owner, member):
    task_id = create_task(client_for(member), team.id)
    [deleted] = push(client_for(owner), op(team.id, task_id, "delete", base_version=1))
    assert deleted["status"] == "applied"
    [result] = push(client_for(member), op(team.id, task_id, base_version=2,
                                           patch={"title": "Too late"}))
    assert result["status"] == "rejected"
    assert result["error"]["code"] == "TASK_DELETED"
    assert Task.objects.get(pk=task_id).deleted_at is not None


def test_cross_team_push_is_rejected(team, member, other_team, outsider):
    foreign_task = create_task(client_for(outsider), other_team.id, "Bravo task")
    [result] = push(client_for(member), op(team.id, foreign_task, base_version=1,
                                           patch={"title": "Hijack"}))
    assert result["status"] == "rejected"
    assert result["error"]["code"] in {"NOT_A_MEMBER", "NOT_FOUND"}
    assert Task.objects.get(pk=foreign_task).title == "Bravo task"

    [direct] = push(client_for(member), op(other_team.id, foreign_task, base_version=1,
                                           patch={"title": "Hijack"}))
    assert direct["error"]["code"] == "NOT_A_MEMBER"


def test_create_with_existing_id_in_other_team_is_duplicate(team, member, other_team, outsider):
    foreign_task = create_task(client_for(outsider), other_team.id)
    [result] = push(client_for(member), op(team.id, foreign_task, "create", base_version=0,
                                           patch={"title": "Copy"}))
    assert result["error"]["code"] == "DUPLICATE_ENTITY"


def test_invalid_patch_is_rejected_per_operation(team, member):
    client = client_for(member)
    good_id = uuid.uuid4()
    results = push(
        client,
        op(team.id, uuid.uuid4(), "create", base_version=0, patch={"title": ""}),
        op(team.id, good_id, "create", base_version=0, patch={"title": "Fine"}),
    )
    assert results[0]["status"] == "rejected"
    assert results[0]["error"]["code"] == "VALIDATION_ERROR"
    assert results[1]["status"] == "applied"


def test_assignee_must_be_team_member(team, member, outsider):
    [result] = push(client_for(member), op(team.id, uuid.uuid4(), "create", base_version=0,
                                           patch={"title": "x", "assignee_id": str(outsider.id)}))
    assert result["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("body", [
    {"operations": []},
    {"operations": "nope"},
    {},
])
def test_malformed_batch_is_400(team, member, body):
    response = client_for(member).post("/api/v1/sync/push", body, format="json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_batch_over_50_is_400(team, member):
    ops = [op(team.id, uuid.uuid4(), "create", base_version=0, patch={"title": "x"})
           for _ in range(51)]
    response = client_for(member).post("/api/v1/sync/push", {"operations": ops}, format="json")
    assert response.status_code == 400


def test_rejection_rolls_back_partial_writes(team, member, monkeypatch):
    """A failure after the change log and outbox writes leaves no trace but the ledger row."""
    from apps.tasks import services as task_services
    from infrastructure.errors import ValidationFailed
    from infrastructure.events.models import OutboxEvent

    client = client_for(member)
    task_id = create_task(client, team.id)
    changes_before = TaskChange.objects.count()
    events_before = OutboxEvent.objects.count()
    original = task_services.apply_fields

    def failing_apply(**kwargs):
        original(**kwargs)
        raise ValidationFailed("injected failure after writes")

    monkeypatch.setattr(task_services, "apply_fields", failing_apply)
    [result] = push(client, op(team.id, task_id, base_version=1, patch={"status": "done"}))
    assert result["status"] == "rejected"
    assert TaskChange.objects.count() == changes_before
    assert OutboxEvent.objects.count() == events_before
    assert Task.objects.get(pk=task_id).version == 1
