from django.urls import path

from . import views

urlpatterns = [
    path("teams/<uuid:team_id>/location-sharing", views.LocationSharingView.as_view(),
         name="location-sharing"),
    path("teams/<uuid:team_id>/locations", views.TeamLocationsView.as_view(),
         name="team-locations"),
]
