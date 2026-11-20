from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.app_versions.models import AppVersion
from apps.app_versions.api.v1.serializers.app_version_serializer import (
    AppVersionSerializer,
)


class LatestAppVersionView(APIView):
    """
    GET /api/v1/app/version/latest/
    آخرین نسخه فعال برنامه را برمی‌گرداند.
    دسترس‌پذیر برای همه کلاینت‌ها (عمومی).
    """

    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        version = AppVersion.objects.filter(is_active=True).first()

        if not version:
            # اگر هیچ نسخه‌ای ثبت نشده، اطلاعات پیش‌فرض
            return Response(
                {
                    "version_name": "1.0.0",
                    "version_code": 1,
                    "apk_download_url": None,
                    "release_notes": "",
                    "is_force_update": False,
                },
                status=status.HTTP_200_OK,
            )

        serializer = AppVersionSerializer(version, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)
