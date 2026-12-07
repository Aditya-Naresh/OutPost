from typing import Any
from uuid import UUID

from django.db.models import Q

from apps.accounts.models import User
from apps.teams.selectors import require_membership
from infrastructure.api.serialization import iso
from infrastructure.errors import NotFound

from .models import Task, TaskChange


def task_snapshot(task: Task) -> dict[str, Any]:
    return {
        "id": str(task.id),
        "team_id": str(task.team_id),
        "title": task.title,
        "status": task.status,
        "priority": task.priority,
        "assignee_id": str(task.assignee_id) if task.assignee_id else None,
        "version": task.version,
        "created_by": str(task.created_by_id),
        "created_at": iso(task.created_at),
        "updated_at": iso(task.updated_at),
        "deleted_at": iso(task.deleted_at),
    }


def task_detail(task: Task) -> dict[str, Any]:
    body = task_snapshot(task)
    body["assignee"] = (
        {"id": str(task.assignee_id), "display_name": task.assignee.display_name}
        if task.assignee_id else None
    )
    body["creator"] = {"id": str(task.created_by_id), "display_name": task.created_by.display_name}
    return body


def get_task_for_user(user: User, task_id: UUID | str) -> Task:
    """Includes tombstones. A task in a team the caller is not in is NOT_FOUND."""
    task = (
        Task.objects.select_related("assignee", "created_by")
        .filter(pk=task_id, team__memberships__user=user)
        .first()
    )
    if task is None:
        raise NotFound("Task not found.")
    return task


def list_team_tasks(
    user: User,
    team_id: UUID | str,
    *,
    status: str | None,
    assignee_id: str | None,
    include_deleted: bool,
    after: tuple[str, str] | None,
    limit: int,
) -> list[Task]:
    """Keyset page ordered by (created_at, id). select_related keeps it to one query."""
    require_membership(user, team_id)
    qs = Task.objects.select_related("assignee", "created_by").filter(team_id=team_id)
    if not include_deleted:
        qs = qs.filter(deleted_at__isnull=True)
    if status:
        qs = qs.filter(status=status)
    if assignee_id:
        qs = qs.filter(assignee_id=assignee_id)
    if after:
        created_at, task_id = after
        qs = qs.filter(Q(created_at__gt=created_at) | Q(created_at=created_at, id__gt=task_id))
    return list(qs.order_by("created_at", "id")[: limit + 1])


def fields_changed_by_others(task: Task, *, since_version: int, user: User) -> set[str]:
    """Fields another user changed after since_version. Used by the field-level merge."""
    return set(
        TaskChange.objects.filter(task=task, task_version__gt=since_version)
        .exclude(changed_by=user)
        .values_list("field", flat=True)
    )


def changes_after(team_id: UUID | str, *, since: int, limit: int) -> list[TaskChange]:
    return list(
        TaskChange.objects.filter(team_id=team_id, team_seq__gt=since)
        .order_by("team_seq")[: limit + 1]
    )


def tasks_by_ids(ids: set[UUID]) -> list[Task]:
    return list(Task.objects.filter(id__in=ids).order_by("id"))
