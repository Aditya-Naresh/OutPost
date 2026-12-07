import os

os.environ.setdefault(
    "DJANGO_SECRET_KEY", "test-only-insecure-key-not-for-any-deployed-environment"
)

from .base import *  # noqa: E402,F403

DEBUG = False
ALLOWED_HOSTS = ["*"]

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
FCM_ENABLED = False

# High limits so ordinary tests never trip throttles; throttle tests override these.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {
        "register": "1000/minute",
        "login": "1000/minute",
        "token_refresh": "1000/minute",
        "sync": "1000/minute",
        "ws_ticket": "1000/minute",
        "invitations": "1000/minute",
    },
}

LOGGING = {"version": 1, "disable_existing_loggers": False, "root": {"level": "WARNING"}}
