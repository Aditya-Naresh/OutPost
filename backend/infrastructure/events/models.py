from django.db import models


class OutboxEvent(models.Model):
    """An event written in the same transaction as the change it describes.

    The dispatcher publishes rows to the team's channel group after commit, so a
    rolled-back change never produces an event and a committed change is never lost.
    """

    id = models.BigAutoField(primary_key=True)
    team = models.ForeignKey("teams.Team", on_delete=models.CASCADE, related_name="+")
    event_type = models.CharField(max_length=60)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "outbox_events"
        indexes = [models.Index(fields=["published_at"], name="idx_outbox_unpublished")]

    def __str__(self) -> str:
        return f"{self.event_type} #{self.id}"

    def as_message(self) -> dict:
        return {
            "type": self.event_type,
            "team_id": str(self.team_id),
            "payload": self.payload,
            "outbox_id": self.id,
        }
