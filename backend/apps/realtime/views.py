from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from infrastructure.api.throttles import WsTicketThrottle

from .tickets import issue_ticket


class WsTicketView(APIView):
    throttle_classes = [WsTicketThrottle]

    @extend_schema(request=None, responses={200: inline_serializer("WsTicket", {
        "ticket": serializers.CharField(), "expires_in": serializers.IntegerField()})})
    def post(self, request: Request) -> Response:
        ticket, lifetime = issue_ticket(request.user.id)
        return Response({"ticket": ticket, "expires_in": lifetime})
