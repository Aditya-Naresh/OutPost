from uuid import UUID

from apps.accounts.models import User
from apps.teams.selectors import require_membership
from infrastructure.api.serialization import iso

from .models import UserLocation


def location_row(location: UserLocation) -> dict:
    return {
        "user_id": str(location.user_id),
        "display_name": location.user.display_name,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "accuracy_m": float(location.accuracy_m) if location.accuracy_m is not None else None,
        "device_recorded_at": iso(location.device_recorded_at),
        "last_seen_at": iso(location.received_at),
    }


def team_locations(user: User, team_id: UUID | str) -> list[dict]:
    """Latest position of each member with sharing on. Bounded by team size."""
    require_membership(user, team_id)
    rows = (
        UserLocation.objects.select_related("user")
        .filter(team_id=team_id, membership__location_sharing=True)
        .order_by("user__display_name")
    )
    return [location_row(row) for row in rows]
