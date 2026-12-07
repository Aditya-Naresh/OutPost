import uuid

from django.conf import settings
from django.db import models


class TaskStatus(models.TextChoices):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    REVIEW = "review"
    DONE = "done"


class TaskPriority(models.TextChoices):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Task(models.Model):
    """Versioned task. Deletion sets deleted_at (tombstone) so pulls can report it."""

    # The client may supply the UUID on create, so offline-created tasks keep their id.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey("teams.Team", on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=TaskStatus.choices, default=TaskStatus.TODO)
    priority = models.CharField(max_length=20, choices=TaskPriority.choices,
                                default=TaskPriority.MEDIUM)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                 blank=True, related_name="+")
    version = models.IntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="+", db_column="created_by")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tasks"
        indexes = [
            models.Index(fields=["team", "status"], name="idx_tasks_team_status"),
            models.Index(fields=["team", "updated_at"], name="idx_tasks_team_updated"),
            models.Index(fields=["team", "created_at", "id"], name="idx_tasks_team_created"),
        ]

    def __str__(self) -> str:
        return self.title


class TaskChange(models.Model):
    """Append-only log of applied field changes. Drives delta pulls and field merges."""

    id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey("teams.Team", on_delete=models.CASCADE, related_name="+")
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="changes")
    field = models.CharField(max_length=50)
    value = models.JSONField(null=True)
    task_version = models.IntegerField()
    team_seq = models.BigIntegerField()
    op_id = models.UUIDField()
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="+", db_column="changed_by")
    committed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_changes"
        constraints = [
            models.UniqueConstraint(fields=["team", "team_seq"], name="uq_task_changes_team_seq"),
        ]
        indexes = [
            models.Index(fields=["task", "field", "task_version"], name="idx_task_changes_field"),
        ]

    def __str__(self) -> str:
        return f"{self.team_id}#{self.team_seq} {self.field}"
