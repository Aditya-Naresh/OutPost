"""Task writes. Called by the sync engine, which owns the transaction and the team lock.

Every function here expects to run inside transaction.atomic() with the task's team row
already locked through apps.teams.services.lock_team, so sequence numbers are assigned in
commit order.
"""

from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.notifications.services import queue_assignment_push
from apps.teams.models import Team, TeamMembership
from apps.teams.services import allocate_seqs
from infrastructure.errors import DomainError, ValidationFailed
from infrastructure.events.outbox import EventType, write_event

from .models import Task, TaskChange, TaskPriority, TaskStatus
from .selectors import task_snapshot

EDITABLE_FIELDS = ("title", "status", "priority", "assignee_id")


class DuplicateEntity(DomainError):
    code = "DUPLICATE_ENTITY"
    default_message = "A task with this id already exists."


class TaskDeleted(DomainError):
    code = "TASK_DELETED"
    default_message = "This task has been deleted."


def clean_fields(team_id: UUID, patch: dict[str, Any], *, creating: bool) -> dict[str, Any]:
    """Validate a patch. Returns normalized values keyed by model attribute name."""
    errors: dict[str, list[str]] = {}
    unknown = set(patch) - set(EDITABLE_FIELDS)
    if unknown:
        errors["patch"] = [f"Unknown or read-only fields: {', '.join(sorted(unknown))}"]
    cleaned: dict[str, Any] = {}

    if "title" in patch:
        title = patch["title"]
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
            errors["title"] = ["Title must be 1 to 200 characters."]
        else:
            cleaned["title"] = title.strip()
    elif creating:
        errors["title"] = ["Title is required."]

    if "status" in patch:
        if patch["status"] not in TaskStatus.values:
            errors["status"] = [f"Must be one of {', '.join(TaskStatus.values)}."]
        else:
            cleaned["status"] = patch["status"]

    if "priority" in patch:
        if patch["priority"] not in TaskPriority.values:
            errors["priority"] = [f"Must be one of {', '.join(TaskPriority.values)}."]
        else:
            cleaned["priority"] = patch["priority"]

    if "assignee_id" in patch:
        assignee = patch["assignee_id"]
        if assignee is None:
            cleaned["assignee_id"] = None
        else:
            try:
                assignee_uuid = UUID(str(assignee))
            except ValueError:
                errors["assignee_id"] = ["Must be a UUID or null."]
            else:
                if not TeamMembership.objects.filter(team_id=team_id,
                                                     user_id=assignee_uuid).exists():
                    errors["assignee_id"] = ["Assignee must be a member of the team."]
                else:
                    cleaned["assignee_id"] = assignee_uuid

    if errors:
        raise ValidationFailed(details=errors)
    return cleaned


def _json_value(value: Any) -> Any:
    return str(value) if isinstance(value, UUID) else value


def _record_changes(team: Team, task: Task, fields: dict[str, Any], actor: User,
                    op_id: UUID) -> list[TaskChange]:
    seqs = allocate_seqs(team, len(fields))
    changes = [
        TaskChange(
            team_id=team.id, task=task, field=field, value=_json_value(value),
            task_version=task.version, team_seq=seq, op_id=op_id, changed_by=actor,
        )
        for (field, value), seq in zip(fields.items(), seqs, strict=True)
    ]
    return TaskChange.objects.bulk_create(changes)


def create_task(*, team: Team, actor: User, task_id: UUID, fields: dict[str, Any],
                op_id: UUID) -> Task:
    if Task.objects.filter(pk=task_id).exists():
        raise DuplicateEntity()
    task = Task(
        id=task_id,
        team=team,
        created_by=actor,
        version=1,
        title=fields["title"],
        status=fields.get("status", TaskStatus.TODO),
        priority=fields.get("priority", TaskPriority.MEDIUM),
        assignee_id=fields.get("assignee_id"),
    )
    try:
        with transaction.atomic():
            task.save(force_insert=True)
    except IntegrityError:
        raise DuplicateEntity() from None

    initial = {
        "title": task.title,
        "status": task.status,
        "priority": task.priority,
        "assignee_id": task.assignee_id,
    }
    _record_changes(team, task, initial, actor, op_id)
    event = write_event(team.id, EventType.TASK_CREATED,
                        {"task": task_snapshot(task), "op_id": str(op_id),
                         "changed_by": str(actor.id), "fields": list(initial)})
    if task.assignee_id and task.assignee_id != actor.id:
        queue_assignment_push(event.id)
    return task


def apply_fields(*, team: Team, task: Task, actor: User, fields: dict[str, Any],
                 op_id: UUID) -> Task:
    """Apply already-merged fields as one new version. No-op when fields is empty."""
    if task.deleted_at is not None:
        raise TaskDeleted()
    if not fields:
        return task
    for name, value in fields.items():
        setattr(task, name, value)
    task.version += 1
    task.save(update_fields=[*fields.keys(), "version", "updated_at"])
    _record_changes(team, task, fields, actor, op_id)
    event = write_event(team.id, EventType.TASK_UPDATED,
                        {"task": task_snapshot(task), "op_id": str(op_id),
                         "changed_by": str(actor.id), "fields": list(fields)})
    if "assignee_id" in fields and fields["assignee_id"] and fields["assignee_id"] != actor.id:
        queue_assignment_push(event.id)
    return task


def delete_task(*, team: Team, task: Task, actor: User, op_id: UUID) -> Task:
    if task.deleted_at is not None:
        raise TaskDeleted()
    task.deleted_at = timezone.now()
    task.version += 1
    task.save(update_fields=["deleted_at", "version", "updated_at"])
    _record_changes(team, task, {"deleted_at": task.deleted_at.isoformat()}, actor, op_id)
    write_event(team.id, EventType.TASK_UPDATED,
                {"task": task_snapshot(task), "op_id": str(op_id),
                 "changed_by": str(actor.id), "fields": ["deleted_at"]})
    return task
