import asyncio
import uuid

import pytest
from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.db import connections

from apps.realtime.consumers import CLOSE_AUTH_FAILED
from apps.realtime.tickets import issue_ticket
from config.routing import websocket_urlpatterns

from .conftest import client_for, op, push

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.asyncio]

application = URLRouter(websocket_urlpatterns)


@pytest.fixture(autouse=True)
async def _close_worker_connections():
    """database_sync_to_async runs ORM calls on a worker thread whose connection would
    otherwise outlive the test and block dropping the test database."""
    yield
    await sync_to_async(connections.close_all)()


async def connect(user=None, ticket=None) -> WebsocketCommunicator:
    communicator = WebsocketCommunicator(application, "/ws/")
    connected, _ = await communicator.connect()
    assert connected
    if user is not None or ticket is not None:
        ticket = ticket or (await sync_to_async(issue_ticket)(user.id))[0]
        await communicator.send_json_to({"type": "auth", "ticket": ticket})
    return communicator


async def expect_closed(communicator, code):
    message = await communicator.receive_output(timeout=1)
    assert message["type"] == "websocket.close"
    assert message.get("code") == code


async def subscribe(communicator, team_id):
    await communicator.send_json_to({"type": "subscribe", "team_id": str(team_id)})
    return await communicator.receive_json_from(timeout=1)


def http_push(user, *operations):
    return push(client_for(user), *operations)


async def test_ticket_authenticates_and_subscription_receives_events(team, owner, member):
    ws = await connect(member)
    assert (await ws.receive_json_from(timeout=1))["type"] == "auth.ok"
    assert await subscribe(ws, team.id) == {"type": "subscribed", "team_id": str(team.id)}

    await sync_to_async(http_push)(owner, op(team.id, uuid.uuid4(), "create", base_version=0,
                                             patch={"title": "Live"}))
    message = await ws.receive_json_from(timeout=2)
    assert message["type"] == "event"
    assert message["event"]["type"] == "task.created"
    assert message["event"]["payload"]["task"]["title"] == "Live"
    assert isinstance(message["event"]["outbox_id"], int)
    await ws.disconnect()


async def test_ticket_is_single_use(member):
    ticket, _ = await sync_to_async(issue_ticket)(member.id)
    first = await connect(ticket=ticket)
    assert (await first.receive_json_from(timeout=1))["type"] == "auth.ok"
    second = await connect(ticket=ticket)
    await expect_closed(second, CLOSE_AUTH_FAILED)
    await first.disconnect()


async def test_ticket_expires(member, settings):
    settings.WS_TICKET_LIFETIME_SECONDS = 1
    ticket, _ = await sync_to_async(issue_ticket)(member.id)
    await asyncio.sleep(1.2)
    ws = await connect(ticket=ticket)
    await expect_closed(ws, CLOSE_AUTH_FAILED)


async def test_first_message_must_be_auth(member):
    ws = await connect()
    await ws.send_json_to({"type": "subscribe", "team_id": str(uuid.uuid4())})
    await expect_closed(ws, CLOSE_AUTH_FAILED)


async def test_garbage_ticket_rejected():
    ws = await connect(ticket="not-a-real-ticket")
    await expect_closed(ws, CLOSE_AUTH_FAILED)


async def test_subscribe_requires_membership(team, outsider, owner):
    ws = await connect(outsider)
    await ws.receive_json_from(timeout=1)
    reply = await subscribe(ws, team.id)
    assert reply["type"] == "error" and reply["code"] == "NOT_FOUND"

    await sync_to_async(http_push)(owner, op(team.id, uuid.uuid4(), "create", base_version=0,
                                             patch={"title": "secret"}))
    assert await ws.receive_nothing(timeout=0.3)
    await ws.disconnect()


async def test_removed_member_stops_receiving_events(team, owner, member):
    ws = await connect(member)
    await ws.receive_json_from(timeout=1)
    await subscribe(ws, team.id)

    response = await sync_to_async(
        lambda: client_for(owner).delete(f"/api/v1/teams/{team.id}/members/{member.id}"))()
    assert response.status_code == 204
    notice = await ws.receive_json_from(timeout=2)
    assert notice == {"type": "unsubscribed", "team_id": str(team.id), "reason": "removed"}

    await sync_to_async(http_push)(owner, op(team.id, uuid.uuid4(), "create", base_version=0,
                                             patch={"title": "after removal"}))
    assert await ws.receive_nothing(timeout=0.3)

    # Re-subscribing is refused because membership is checked again.
    reply = await subscribe(ws, team.id)
    assert reply["code"] == "NOT_FOUND"
    await ws.disconnect()


async def test_message_flood_closes_connection(member, settings):
    settings.WS_MAX_MESSAGES_PER_WINDOW = 5
    ws = await connect(member)
    await ws.receive_json_from(timeout=1)
    for _ in range(5):
        await ws.send_json_to({"type": "ping"})
    for _ in range(4):
        assert (await ws.receive_json_from(timeout=1))["type"] == "pong"
    await ws.send_json_to({"type": "ping"})
    await expect_closed(ws, 4008)
