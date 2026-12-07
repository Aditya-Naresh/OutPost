from django.urls import path

from . import views

urlpatterns = [
    path("teams/<uuid:team_id>/tasks", views.TeamTaskListView.as_view(), name="team-tasks"),
    path("tasks/<uuid:task_id>", views.TaskDetailView.as_view(), name="task-detail"),
]
