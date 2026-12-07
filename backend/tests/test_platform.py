"""Version gates and platform checks from the Verification Standards."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.sync.models import SyncOperation
from apps.tasks.models import Task, TaskChange
from apps.teams.models import Team, TeamMembership

BACKEND = Path(__file__).resolve().parent.parent


@pytest.mark.django_db
def test_health_endpoint():
    response = APIClient().get("/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_unknown_route_uses_error_envelope():
    response = APIClient().get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.django_db
def test_seed_demo_is_idempotent(settings):
    settings.DEBUG = True
    call_command("seed_demo")
    counts = (User.objects.count(), Team.objects.count(), TeamMembership.objects.count(),
              Task.objects.count(), TaskChange.objects.count(), SyncOperation.objects.count())
    call_command("seed_demo")
    assert counts == (User.objects.count(), Team.objects.count(),
                      TeamMembership.objects.count(), Task.objects.count(),
                      TaskChange.objects.count(), SyncOperation.objects.count())
    assert counts[:4] == (3, 1, 3, 5)


def test_openapi_schema_generates_without_warnings():
    """Gate: drf-spectacular 0.30.0 must generate the schema under DRF 3.18.3."""
    result = subprocess.run(
        [sys.executable, "manage.py", "spectacular", "--validate", "--fail-on-warn",
         "--file", os.devnull],
        cwd=BACKEND, capture_output=True, text=True, check=False,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings.test"},
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_deploy_check_passes_with_production_settings():
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "DJANGO_SECRET_KEY": "x" * 20 + "-deploy-check-only-" + "y" * 30,
        "ALLOWED_HOSTS": "outpost.example.test",
        "CSRF_TRUSTED_ORIGINS": "https://outpost.example.test",
    }
    result = subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
        cwd=BACKEND, capture_output=True, text=True, check=False, env=env,
    )
    assert result.returncode == 0, result.stdout + result.stderr


PROJECT_APPS = ["accounts", "teams", "tasks", "locations", "notifications", "sync", "events"]


def test_no_missing_migrations():
    # App labels must be explicit: without them Django skips apps that have no
    # migrations package at all, so a missing initial migration would pass silently.
    result = subprocess.run(
        [sys.executable, "manage.py", "makemigrations", "--check", "--dry-run", *PROJECT_APPS],
        cwd=BACKEND, capture_output=True, text=True, check=False,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings.test"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
