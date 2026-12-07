from django.urls import path

from . import views

urlpatterns = [
    path("devices", views.DeviceListView.as_view(), name="devices"),
    path("devices/<uuid:device_id>", views.DeviceDetailView.as_view(), name="device-detail"),
]
