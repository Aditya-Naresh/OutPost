"""Each pushed operation is parsed into a validated command before any database work."""

from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from rest_framework import serializers

OpType = Literal["create", "update", "delete"]


class OperationSerializer(serializers.Serializer):
    op_id = serializers.UUIDField()
    team_id = serializers.UUIDField()
    entity_type = serializers.ChoiceField(choices=["task"])
    entity_id = serializers.UUIDField()
    op_type = serializers.ChoiceField(choices=["create", "update", "delete"])
    base_version = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    patch = serializers.DictField(required=False, default=dict)


class PushSerializer(serializers.Serializer):
    device_id = serializers.UUIDField(required=False, allow_null=True)
    operations = OperationSerializer(many=True, allow_empty=False)

    def __init__(self, *args, max_operations: int = 50, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_operations = max_operations

    def validate_operations(self, value):
        if len(value) > self.max_operations:
            raise serializers.ValidationError(
                f"A batch can contain at most {self.max_operations} operations."
            )
        return value


@dataclass(frozen=True)
class SyncCommand:
    op_id: UUID
    team_id: UUID
    entity_type: str
    entity_id: UUID
    op_type: OpType
    base_version: int | None
    patch: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_validated(cls, data: dict[str, Any]) -> "SyncCommand":
        return cls(
            op_id=data["op_id"],
            team_id=data["team_id"],
            entity_type=data["entity_type"],
            entity_id=data["entity_id"],
            op_type=data["op_type"],
            base_version=data.get("base_version"),
            patch=dict(data.get("patch") or {}),
        )
