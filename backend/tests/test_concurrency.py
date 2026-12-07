"""Concurrency tests against real PostgreSQL row locks.

These use transactional_db (TransactionTestCase semantics): every request commits, and
threads use their own connections, so SELECT ... FOR UPDATE behaves as in production.
"""

import json
import threading
import uuid

import pytest
from django.db import connection

from apps.sync.models import SyncOperation
from apps.tasks.models import Task, TaskChange
from apps.teams.services import create_team

from .conftest import add_member, client_for, create_task, make_user, op, push

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.concurrency]


def run_concurrently(*callables):
    """Start all callables at the same moment; return their results in order."""
    barrier = threading.Barrier(len(callables))
    results: list = [None] * len(callables)
    errors: list = []

    def worker(index, fn):
        try:
            barrier.wait()
            results[index] = fn()
        except Exception as exc:  # surfaced below
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(i, fn)) for i, fn in enumerate(callables)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not errors, errors
    return results


def test_same_base_version_exactly_one_winner_per_field(team, owner, member):
    task_id = create_task(client_for(owner), team.id)
    a, b = client_for(owner), client_for(member)

    [ra], [rb] = run_concurrently(
        lambda: push(a, op(team.id, task_id, base_version=1, patch={"status": "done"})),
        lambda: push(b, op(team.id, task_id, base_version=1, patch={"status": "review"})),
    )
    statuses = sorted([ra["status"], rb["status"]])
    assert statuses == ["applied", "conflict"]
    loser = ra if ra["status"] == "conflict" else rb
    winner = rb if loser is ra else ra
    task = Task.objects.get(pk=task_id)
    assert task.version == 2
    assert loser["conflicts"][0]["server_value"] == task.status
    assert task.status == ("done" if winner is ra else "review")


def test_many_writers_never_lose_or_duplicate_operations(team, owner, member):
    task_id = create_task(client_for(owner), team.id)
    clients = [client_for(owner), client_for(member)]
    op_ids = [uuid.uuid4() for _ in range(10)]

    def writer(i):
        return push(clients[i % 2], op(team.id, task_id, base_version=1, op_id=op_ids[i],
                                       patch={"title": f"title {i}"}))

    results = run_concurrently(*[lambda i=i: writer(i) for i in range(10)])
    assert all(r[0]["status"] == "applied" for r in results)
    assert SyncOperation.objects.filter(op_id__in=op_ids).count() == 10
    title_changes = TaskChange.objects.filter(task_id=task_id, field="title", op_id__in=op_ids)
    assert title_changes.count() == 10
    assert Task.objects.get(pk=task_id).version == 11


def test_concurrent_replays_apply_once(team, member):
    task_id = create_task(client_for(member), team.id)
    operation = op(team.id, task_id, base_version=1, patch={"status": "done"})
    client = client_for(member)
    results = run_concurrently(*[lambda: push(client, operation) for _ in range(5)])
    # JSONB does not keep key order, so compare the responses as data, not text.
    canonical = {json.dumps(r, sort_keys=True) for r in results}
    assert len(canonical) == 1, "every replay returns the same response"
    assert SyncOperation.objects.filter(op_id=operation["op_id"]).count() == 1
    assert TaskChange.objects.filter(op_id=operation["op_id"]).count() == 1


def test_sequences_gapless_and_ordered_with_two_teams_writing(owner, member):
    team_a = create_team(owner, name="A")
    team_b = create_team(owner, name="B")
    add_member(team_a, member)
    add_member(team_b, member)
    writers = []
    for t in (team_a, team_b):
        for user in (owner, member):
            client = client_for(user)
            writers.append(lambda c=client, team_id=t.id: [create_task(c, team_id)
                                                          for _ in range(3)])
    run_concurrently(*writers)

    for t in (team_a, team_b):
        seqs, since = [], 0
        reader = client_for(member)
        while True:
            body = reader.get(f"/api/v1/sync/pull?team_id={t.id}&since={since}&limit=7").json()
            seqs += [c["team_seq"] for c in body["changes"]]
            since = body["next_seq"]
            if not body["has_more"]:
                break
        assert seqs == list(range(1, 25)), f"team {t.name}: 6 tasks x 4 fields, gapless"


def test_concurrent_location_submissions_accept_one(team, member):
    client = client_for(member)
    client.patch(f"/api/v1/teams/{team.id}/location-sharing", {"enabled": True}, format="json")
    body = {"latitude": 1.0, "longitude": 2.0, "device_recorded_at": "2026-12-06T10:00:00Z"}
    clients = [client_for(member) for _ in range(6)]
    codes = run_concurrently(*[
        lambda c=c: c.post(f"/api/v1/teams/{team.id}/locations", body, format="json").status_code
        for c in clients
    ])
    assert sorted(codes) == [202] + [429] * 5


def test_concurrent_invitation_accept_by_same_user(team, owner):
    invitee = make_user()
    token = client_for(owner).post(f"/api/v1/teams/{team.id}/invitations").json()["token"]
    clients = [client_for(invitee) for _ in range(4)]
    codes = run_concurrently(*[
        lambda c=c: c.post("/api/v1/invitations/accept", {"token": token},
                           format="json").status_code
        for c in clients
    ])
    assert sorted(codes) == [200, 409, 409, 409]
