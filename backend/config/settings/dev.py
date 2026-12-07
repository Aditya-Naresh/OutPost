import os

os.environ.setdefault("DJANGO_SECRET_KEY", "dev-only-insecure-key-not-for-any-deployed-environment")

from .base import *  # noqa: E402,F403

DEBUG = True
ALLOWED_HOSTS = ["*"]
