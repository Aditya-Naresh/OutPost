from django.conf import settings
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from infrastructure.api.throttles import SyncThrottle

from . import services
from .commands import PushSerializer, SyncCommand


class PullQuery(serializers.Serializer):
    team_id = serializers.UUIDField()
    since = serializers.IntegerField(min_value=0)
    limit = serializers.IntegerField(min_value=1, required=False)

    def validate_limit(self, value: int) -> int:
        if value > settings.SYNC_PULL_MAX_LIMIT:
            raise serializers.ValidationError(f"Maximum is {settings.SYNC_PULL_MAX_LIMIT}.")
        return value


class SyncPushView(APIView):
    throttle_classes = [SyncThrottle]

    @extend_schema(request=PushSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request: Request) -> Response:
        data = PushSerializer(data=request.data,
                              max_operations=settings.SYNC_PUSH_MAX_OPERATIONS)
        data.is_valid(raise_exception=True)
        commands = [SyncCommand.from_validated(op) for op in data.validated_data["operations"]]
        results = services.push(request.user, commands, data.validated_data.get("device_id"))
        return Response({"results": results})


class SyncPullView(APIView):
    throttle_classes = [SyncThrottle]

    @extend_schema(
        parameters=[OpenApiParameter("team_id", OpenApiTypes.UUID, required=True),
                    OpenApiParameter("since", OpenApiTypes.INT, required=True),
                    OpenApiParameter("limit", OpenApiTypes.INT)],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request) -> Response:
        query = PullQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        return Response(services.pull(request.user, query.validated_data["team_id"],
                                      since=query.validated_data["since"],
                                      limit=query.validated_data.get("limit")))
