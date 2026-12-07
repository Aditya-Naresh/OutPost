from django.conf import settings
from django.contrib import admin
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def health(request):
    """Liveness plus a database round trip. Used by Render and the readiness checklist."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse({"status": "ok"})
    except Exception:
        return JsonResponse({"status": "error", "database": "unreachable"}, status=503)


api_v1 = [
    path("", include("apps.accounts.urls")),
    path("", include("apps.teams.urls")),
    path("", include("apps.locations.urls")),
    path("", include("apps.tasks.urls")),
    path("", include("apps.activity.urls")),
    path("", include("apps.notifications.urls")),
    path("", include("apps.sync.urls")),
    path("", include("apps.realtime.urls")),
    path("schema", SpectacularAPIView.as_view(), name="schema"),
]

urlpatterns = [
    path("health/", health, name="health"),
    path("api/v1/", include(api_v1)),
]

if settings.DEBUG:
    urlpatterns += [
        path("api/v1/docs", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
        path("admin/", admin.site.urls),
    ]

handler404 = "infrastructure.api.errors.json_404"
handler500 = "infrastructure.api.errors.json_500"
