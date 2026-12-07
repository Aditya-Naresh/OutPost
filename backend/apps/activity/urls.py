from django.urls import path

from . import views

urlpatterns = [
    path("teams/<uuid:team_id>/activity", views.TeamActivityView.as_view(), name="team-activity"),
]
