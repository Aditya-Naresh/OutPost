import hashlib
import secrets
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from infrastructure.errors import Conflict, DomainError, NotFound
from infrastructure.events.outbox import EventType, write_event

from .models import Invitation, Team, TeamMembership, TeamRole
from .selectors import require_owner


class InvitationInvalid(DomainError):
    status_code = 400
    code = "INVITATION_INVALID"
    default_message = "This invitation is invalid, expired or already used."


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# --- Sequence allocation -------------------------------------------------------------------

def lock_team(team_id: UUID | str) -> Team:
    """SELECT ... FOR UPDATE on the team row. Must run inside a transaction.

    Holding this lock until commit is what makes change_seq commit-ordered: a second
    writer waits here, so sequence N+1 can never commit before N.
    """
    return Team.objects.select_for_update().get(pk=team_id)


def allocate_seqs(team: Team, count: int) -> list[int]:
    """Reserve count consecutive sequence numbers on a team locked with lock_team."""
    if count <= 0:
        return []
    start = team.change_seq + 1
    team.change_seq += count
    Team.objects.filter(pk=team.pk).update(change_seq=team.change_seq)
    return list(range(start, start + count))


# --- Teams ---------------------------------------------------------------------------------

@transaction.atomic
def create_team(user: User, *, name: str) -> Team:
    team = Team.objects.create(name=name, created_by=user)
    TeamMembership.objects.create(team=team, user=user, role=TeamRole.OWNER)
    return team


def _member_payload(membership: TeamMembership) -> dict:
    return {
        "user_id": str(membership.user_id),
        "display_name": membership.user.display_name,
        "role": membership.role,
    }


# --- Invitations ---------------------------------------------------------------------------

def create_invitation(user: User, team_id: UUID | str) -> tuple[Invitation, str]:
    """Owner only. Returns the invitation and the raw token, which is never stored."""
    membership = require_owner(user, team_id)
    raw = secrets.token_urlsafe(32)
    invitation = Invitation.objects.create(
        team=membership.team,
        token_hash=hash_token(raw),
        expires_at=timezone.now() + settings.INVITATION_LIFETIME,
    )
    return invitation, raw


def accept_invitation(user: User, raw_token: str) -> Team:
    with transaction.atomic():
        invitation = (
            Invitation.objects.select_for_update()
            .select_related("team")
            .filter(token_hash=hash_token(raw_token))
            .first()
        )
        if invitation is None:
            raise InvitationInvalid()
        if TeamMembership.objects.filter(team_id=invitation.team_id, user=user).exists():
            raise Conflict("You are already a member of this team.", code="ALREADY_MEMBER")
        if invitation.accepted_by_id is not None or invitation.expires_at <= timezone.now():
            raise InvitationInvalid()

        lock_team(invitation.team_id)
        try:
            with transaction.atomic():
                membership = TeamMembership.objects.create(
                    team_id=invitation.team_id, user=user, role=TeamRole.MEMBER
                )
        except IntegrityError:
            raise Conflict("You are already a member of this team.",
                           code="ALREADY_MEMBER") from None
        invitation.accepted_by = user
        invitation.save(update_fields=["accepted_by"])
        membership.user = user
        write_event(invitation.team_id, EventType.MEMBER_JOINED, _member_payload(membership))
        return invitation.team


# --- Membership ----------------------------------------------------------------------------

def remove_member(actor: User, team_id: UUID | str, user_id: UUID | str) -> None:
    require_owner(actor, team_id)
    with transaction.atomic():
        # Lock the team so two owners cannot remove each other at the same time.
        lock_team(team_id)
        target = (
            TeamMembership.objects.select_for_update()
            .select_related("user")
            .filter(team_id=team_id, user_id=user_id)
            .first()
        )
        if target is None:
            raise NotFound("Member not found.")
        # Re-check the actor's ownership under the lock.
        require_owner(actor, team_id)
        if target.role == TeamRole.OWNER:
            owners = TeamMembership.objects.filter(team_id=team_id, role=TeamRole.OWNER).count()
            if owners <= 1:
                raise Conflict("A team must keep at least one owner.", code="LAST_OWNER")

        payload = _member_payload(target)
        # user_locations rows reference the membership with ON DELETE CASCADE, so the
        # removed member's position is deleted in this same transaction.
        target.delete()
        write_event(team_id, EventType.MEMBER_REMOVED, payload)
