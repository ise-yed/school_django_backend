from django.contrib import admin
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    # API v1
    path("api/v1/schools/", include("apps.schools.api.v1.urls")),
    path("api/v1/accounts/", include("apps.accounts.api.v1.urls")),
    path("api/v1/students/", include("apps.students.api.v1.urls")),
    path("api/v1/imports/", include("apps.imports.api.v1.urls")),
    path("api/v1/attendance/", include("apps.attendance.api.v1.urls")),
    path("api/v1/discipline/", include("apps.discipline.api.v1.urls")),
    path("api/v1/notifications/", include("apps.notifications.api.v1.urls")),
    path("api/v1/app/", include("apps.app_versions.api.v1.urls")),
    path("api/v1/assessments/", include("apps.assessments.api.v1.urls")),
]

# در محیط توسعه، فایل‌های media (از جمله APK) از طریق Django سرو می‌شوند
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
