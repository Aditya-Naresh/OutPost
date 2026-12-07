from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from django.conf import settings
from django.contrib.gis.geos import Point
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.teams.models import TeamMembership
from apps.teams.selectors import require_membership
from infrastructure.errors import DomainError, RateLimited, ValidationFailed
from infrastructure.events.outbox import EventType, write_event

from .models import UserLocation
from .selectors import location_row


class LocationSharingOff(DomainError):
    status_code = 403
    code = "LOCATION_SHARING_OFF"
    default_message = "Location sharing is off for this team."


def set_sharing(user: User, team_id: UUID | str, *, enabled: bool) -> TeamMembership:
    """Per-team opt-in. Turning it off deletes the stored position for this team only."""
    membership = require_membership(user, team_id)
    with transaction.atomic():
        membership = TeamMembership.objects.select_for_update().get(pk=membership.pk)
        membership.location_sharing = enabled
        membership.save(update_fields=["location_sharing"])
        if not enabled:
            deleted, _ = UserLocation.objects.filter(membership=membership).delete()
            if deleted:
                write_event(membership.team_id, EventType.LOCATION_REMOVED,
                            {"user_id": str(user.id)})
    return membership


def record_location(
    user: User,
    team_id: UUID | str,
    *,
    latitude: float,
    longitude: float,
    device_recorded_at: datetime,
    accuracy_m: Decimal | None = None,
) -> UserLocation:
    """Store the latest position. At most one accepted update per interval per user per team.

    The interval is checked against the server receive time under a row lock, so two
    concurrent requests cannot both be accepted.
    """
    if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
        raise ValidationFailed(details={"coordinates": ["Latitude or longitude out of range."]})
    if accuracy_m is not None and accuracy_m < 0:
        raise ValidationFailed(details={"accuracy_m": ["Must not be negative."]})

    membership = require_membership(user, team_id)
    if not membership.location_sharing:
        raise LocationSharingOff()

    now = timezone.now()
    min_interval = timedelta(seconds=settings.LOCATION_MIN_INTERVAL_SECONDS)
    point = Point(longitude, latitude, srid=4326)

    with transaction.atomic():
        # Lock the membership row: serializes this user's submissions for this team and
        # also blocks a concurrent sharing toggle until we commit.
        membership = TeamMembership.objects.select_for_update().get(pk=membership.pk)
        if not membership.location_sharing:
            raise LocationSharingOff()
        location = UserLocation.objects.filter(team_id=team_id, user=user).first()
        if location is not None and now - location.received_at < min_interval:
            raise RateLimited("Location updates are limited to one every "
                              f"{settings.LOCATION_MIN_INTERVAL_SECONDS} seconds.")
        if location is None:
            try:
                with transaction.atomic():
                    location = UserLocation.objects.create(
                        team_id=team_id, user=user, membership=membership, point=point,
                        accuracy_m=accuracy_m, device_recorded_at=device_recorded_at,
                        received_at=now,
                    )
            except IntegrityError:
                raise RateLimited() from None
        else:
            location.point = point
            location.accuracy_m = accuracy_m
            location.device_recorded_at = device_recorded_at
            location.received_at = now
            location.save(update_fields=["point", "accuracy_m", "device_recorded_at",
                                         "received_at"])
        location.user = user
        write_event(team_id, EventType.LOCATION_UPDATED, location_row(location))
    return location
