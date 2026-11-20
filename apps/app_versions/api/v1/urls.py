from django.urls import path
from apps.app_versions.api.v1.views.app_version_views import LatestAppVersionView

urlpatterns = [
    path("version/latest/", LatestAppVersionView.as_view(), name="latest-app-version"),
]
