from django.urls import path

from . import views

urlpatterns = [
    path("teams", views.TeamListCreateView.as_view(), name="teams"),
    path("teams/<uuid:team_id>", views.TeamDetailView.as_view(), name="team-detail"),
    path("teams/<uuid:team_id>/invitations", views.InvitationCreateView.as_view(),
         name="team-invitations"),
    path("invitations/accept", views.InvitationAcceptView.as_view(), name="invitation-accept"),
    path("teams/<uuid:team_id>/members/<uuid:user_id>", views.MemberDeleteView.as_view(),
         name="team-member"),
]
