import hashlib
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone
from freezegun import freeze_time

from apps.teams.models import Invitation, TeamMembership, TeamRole

from .conftest import add_member, client_for, make_user

pytestmark = pytest.mark.django_db


def test_team_creation_makes_caller_owner(owner):
    client = client_for(owner)
    created = client.post("/api/v1/teams", {"name": "Field Crew"}, format="json")
    assert created.status_code == 201
    detail = client.get(f"/api/v1/teams/{created.json()['id']}").json()
    assert [(m["user_id"], m["role"]) for m in detail["members"]] == [(str(owner.id), "owner")]


def test_list_teams_is_cursor_paginated(owner):
    client = client_for(owner)
    for i in range(3):
        client.post("/api/v1/teams", {"name": f"T{i}"}, format="json")
    first = client.get("/api/v1/teams?limit=2").json()
    assert len(first["results"]) == 2 and first["next_cursor"]
    second = client.get(f"/api/v1/teams?limit=2&cursor={first['next_cursor']}").json()
    assert len(second["results"]) == 1 and second["next_cursor"] is None
    names = [t["name"] for t in first["results"] + second["results"]]
    assert sorted(names) == ["T0", "T1", "T2"]


def test_non_member_gets_404_not_403(team, outsider):
    response = client_for(outsider).get(f"/api/v1/teams/{team.id}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_invitation_accept_adds_member_once(team, owner):
    invitee = make_user()
    created = client_for(owner).post(f"/api/v1/teams/{team.id}/invitations")
    assert created.status_code == 201
    token = created.json()["token"]
    assert created.json()["expires_at"]

    invitee_client = client_for(invitee)
    first = invitee_client.post("/api/v1/invitations/accept", {"token": token}, format="json")
    assert first.status_code == 200
    second = invitee_client.post("/api/v1/invitations/accept", {"token": token}, format="json")
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "ALREADY_MEMBER"
    assert TeamMembership.objects.filter(team=team, user=invitee).count() == 1


def test_non_owner_cannot_create_invitation(team, member):
    response = client_for(member).post(f"/api/v1/teams/{team.id}/invitations")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert not Invitation.objects.filter(team=team).exists()


def test_invitation_token_stored_only_as_hash(team, owner):
    raw = client_for(owner).post(f"/api/v1/teams/{team.id}/invitations").json()["token"]
    digest = hashlib.sha256(raw.encode()).hexdigest()
    with connection.cursor() as cursor:
        cursor.execute("SELECT * FROM invitations")
        rows = cursor.fetchall()
    flattened = " ".join(str(value) for row in rows for value in row)
    assert raw not in flattened
    assert Invitation.objects.filter(token_hash=digest).exists()


def test_expired_or_reused_invitation_rejected(team, owner):
    client = client_for(owner)
    expired_token = client.post(f"/api/v1/teams/{team.id}/invitations").json()["token"]
    used_token = client.post(f"/api/v1/teams/{team.id}/invitations").json()["token"]
    client_for(make_user()).post("/api/v1/invitations/accept", {"token": used_token},
                                 format="json")

    late, reuser = make_user(), make_user()
    with freeze_time(timezone.now() + timedelta(hours=72, seconds=1)):
        response = client_for(late).post("/api/v1/invitations/accept",
                                         {"token": expired_token}, format="json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVITATION_INVALID"

    response = client_for(reuser).post("/api/v1/invitations/accept", {"token": used_token},
                                       format="json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVITATION_INVALID"
    assert not TeamMembership.objects.filter(user__in=[late, reuser]).exists()


def test_owner_cannot_remove_themselves_when_last_owner(team, owner):
    response = client_for(owner).delete(f"/api/v1/teams/{team.id}/members/{owner.id}")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "LAST_OWNER"
    assert TeamMembership.objects.filter(team=team, user=owner, role=TeamRole.OWNER).exists()


def test_owner_can_leave_when_another_owner_exists(team, owner):
    second = make_user()
    add_member(team, second, TeamRole.OWNER)
    response = client_for(owner).delete(f"/api/v1/teams/{team.id}/members/{owner.id}")
    assert response.status_code == 204


def test_owner_removes_member_and_member_cannot_remove(team, owner, member):
    assert client_for(member).delete(
        f"/api/v1/teams/{team.id}/members/{owner.id}").status_code == 403
    assert client_for(owner).delete(
        f"/api/v1/teams/{team.id}/members/{member.id}").status_code == 204
    assert not TeamMembership.objects.filter(team=team, user=member).exists()
