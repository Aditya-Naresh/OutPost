from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from infrastructure.api.serialization import iso

from . import services
from .models import Platform


class DeviceSerializer(serializers.Serializer):
    fcm_token = serializers.CharField(max_length=512)
    platform = serializers.ChoiceField(choices=Platform.choices)


class DeviceListView(APIView):
    @extend_schema(request=DeviceSerializer, responses={200: OpenApiTypes.OBJECT,
                                                        201: OpenApiTypes.OBJECT})
    def post(self, request: Request) -> Response:
        data = DeviceSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        device, created = services.register_device(request.user, **data.validated_data)
        body = {"id": str(device.id), "platform": device.platform,
                "last_seen_at": iso(device.last_seen_at)}
        return Response(body, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class DeviceDetailView(APIView):
    @extend_schema(responses={204: None})
    def delete(self, request: Request, device_id) -> Response:
        services.remove_device(request.user, device_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
