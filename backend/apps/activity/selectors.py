"""Read-only activity feed derived from task_changes. No storage of its own."""

from uuid import UUID

from apps.accounts.models import User
from apps.tasks.models import TaskChange
from apps.teams.selectors import require_membership
from infrastructure.api.serialization import iso


def activity_page(user: User, team_id: UUID | str, *, before_seq: int | None,
                  limit: int) -> list[TaskChange]:
    require_membership(user, team_id)
    qs = TaskChange.objects.select_related("task", "changed_by").filter(team_id=team_id)
    if before_seq is not None:
        qs = qs.filter(team_seq__lt=before_seq)
    return list(qs.order_by("-team_seq")[: limit + 1])


def activity_item(change: TaskChange) -> dict:
    return {
        "team_seq": change.team_seq,
        "task_id": str(change.task_id),
        "task_title": change.task.title,
        "field": change.field,
        "value": change.value,
        "task_version": change.task_version,
        "changed_by": {"id": str(change.changed_by_id),
                       "display_name": change.changed_by.display_name},
        "committed_at": iso(change.committed_at),
    }
