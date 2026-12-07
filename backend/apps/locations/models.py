import uuid

from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models


class UserLocation(models.Model):
    """Last-known position per user per team. History is not stored.

    point is geography(Point, 4326) with a GiST index (GeoDjango creates it because
    spatial_index defaults to True). membership cascades, so removing a member or
    deleting an account deletes the position in the same transaction.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey("teams.Team", on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    membership = models.ForeignKey("teams.TeamMembership", on_delete=models.CASCADE,
                                   related_name="+")
    point = gis_models.PointField(geography=True, srid=4326)
    accuracy_m = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    device_recorded_at = models.DateTimeField(help_text="Device clock; display only.")
    received_at = models.DateTimeField()

    class Meta:
        db_table = "user_locations"
        constraints = [
            models.UniqueConstraint(fields=["team", "user"], name="uq_user_location_team_user"),
        ]

    def __str__(self) -> str:
        return f"{self.user_id} @ {self.team_id}"

    @property
    def latitude(self) -> float:
        return self.point.y

    @property
    def longitude(self) -> float:
        return self.point.x
