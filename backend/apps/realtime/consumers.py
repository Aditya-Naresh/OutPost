"""WebSocket consumer at /ws/.

Protocol (JSON messages):
  client -> {"type": "auth", "ticket": "..."}           must be the first message
  server -> {"type": "auth.ok", "user_id": "..."}
  client -> {"type": "subscribe", "team_id": "..."}     membership checked on every call
  server -> {"type": "subscribed", "team_id": "..."}
  client -> {"type": "unsubscribe", "team_id": "..."}
  server -> {"type": "event", "event": {type, team_id, payload, outbox_id}}

Close codes: 4001 authentication failed or timed out, 4008 message rate exceeded.
The consumer holds no business rules: it authenticates, checks membership, and relays
events that the outbox dispatcher has already published after commit.
"""

import asyncio
import time
from uuid import UUID

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings

from apps.accounts.models import User
from apps.teams.selectors import is_member
from infrastructure.events.groups import team_group
from infrastructure.events.outbox import EventType

from .tickets import consume_ticket

CLOSE_AUTH_FAILED = 4001
CLOSE_RATE_LIMITED = 4008


@database_sync_to_async
def _active_user_id(user_id: str) -> str | None:
    user = User.objects.filter(id=user_id, is_active=True).only("id").first()
    return str(user.id) if user else None


@database_sync_to_async
def _is_member(user_id: str, team_id: str) -> bool:
    return is_member(user_id, team_id)


@database_sync_to_async
def _consume(ticket: str | None) -> str | None:
    return consume_ticket(ticket)


class TeamEventsConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self) -> None:
        self.user_id: str | None = None
        self.teams: set[str] = set()
        self.window_start = time.monotonic()
        self.window_count = 0
        await self.accept()
        self.auth_timeout = asyncio.create_task(self._close_if_unauthenticated())

    async def _close_if_unauthenticated(self) -> None:
        await asyncio.sleep(settings.WS_AUTH_TIMEOUT_SECONDS)
        if self.user_id is None:
            await self.close(code=CLOSE_AUTH_FAILED)

    async def disconnect(self, code: int) -> None:
        task = getattr(self, "auth_timeout", None)
        if task and not task.done():
            task.cancel()
        for team_id in list(getattr(self, "teams", ())):
            await self.channel_layer.group_discard(team_group(team_id), self.channel_name)
        self.teams = set()

    def _over_rate_limit(self) -> bool:
        now = time.monotonic()
        if now - self.window_start > settings.WS_MESSAGE_WINDOW_SECONDS:
            self.window_start, self.window_count = now, 0
        self.window_count += 1
        return self.window_count > settings.WS_MAX_MESSAGES_PER_WINDOW

    async def receive_json(self, content, **kwargs) -> None:
        if self._over_rate_limit():
            await self.close(code=CLOSE_RATE_LIMITED)
            return
        if not isinstance(content, dict):
            await self._error("VALIDATION_ERROR", "Messages must be JSON objects.")
            return
        kind = content.get("type")

        if self.user_id is None:
            if kind != "auth":
                await self.close(code=CLOSE_AUTH_FAILED)
                return
            user_id = await _consume(content.get("ticket"))
            user_id = await _active_user_id(user_id) if user_id else None
            if user_id is None:
                await self.close(code=CLOSE_AUTH_FAILED)
                return
            self.user_id = user_id
            await self.send_json({"type": "auth.ok", "user_id": user_id})
            return

        if kind == "subscribe":
            team_id = self._team_id(content)
            if team_id is None or not await _is_member(self.user_id, team_id):
                await self._error("NOT_FOUND", "Team not found.", team_id=content.get("team_id"))
                return
            await self.channel_layer.group_add(team_group(team_id), self.channel_name)
            self.teams.add(team_id)
            await self.send_json({"type": "subscribed", "team_id": team_id})
        elif kind == "unsubscribe":
            team_id = self._team_id(content)
            if team_id in self.teams:
                await self.channel_layer.group_discard(team_group(team_id), self.channel_name)
                self.teams.discard(team_id)
            await self.send_json({"type": "unsubscribed", "team_id": team_id})
        elif kind == "ping":
            await self.send_json({"type": "pong"})
        else:
            await self._error("VALIDATION_ERROR", "Unknown message type.")

    @staticmethod
    def _team_id(content: dict) -> str | None:
        try:
            return str(UUID(str(content.get("team_id"))))
        except (ValueError, TypeError):
            return None

    async def _error(self, code: str, message: str, **extra) -> None:
        await self.send_json({"type": "error", "code": code, "message": message, **extra})

    async def outbox_event(self, message: dict) -> None:
        """Handler for channel-layer messages of type outbox.event."""
        event = message["event"]
        team_id = event["team_id"]
        if team_id not in self.teams:
            return
        if (event["type"] == EventType.MEMBER_REMOVED
                and event["payload"].get("user_id") == self.user_id):
            # The removed member stops receiving this team's events immediately.
            await self.channel_layer.group_discard(team_group(team_id), self.channel_name)
            self.teams.discard(team_id)
            await self.send_json({"type": "unsubscribed", "team_id": team_id,
                                  "reason": "removed"})
            return
        await self.send_json({"type": "event", "event": event})
