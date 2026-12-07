"""Opaque keyset cursors. List endpoints never return unbounded results."""

import base64
import binascii
import json
from typing import Any

from infrastructure.errors import ValidationFailed

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


def parse_limit(raw: str | None, default: int = DEFAULT_LIMIT, maximum: int = MAX_LIMIT) -> int:
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValidationFailed(details={"limit": ["Must be an integer."]}) from None
    if value < 1 or value > maximum:
        raise ValidationFailed(details={"limit": [f"Must be between 1 and {maximum}."]})
    return value


def encode_cursor(position: dict[str, Any]) -> str:
    raw = json.dumps(position, separators=(",", ":"), default=str).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> dict[str, Any] | None:
    if not cursor:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        value = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise ValidationFailed(details={"cursor": ["Invalid cursor."]}) from None
    if not isinstance(value, dict):
        raise ValidationFailed(details={"cursor": ["Invalid cursor."]})
    return value


def page(results: list[Any], next_cursor: str | None) -> dict[str, Any]:
    return {"results": results, "next_cursor": next_cursor}
