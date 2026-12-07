from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from infrastructure.api.pagination import decode_cursor, encode_cursor, page, parse_limit
from infrastructure.api.serialization import iso
from infrastructure.api.throttles import InvitationThrottle

from . import selectors, services
from .models import Team, TeamMembership


class TeamCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)


class AcceptInvitationSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=256)


def team_summary(team: Team, role: str) -> dict:
    return {
        "id": str(team.id),
        "name": team.name,
        "created_at": iso(team.created_at),
        "my_role": role,
    }


def member_row(m: TeamMembership) -> dict:
    return {
        "user_id": str(m.user_id),
        "display_name": m.user.display_name,
        "role": m.role,
        "location_sharing": m.location_sharing,
        "joined_at": iso(m.joined_at),
    }


CURSOR_PARAMS = [
    OpenApiParameter("limit", OpenApiTypes.INT, description="Default 50, maximum 100"),
    OpenApiParameter("cursor", OpenApiTypes.STR, description="Cursor from the previous page"),
]


class TeamListCreateView(APIView):
    @extend_schema(operation_id="teams_list", parameters=CURSOR_PARAMS,
                   responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        limit = parse_limit(request.query_params.get("limit"))
        cursor = decode_cursor(request.query_params.get("cursor"))
        after = (cursor["j"], cursor["i"]) if cursor else None
        rows = selectors.teams_page(request.user, after=after, limit=limit)
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            last = rows[-1]
            next_cursor = encode_cursor({"j": last.joined_at.isoformat(), "i": str(last.id)})
        return Response(page([team_summary(m.team, m.role) for m in rows], next_cursor))

    @extend_schema(request=TeamCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request: Request) -> Response:
        data = TeamCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        team = services.create_team(request.user, name=data.validated_data["name"])
        return Response(team_summary(team, "owner"), status=status.HTTP_201_CREATED)


class TeamDetailView(APIView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request, team_id) -> Response:
        membership = selectors.require_membership(request.user, team_id)
        body = team_summary(membership.team, membership.role)
        body["members"] = [member_row(m) for m in selectors.team_members(membership.team)]
        return Response(body)


class InvitationCreateView(APIView):
    throttle_classes = [InvitationThrottle]

    @extend_schema(
        request=None,
        responses={201: inline_serializer("InvitationCreated", {
            "id": serializers.UUIDField(), "token": serializers.CharField(),
            "expires_at": serializers.CharField()})},
    )
    def post(self, request: Request, team_id) -> Response:
        invitation, raw = services.create_invitation(request.user, team_id)
        return Response(
            {"id": str(invitation.id), "token": raw, "expires_at": iso(invitation.expires_at)},
            status=status.HTTP_201_CREATED,
        )


class InvitationAcceptView(APIView):
    throttle_classes = [InvitationThrottle]

    @extend_schema(request=AcceptInvitationSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request: Request) -> Response:
        data = AcceptInvitationSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        team = services.accept_invitation(request.user, data.validated_data["token"])
        return Response(team_summary(team, "member"))


class MemberDeleteView(APIView):
    @extend_schema(responses={204: None})
    def delete(self, request: Request, team_id, user_id) -> Response:
        services.remove_member(request.user, team_id, user_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
