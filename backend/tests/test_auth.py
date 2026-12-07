import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from infrastructure.api.throttles import LoginThrottle

from .conftest import PASSWORD, client_for, make_user

pytestmark = pytest.mark.django_db


def _token(client, email, password=PASSWORD):
    return client.post("/api/v1/auth/token", {"email": email, "password": password},
                       format="json")


def test_register_creates_account_without_password_in_response():
    response = APIClient().post("/api/v1/auth/register", {
        "email": "New.Person@Example.test", "password": "a-very-long-password-1",
        "display_name": "New Person"}, format="json")
    assert response.status_code == 201
    body = response.json()
    assert set(body) >= {"id", "email", "display_name"}
    assert body["email"] == "new.person@example.test"
    assert "password" not in body


def test_register_rejects_duplicate_email():
    user = make_user()
    response = APIClient().post("/api/v1/auth/register", {
        "email": user.email.upper(), "password": "a-very-long-password-1",
        "display_name": "Dup"}, format="json")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_TAKEN"


def test_register_rejects_weak_password_with_envelope():
    response = APIClient().post("/api/v1/auth/register", {
        "email": "weak@example.test", "password": "short", "display_name": "W"}, format="json")
    assert response.status_code == 400
    body = response.json()["error"]
    assert body["code"] == "VALIDATION_ERROR"
    assert "password" in body["details"]


def test_login_returns_pair_and_wrong_password_is_401():
    user = make_user()
    ok = _token(APIClient(), user.email)
    assert ok.status_code == 200
    assert {"access", "refresh"} <= set(ok.json())
    bad = _token(APIClient(), user.email, "wrong-password")
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_refresh_rotation_issues_new_pair_and_old_token_is_rejected():
    user = make_user()
    refresh_a = _token(APIClient(), user.email).json()["refresh"]
    first = APIClient().post("/api/v1/auth/token/refresh", {"refresh": refresh_a}, format="json")
    assert first.status_code == 200
    assert first.json()["refresh"] != refresh_a
    again = APIClient().post("/api/v1/auth/token/refresh", {"refresh": refresh_a}, format="json")
    assert again.status_code == 401
    assert again.json()["error"]["code"] == "TOKEN_INVALID"


def test_refresh_token_reuse_revokes_every_session():
    user = make_user()
    session_one = _token(APIClient(), user.email).json()["refresh"]
    session_two = _token(APIClient(), user.email).json()["refresh"]
    rotated = APIClient().post("/api/v1/auth/token/refresh", {"refresh": session_one},
                               format="json").json()["refresh"]

    reuse = APIClient().post("/api/v1/auth/token/refresh", {"refresh": session_one}, format="json")
    assert reuse.status_code == 401

    for token in (rotated, session_two):
        response = APIClient().post("/api/v1/auth/token/refresh", {"refresh": token},
                                    format="json")
        assert response.status_code == 401, "all sessions must be revoked after reuse"


def test_logout_blacklists_refresh_token():
    user = make_user()
    pair = _token(APIClient(), user.email).json()
    client = client_for(user)
    assert client.post("/api/v1/auth/logout", {"refresh": pair["refresh"]},
                       format="json").status_code == 204
    after = APIClient().post("/api/v1/auth/token/refresh", {"refresh": pair["refresh"]},
                             format="json")
    assert after.status_code == 401


def test_me_get_and_patch():
    user = make_user("Before")
    client = client_for(user)
    assert client.get("/api/v1/me").json()["display_name"] == "Before"
    response = client.patch("/api/v1/me", {"display_name": "After"}, format="json")
    assert response.status_code == 200
    assert User.objects.get(pk=user.pk).display_name == "After"


def test_missing_token_uses_error_envelope():
    response = APIClient().get("/api/v1/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_login_brute_force_is_throttled(monkeypatch):
    user = make_user()
    monkeypatch.setattr(LoginThrottle, "rate", "10/minute", raising=False)
    client = APIClient()
    codes = [_token(client, user.email, "wrong-password").status_code for _ in range(20)]
    assert codes[:10] == [401] * 10
    assert set(codes[10:]) == {429}
    blocked = _token(client, user.email)  # correct password, still inside the block
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
