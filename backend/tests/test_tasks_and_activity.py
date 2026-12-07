import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .conftest import client_for, create_task, make_user, op, push

pytestmark = pytest.mark.django_db


def test_task_list_excludes_tombstones_by_default(team, member):
    client = client_for(member)
    keep = create_task(client, team.id, "keep")
    gone = create_task(client, team.id, "gone")
    push(client, op(team.id, gone, "delete", base_version=1))

    ids = [t["id"] for t in client.get(f"/api/v1/teams/{team.id}/tasks").json()["results"]]
    assert ids == [str(keep)]
    rows = client.get(f"/api/v1/teams/{team.id}/tasks?include_deleted=true").json()["results"]
    assert {r["id"]: r["deleted_at"] is not None for r in rows} == {str(keep): False,
                                                                    str(gone): True}


def test_task_list_filters_and_paginates(team, owner, member):
    client = client_for(member)
    for i in range(5):
        create_task(client, team.id, f"t{i}", status="done" if i % 2 else "todo",
                    assignee_id=str(owner.id) if i == 0 else None)
    done = client.get(f"/api/v1/teams/{team.id}/tasks?status=done").json()["results"]
    assert len(done) == 2
    mine = client.get(f"/api/v1/teams/{team.id}/tasks?assignee_id={owner.id}").json()["results"]
    assert len(mine) == 1 and mine[0]["assignee"]["display_name"] == owner.display_name
    first = client.get(f"/api/v1/teams/{team.id}/tasks?limit=3").json()
    second = client.get(f"/api/v1/teams/{team.id}/tasks?limit=3&cursor={first['next_cursor']}")
    ids = [t["id"] for t in first["results"] + second.json()["results"]]
    assert len(ids) == len(set(ids)) == 5


def test_cross_team_task_access_returns_404(team, member, other_team, outsider):
    foreign = create_task(client_for(outsider), other_team.id, "secret")
    response = client_for(member).get(f"/api/v1/tasks/{foreign}")
    assert response.status_code == 404
    assert "title" not in response.content.decode()


def test_task_list_avoids_n_plus_one(team, member, owner):
    client = client_for(member)
    assignees = [owner, member]

    def count_queries():
        with CaptureQueriesContext(connection) as ctx:
            response = client.get(f"/api/v1/teams/{team.id}/tasks?limit=100")
        assert response.status_code == 200
        return len(ctx.captured_queries)

    for i in range(10):
        create_task(client, team.id, f"a{i}", assignee_id=str(assignees[i % 2].id))
    small = count_queries()
    for i in range(40):
        create_task(client, team.id, f"b{i}", assignee_id=str(assignees[i % 2].id))
    assert count_queries() == small


def test_activity_feed_newest_first_and_paginated(team, member):
    client = client_for(member)
    for i in range(15):
        create_task(client, team.id, f"t{i}")  # 4 changes each: 60 items
    first = client.get(f"/api/v1/teams/{team.id}/activity?limit=50").json()
    assert len(first["results"]) == 50
    seqs = [item["team_seq"] for item in first["results"]]
    assert seqs == sorted(seqs, reverse=True)
    second = client.get(
        f"/api/v1/teams/{team.id}/activity?limit=50&cursor={first['next_cursor']}").json()
    assert len(second["results"]) == 10
    assert not set(seqs) & {item["team_seq"] for item in second["results"]}
    assert second["next_cursor"] is None


def test_activity_requires_membership(team):
    response = client_for(make_user()).get(f"/api/v1/teams/{team.id}/activity")
    assert response.status_code == 404


def test_rest_has_no_task_write_path(team, member):
    client = client_for(member)
    task_id = create_task(client, team.id)
    assert client.post(f"/api/v1/teams/{team.id}/tasks", {"title": "x"},
                       format="json").status_code == 405
    assert client.patch(f"/api/v1/tasks/{task_id}", {"title": "x"},
                        format="json").status_code == 405
