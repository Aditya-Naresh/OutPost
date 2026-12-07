"""Read-only task endpoints. All task writes go through POST /sync/push."""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from infrastructure.api.pagination import decode_cursor, encode_cursor, page, parse_limit

from . import selectors
from .models import TaskStatus


class TaskListQuery(serializers.Serializer):
    status = serializers.ChoiceField(choices=TaskStatus.choices, required=False)
    assignee_id = serializers.UUIDField(required=False)
    include_deleted = serializers.BooleanField(required=False, default=False)


class TeamTaskListView(APIView):
    @extend_schema(
        parameters=[
            OpenApiParameter("status", OpenApiTypes.STR),
            OpenApiParameter("assignee_id", OpenApiTypes.UUID),
            OpenApiParameter("include_deleted", OpenApiTypes.BOOL),
            OpenApiParameter("limit", OpenApiTypes.INT),
            OpenApiParameter("cursor", OpenApiTypes.STR),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request, team_id) -> Response:
        query = TaskListQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        limit = parse_limit(request.query_params.get("limit"))
        cursor = decode_cursor(request.query_params.get("cursor"))
        assignee = query.validated_data.get("assignee_id")
        rows = selectors.list_team_tasks(
            request.user,
            team_id,
            status=query.validated_data.get("status"),
            assignee_id=str(assignee) if assignee else None,
            include_deleted=query.validated_data["include_deleted"],
            after=(cursor["c"], cursor["i"]) if cursor else None,
            limit=limit,
        )
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            last = rows[-1]
            next_cursor = encode_cursor({"c": last.created_at.isoformat(), "i": str(last.id)})
        return Response(page([selectors.task_detail(t) for t in rows], next_cursor))


class TaskDetailView(APIView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request, task_id) -> Response:
        return Response(selectors.task_detail(selectors.get_task_for_user(request.user, task_id)))
