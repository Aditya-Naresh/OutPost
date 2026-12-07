"""Offline sync engine: push (apply queued operations) and pull (delta by team sequence).

Push, per operation, in request order, each in its own transaction:

1. Claim (user, op_id) in sync_operations. If it already exists, replay the stored response.
2. Check team membership, then lock the team row so team_seq is assigned in commit order.
3. Create / update (with field-level merge) / delete through apps.tasks services, which
   write task_changes and an outbox event in the same transaction.
4. Store the status and response on the ledger row and commit.
"""

import logging
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.notifications.models import Device
from apps.tasks import selectors as task_selectors
from apps.tasks import services as task_services
from apps.tasks.models import Task
from apps.teams.selectors import is_member, require_membership
from apps.teams.services import lock_team
from infrastructure.errors import DomainError, NotFound, ValidationFailed

from .commands import SyncCommand
from .merge import merge_patch
from .models import SyncOperation, SyncStatus

logger = logging.getLogger(__name__)


class Rejected(DomainError):
    """Operation-level rejection. Recorded on the ledger; never fails the whole batch."""


def _result(command: SyncCommand, status: str, *, version: int | None = None,
            conflicts: list | None = None, error: dict | None = None,
            task: Task | None = None) -> dict[str, Any]:
    return {
        "op_id": str(command.op_id),
        "status": status,
        "entity_version": version,
        "conflicts": conflicts or [],
        "error": error,
        "task": task_selectors.task_snapshot(task) if task is not None else None,
    }


def _rejected(command: SyncCommand, code: str, message: str, details: Any = None,
              task: Task | None = None) -> dict[str, Any]:
    error = {"code": code, "message": message}
    if details:
        error["details"] = details
    return _result(command, SyncStatus.REJECTED, error=error,
                   version=task.version if task else None, task=task)


def _apply(user: User, command: SyncCommand) -> dict[str, Any]:
    """Runs inside the operation's transaction, after the ledger row is claimed."""
    if not is_member(user.id, command.team_id):
        return _rejected(command, "NOT_A_MEMBER", "You are not a member of this team.")

    team = lock_team(command.team_id)

    if command.op_type == "create":
        if command.base_version not in (None, 0):
            raise ValidationFailed(details={"base_version": ["Must be 0 for create."]})
        fields = task_services.clean_fields(team.id, command.patch, creating=True)
        task = task_services.create_task(team=team, actor=user, task_id=command.entity_id,
                                         fields=fields, op_id=command.op_id)
        return _result(command, SyncStatus.APPLIED, version=task.version, task=task)

    task = Task.objects.select_for_update().filter(pk=command.entity_id, team=team).first()
    if task is None:
        # Also covers an entity_id that belongs to a different team.
        raise NotFound("Task not found in this team.")
    if task.deleted_at is not None:
        return _rejected(command, "TASK_DELETED", "This task has been deleted.", task=task)

    if command.op_type == "delete":
        task = task_services.delete_task(team=team, task=task, actor=user, op_id=command.op_id)
        return _result(command, SyncStatus.APPLIED, version=task.version, task=task)

    # update
    if command.base_version is None or command.base_version < 1:
        raise ValidationFailed(details={"base_version": ["Required for update (>= 1)."]})
    if command.base_version > task.version:
        raise ValidationFailed(details={"base_version": ["Ahead of the server version."]})
    if not command.patch:
        raise ValidationFailed(details={"patch": ["Nothing to update."]})

    fields = task_services.clean_fields(team.id, command.patch, creating=False)
    current = {name: getattr(task, name) for name in fields}
    changed_by_others = (
        task_selectors.fields_changed_by_others(task, since_version=command.base_version,
                                                user=user)
        if command.base_version < task.version else set()
    )
    server_version = task.version
    merged = merge_patch(patch=fields, current=current, base_version=command.base_version,
                         server_version=server_version, changed_by_others=changed_by_others)
    task = task_services.apply_fields(team=team, task=task, actor=user, fields=merged.apply,
                                      op_id=command.op_id)
    if merged.conflicts and merged.apply:
        status = SyncStatus.PARTIAL_CONFLICT
    elif merged.conflicts:
        status = SyncStatus.CONFLICT
    else:
        status = SyncStatus.APPLIED
    return _result(command, status, version=task.version, conflicts=merged.conflicts, task=task)


def process_operation(user: User, command: SyncCommand, device_id: UUID | None) -> dict:
    with transaction.atomic():
        try:
            with transaction.atomic():
                ledger = SyncOperation.objects.create(
                    user=user, op_id=command.op_id, device_id=device_id,
                    entity_type=command.entity_type, entity_id=command.entity_id,
                    base_version=command.base_version, status=SyncStatus.REJECTED,
                )
        except IntegrityError:
            # Retry of an operation we already processed (or one committing right now:
            # the unique index makes us wait for it). Replay the stored response.
            existing = SyncOperation.objects.get(user=user, op_id=command.op_id)
            return existing.response

        try:
            with transaction.atomic():  # savepoint: a rejection rolls back partial writes
                response = _apply(user, command)
        except DomainError as exc:
            response = _rejected(command, exc.code, exc.message, exc.details)

        ledger.status = response["status"]
        ledger.response = response
        ledger.save(update_fields=["status", "response"])
        return response


def push(user: User, commands: list[SyncCommand], device_id: UUID | None) -> list[dict]:
    if device_id is not None and not Device.objects.filter(id=device_id, user=user).exists():
        device_id = None  # unknown or foreign device ids are not recorded
    return [process_operation(user, command, device_id) for command in commands]


def pull(user: User, team_id: UUID | str, *, since: int, limit: int | None = None) -> dict:
    """Changes with team_seq > since in ascending order, plus snapshots of their tasks."""
    require_membership(user, team_id)
    limit = limit or settings.SYNC_PULL_DEFAULT_LIMIT
    rows = task_selectors.changes_after(team_id, since=since, limit=limit)
    has_more = len(rows) > limit
    rows = rows[:limit]
    tasks = task_selectors.tasks_by_ids({row.task_id for row in rows}) if rows else []
    return {
        "changes": [
            {
                "team_seq": row.team_seq,
                "task_id": str(row.task_id),
                "field": row.field,
                "value": row.value,
                "task_version": row.task_version,
                "op_id": str(row.op_id),
                "changed_by": str(row.changed_by_id),
                "committed_at": row.committed_at.isoformat().replace("+00:00", "Z"),
            }
            for row in rows
        ],
        "tasks": [task_selectors.task_snapshot(task) for task in tasks],
        "next_seq": rows[-1].team_seq if rows else since,
        "has_more": has_more,
    }
