from django.urls import path

from apps.realtime.consumers import TeamEventsConsumer

websocket_urlpatterns = [
    path("ws/", TeamEventsConsumer.as_asgi()),
]
