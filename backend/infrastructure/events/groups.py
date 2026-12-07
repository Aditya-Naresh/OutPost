from uuid import UUID

# Consumers handle channel-layer messages of this type with a method named outbox_event.
OUTBOX_MESSAGE_TYPE = "outbox.event"


def team_group(team_id: UUID | str) -> str:
    """Channel group for one team. Only members are ever added to it."""
    return f"team.{team_id}"
