import pytest

from apps.tasks.models import TaskChange

from .conftest import client_for, create_task, op, push

pytestmark = pytest.mark.django_db


def _pull_all(client, team_id, limit):
    seqs, since = [], 0
    while True:
        body = client.get(f"/api/v1/sync/pull?team_id={team_id}&since={since}&limit={limit}").json()
        seqs += [c["team_seq"] for c in body["changes"]]
        since = body["next_seq"]
        if not body["has_more"]:
            return seqs, since


def test_pull_returns_every_change_exactly_once_in_order(team, owner, member):
    for i in range(5):  # 6 changes per task: 30 in total
        task_id = create_task(client_for(owner if i % 2 else member), team.id, f"t{i}")
        push(client_for(member), op(team.id, task_id, base_version=1, patch={"status": "done"}))
        push(client_for(owner), op(team.id, task_id, base_version=2, patch={"priority": "low"}))
    log = list(TaskChange.objects.filter(team=team).order_by("team_seq")
               .values_list("team_seq", flat=True))
    assert len(log) >= 25
    seqs, last = _pull_all(client_for(member), team.id, limit=10)
    assert seqs == log
    assert seqs == list(range(1, len(log) + 1))
    assert last == log[-1]


def test_pull_is_scoped_per_team(team, member, other_team, outsider):
    create_task(client_for(member), team.id)
    create_task(client_for(outsider), other_team.id)
    create_task(client_for(member), team.id)
    seqs, _ = _pull_all(client_for(member), team.id, limit=3)
    assert seqs == list(range(1, 9))  # 4 initial-field changes per task, two tasks


def test_pull_includes_tombstones(team, member):
    client = client_for(member)
    task_id = create_task(client, team.id)
    _, since = _pull_all(client, team.id, limit=100)
    push(client, op(team.id, task_id, "delete", base_version=1))
    body = client.get(f"/api/v1/sync/pull?team_id={team.id}&since={since}").json()
    assert [c["field"] for c in body["changes"]] == ["deleted_at"]
    [snapshot] = body["tasks"]
    assert snapshot["id"] == str(task_id) and snapshot["deleted_at"] is not None


def test_pull_validates_parameters(team, member, outsider):
    client = client_for(member)
    assert client.get(f"/api/v1/sync/pull?team_id={team.id}").status_code == 400
    assert client.get(f"/api/v1/sync/pull?team_id={team.id}&since=0&limit=501").status_code == 400
    response = client_for(outsider).get(f"/api/v1/sync/pull?team_id={team.id}&since=0")
    assert response.status_code == 404


def test_empty_pull_keeps_cursor(team, member):
    body = client_for(member).get(f"/api/v1/sync/pull?team_id={team.id}&since=0").json()
    assert body == {"changes": [], "tasks": [], "next_seq": 0, "has_more": False}
