from rest_framework import serializers
from apps.app_versions.models import AppVersion


class AppVersionSerializer(serializers.ModelSerializer):
    apk_download_url = serializers.SerializerMethodField()

    class Meta:
        model = AppVersion
        fields = [
            "version_name",
            "version_code",
            "apk_download_url",
            "release_notes",
            "is_force_update",
        ]

    def get_apk_download_url(self, obj) -> str | None:
        """
        اولویت: فایل آپلودشده > URL خارجی
        """
        request = self.context.get("request")
        if obj.apk_file and request:
            return request.build_absolute_uri(obj.apk_file.url)
        return obj.apk_url or None
