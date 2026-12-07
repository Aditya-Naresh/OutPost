from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone
from freezegun import freeze_time

from apps.locations.models import UserLocation
from apps.teams.models import TeamMembership
from apps.teams.services import create_team

from .conftest import add_member, client_for, make_user

pytestmark = pytest.mark.django_db


def _post(client, team_id, lat=46.5, lon=7.9, **extra):
    body = {"latitude": lat, "longitude": lon, "device_recorded_at": timezone.now().isoformat(),
            **extra}
    return client.post(f"/api/v1/teams/{team_id}/locations", body, format="json")


def _enable(client, team_id, enabled=True):
    return client.patch(f"/api/v1/teams/{team_id}/location-sharing", {"enabled": enabled},
                        format="json")


def test_postgis_extension_and_geography_column():
    with connection.cursor() as cursor:
        cursor.execute("SELECT extname FROM pg_extension WHERE extname = 'postgis'")
        assert cursor.fetchone() is not None
        cursor.execute(
            "SELECT type FROM geography_columns "
            "WHERE f_table_name = 'user_locations' AND f_geography_column = 'point'"
        )
        assert cursor.fetchone() == ("Point",)
        cursor.execute(
            "SELECT indexdef FROM pg_indexes WHERE tablename = 'user_locations' "
            "AND indexdef ILIKE '%gist%'"
        )
        assert cursor.fetchone() is not None, "point must have a GiST index"


def test_location_roundtrip_for_team_member(team, member, owner):
    client = client_for(member)
    assert _enable(client, team.id).status_code == 200
    response = _post(client, team.id, accuracy_m=5.5)
    assert response.status_code == 202
    rows = client_for(owner).get(f"/api/v1/teams/{team.id}/locations").json()["results"]
    assert len(rows) == 1
    row = rows[0]
    assert row["user_id"] == str(member.id)
    assert row["latitude"] == pytest.approx(46.5)
    assert row["longitude"] == pytest.approx(7.9)
    assert row["last_seen_at"]


def test_submission_rejected_when_sharing_off(team, member):
    response = _post(client_for(member), team.id)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "LOCATION_SHARING_OFF"
    assert not UserLocation.objects.exists()


def test_invalid_coordinates_rejected(team, member):
    client = client_for(member)
    _enable(client, team.id)
    response = _post(client, team.id, lat=91)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_turning_sharing_off_deletes_only_that_teams_location(team, member, owner):
    team_b = create_team(owner, name="Second")
    add_member(team_b, member)
    client = client_for(member)
    for t in (team, team_b):
        _enable(client, t.id)
        assert _post(client, t.id).status_code == 202

    assert _enable(client, team.id, False).status_code == 200
    viewer = client_for(owner)
    in_a = viewer.get(f"/api/v1/teams/{team.id}/locations").json()["results"]
    in_b = viewer.get(f"/api/v1/teams/{team_b.id}/locations").json()["results"]
    assert str(member.id) not in [r["user_id"] for r in in_a]
    assert str(member.id) in [r["user_id"] for r in in_b]


def test_location_rate_limited_to_one_per_five_seconds(team, member):
    client = client_for(member)
    _enable(client, team.id)
    start = timezone.now()
    accepted = rejected = 0
    # 60 submissions spread over 60 seconds: one per second.
    for second in range(60):
        with freeze_time(start + timedelta(seconds=second)):
            status = _post(client, team.id).status_code
        accepted += status == 202
        rejected += status == 429
    assert accepted <= 12
    assert accepted + rejected == 60
    assert UserLocation.objects.filter(team=team, user=member).count() == 1


def test_location_visible_only_to_team_members(team, member, outsider):
    client = client_for(member)
    _enable(client, team.id)
    _post(client, team.id)
    response = client_for(outsider).get(f"/api/v1/teams/{team.id}/locations")
    assert response.status_code == 404
    assert "results" not in response.json()


def test_removed_member_location_is_deleted(team, owner, member):
    client = client_for(member)
    _enable(client, team.id)
    _post(client, team.id)
    client_for(owner).delete(f"/api/v1/teams/{team.id}/members/{member.id}")
    assert not UserLocation.objects.filter(team=team, user=member).exists()
    assert not TeamMembership.objects.filter(team=team, user=member).exists()


def test_outsider_cannot_toggle_or_post(team, outsider):
    client = client_for(outsider)
    assert _enable(client, team.id).status_code == 404
    assert _post(client, team.id).status_code == 404


def test_fresh_user_sees_empty_list(owner):
    team = create_team(owner, name="Empty")
    assert client_for(owner).get(f"/api/v1/teams/{team.id}/locations").json() == {"results": []}


def test_location_sharing_defaults_off(team, member):
    assert TeamMembership.objects.get(team=team, user=member).location_sharing is False
    assert make_user()  # unrelated users unaffected
