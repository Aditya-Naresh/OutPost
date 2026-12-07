"""Single-use WebSocket tickets.

The client exchanges its access token for a ticket over HTTPS, then sends the ticket as
the first WebSocket message. Tokens never appear in URLs. Tickets live in the cache
(Redis in production) under their SHA-256, expire after 30 seconds, and are consumed
with an atomic add so only one connection can ever use a ticket.
"""

import hashlib
import secrets

from django.conf import settings
from django.core.cache import cache

_TICKET_PREFIX = "ws_ticket:"
_USED_PREFIX = "ws_ticket_used:"


def _key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def issue_ticket(user_id) -> tuple[str, int]:
    raw = secrets.token_urlsafe(32)
    lifetime = settings.WS_TICKET_LIFETIME_SECONDS
    cache.set(_TICKET_PREFIX + _key(raw), str(user_id), timeout=lifetime)
    return raw, lifetime


def consume_ticket(raw: str | None) -> str | None:
    """Return the user id for a valid, unused, unexpired ticket, else None."""
    if not raw or not isinstance(raw, str) or len(raw) > 256:
        return None
    key = _key(raw)
    user_id = cache.get(_TICKET_PREFIX + key)
    if user_id is None:
        return None
    # cache.add is SET NX on Redis: exactly one caller wins.
    if not cache.add(_USED_PREFIX + key, 1, timeout=settings.WS_TICKET_LIFETIME_SECONDS):
        return None
    cache.delete(_TICKET_PREFIX + key)
    return user_id
