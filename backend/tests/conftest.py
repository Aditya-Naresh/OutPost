import itertools
import uuid

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_pair
from apps.teams.models import TeamMembership, TeamRole
from apps.teams.services import create_team

PASSWORD = "correct-horse-battery-staple"
_counter = itertools.count()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def make_user(name: str | None = None) -> User:
    n = next(_counter)
    name = name or f"User {n}"
    return User.objects.create_user(f"user{n}-{uuid.uuid4().hex[:6]}@example.test", PASSWORD, name)


def client_for(user: User | None) -> APIClient:
    client = APIClient()
    if user is not None:
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_pair(user)['access']}")
    return client


def add_member(team, user, role=TeamRole.MEMBER, *, sharing=False) -> TeamMembership:
    return TeamMembership.objects.create(team=team, user=user, role=role,
                                         location_sharing=sharing)


@pytest.fixture
def owner(db):
    return make_user("Olive Owner")


@pytest.fixture
def member(db):
    return make_user("Max Member")


@pytest.fixture
def outsider(db):
    return make_user("Oscar Outsider")


@pytest.fixture
def team(owner, member):
    team = create_team(owner, name="Alpha")
    add_member(team, member)
    return team


@pytest.fixture
def other_team(outsider):
    return create_team(outsider, name="Bravo")


def op(team_id, entity_id, op_type="update", *, base_version=None, patch=None, op_id=None):
    return {
        "op_id": str(op_id or uuid.uuid4()),
        "team_id": str(team_id),
        "entity_type": "task",
        "entity_id": str(entity_id),
        "op_type": op_type,
        "base_version": base_version,
        "patch": patch or {},
    }


def push(client: APIClient, *operations):
    response = client.post("/api/v1/sync/push", {"operations": list(operations)}, format="json")
    assert response.status_code == 200, response.content
    return response.json()["results"]


def create_task(client: APIClient, team_id, title="Task", **fields):
    task_id = uuid.uuid4()
    [result] = push(client, op(team_id, task_id, "create", base_version=0,
                               patch={"title": title, **fields}))
    assert result["status"] == "applied", result
    return task_id
