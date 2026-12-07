from uuid import UUID

from django.db.models import Q

from apps.accounts.models import User
from infrastructure.errors import Forbidden, NotFound

from .models import Team, TeamMembership, TeamRole


def get_membership(user: User, team_id: UUID | str) -> TeamMembership | None:
    return (
        TeamMembership.objects.select_related("team")
        .filter(user=user, team_id=team_id)
        .first()
    )


def require_membership(user: User, team_id: UUID | str) -> TeamMembership:
    """Every service calls this before reading or writing team data.

    Non-members get NOT_FOUND, not FORBIDDEN, so a 403 never confirms that a team exists.
    """
    membership = get_membership(user, team_id)
    if membership is None:
        raise NotFound("Team not found.")
    return membership


def require_owner(user: User, team_id: UUID | str) -> TeamMembership:
    membership = require_membership(user, team_id)
    if membership.role != TeamRole.OWNER:
        raise Forbidden("Only team owners can do this.")
    return membership


def is_member(user_id: UUID | str, team_id: UUID | str) -> bool:
    return TeamMembership.objects.filter(user_id=user_id, team_id=team_id).exists()


def teams_page(user: User, *, after: tuple[str, str] | None, limit: int) -> list[TeamMembership]:
    qs = (
        TeamMembership.objects.select_related("team")
        .filter(user=user)
        .order_by("joined_at", "id")
    )
    if after:
        joined_at, membership_id = after
        qs = qs.filter(Q(joined_at__gt=joined_at) | Q(joined_at=joined_at, id__gt=membership_id))
    return list(qs[: limit + 1])


def team_members(team: Team) -> list[TeamMembership]:
    return list(
        TeamMembership.objects.select_related("user").filter(team=team).order_by("joined_at", "id")
    )
