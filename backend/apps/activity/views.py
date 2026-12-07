from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from infrastructure.api.pagination import decode_cursor, encode_cursor, page, parse_limit
from infrastructure.errors import ValidationFailed

from . import selectors


class TeamActivityView(APIView):
    @extend_schema(
        parameters=[OpenApiParameter("limit", OpenApiTypes.INT),
                    OpenApiParameter("cursor", OpenApiTypes.STR)],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request, team_id) -> Response:
        limit = parse_limit(request.query_params.get("limit"))
        cursor = decode_cursor(request.query_params.get("cursor"))
        before = cursor.get("s") if cursor else None
        if before is not None and not isinstance(before, int):
            raise ValidationFailed(details={"cursor": ["Invalid cursor."]})
        rows = selectors.activity_page(request.user, team_id, before_seq=before, limit=limit)
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = encode_cursor({"s": rows[-1].team_seq})
        return Response(page([selectors.activity_item(c) for c in rows], next_cursor))
