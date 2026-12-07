from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors, services


class SharingSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()


class LocationSerializer(serializers.Serializer):
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    accuracy_m = serializers.DecimalField(max_digits=7, decimal_places=2, required=False,
                                          allow_null=True)
    device_recorded_at = serializers.DateTimeField()


class LocationSharingView(APIView):
    @extend_schema(request=SharingSerializer, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request: Request, team_id) -> Response:
        data = SharingSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        membership = services.set_sharing(request.user, team_id, **data.validated_data)
        return Response({"team_id": str(team_id), "enabled": membership.location_sharing})


class TeamLocationsView(APIView):
    @extend_schema(request=LocationSerializer, responses={202: OpenApiTypes.OBJECT})
    def post(self, request: Request, team_id) -> Response:
        data = LocationSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        location = services.record_location(request.user, team_id, **data.validated_data)
        return Response(selectors.location_row(location), status=status.HTTP_202_ACCEPTED)

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request, team_id) -> Response:
        return Response({"results": selectors.team_locations(request.user, team_id)})
