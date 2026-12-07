"""Seed fictional demo data. Safe to run any number of times.

Users, the team and memberships are matched by fixed identifiers. Tasks are created through
the sync engine with fixed op_ids, so a second run replays the stored responses from the
idempotency ledger and writes nothing new.
"""

import os
import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.sync.commands import SyncCommand
from apps.sync.services import process_operation
from apps.teams.models import Team, TeamMembership, TeamRole

NAMESPACE = uuid.UUID("6f0e1f7c-2a8b-4c55-9d0e-0a1b2c3d4e5f")
TEAM_ID = uuid.uuid5(NAMESPACE, "team:north-ridge")

USERS = [
    ("avery@demo.outpost.test", "Avery Field", TeamRole.OWNER),
    ("jordan@demo.outpost.test", "Jordan Ridge", TeamRole.MEMBER),
    ("sam@demo.outpost.test", "Sam Harbor", TeamRole.MEMBER),
]

TASKS = [
    ("Inspect north fence line", "in_progress", "high", 1),
    ("Replace trail marker 14", "todo", "medium", 2),
    ("Log water level at creek gauge", "todo", "critical", 0),
    ("Photograph washout near bridge", "review", "high", 1),
    ("Restock first-aid kit at base hut", "done", "low", 2),
]


class Command(BaseCommand):
    help = "Create or refresh the demo team with fictional users and sample tasks."

    def handle(self, *args, **options):
        password = os.environ.get("DEMO_PASSWORD")
        if not password:
            if not settings.DEBUG:
                raise CommandError("Set DEMO_PASSWORD to seed outside development.")
            password = "demo-only-password-2026"  # documented dev-only default

        with transaction.atomic():
            users = []
            for email, name, _role in USERS:
                user, created = User.objects.get_or_create(email=email,
                                                           defaults={"display_name": name})
                if created or not user.check_password(password):
                    user.set_password(password)
                    user.save(update_fields=["password"])
                users.append(user)

            team, _ = Team.objects.get_or_create(
                id=TEAM_ID, defaults={"name": "North Ridge Survey Crew", "created_by": users[0]}
            )
            for user, (_, _, role) in zip(users, USERS, strict=True):
                TeamMembership.objects.get_or_create(
                    team=team, user=user, defaults={"role": role, "location_sharing": True}
                )

        created = 0
        for index, (title, status, priority, assignee_index) in enumerate(TASKS):
            command = SyncCommand(
                op_id=uuid.uuid5(NAMESPACE, f"op:create-task:{index}"),
                team_id=team.id,
                entity_type="task",
                entity_id=uuid.uuid5(NAMESPACE, f"task:{index}"),
                op_type="create",
                base_version=0,
                patch={"title": title, "status": status, "priority": priority,
                       "assignee_id": str(users[assignee_index].id)},
            )
            result = process_operation(users[0], command, device_id=None)
            if result["status"] != "applied":
                raise CommandError(f"Seeding task {index} failed: {result}")
            created += 1

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready: {len(users)} users, team '{team.name}', {created} tasks."
        ))
