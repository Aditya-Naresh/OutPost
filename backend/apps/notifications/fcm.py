"""Thin gateway over firebase-admin so the push task can be tested without Firebase."""

import enum
import logging
from functools import lru_cache
from typing import Protocol

from django.conf import settings

logger = logging.getLogger(__name__)


class SendResult(enum.Enum):
    SENT = "sent"
    INVALID_TOKEN = "invalid_token"  # unregistered or invalid argument: delete the device
    RETRY = "retry"  # transient: quota, unavailable, internal


class PushGateway(Protocol):
    def send(self, token: str, *, title: str, body: str, data: dict[str, str]) -> SendResult: ...


class FirebaseGateway:
    def __init__(self, credentials_path: str) -> None:
        import firebase_admin
        from firebase_admin import credentials

        if not firebase_admin._apps:
            firebase_admin.initialize_app(credentials.Certificate(credentials_path))

    def send(self, token: str, *, title: str, body: str, data: dict[str, str]) -> SendResult:
        from firebase_admin import exceptions, messaging

        message = messaging.Message(
            token=token,
            notification=messaging.Notification(title=title, body=body),
            data=data,
        )
        try:
            messaging.send(message)
        except (messaging.UnregisteredError, messaging.SenderIdMismatchError,
                exceptions.InvalidArgumentError):
            return SendResult.INVALID_TOKEN
        except (messaging.QuotaExceededError, exceptions.UnavailableError,
                exceptions.InternalError, exceptions.DeadlineExceededError):
            return SendResult.RETRY
        return SendResult.SENT


@lru_cache(maxsize=1)
def get_gateway() -> PushGateway:
    return FirebaseGateway(settings.FCM_CREDENTIALS)
