from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.app_versions.models import AppVersion


class AppVersionAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = reverse("latest-app-version")

    def test_no_version_available_returns_default(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["version_name"], "1.0.0")
        self.assertEqual(response.data["version_code"], 1)
        self.assertIsNone(response.data["apk_download_url"])
        self.assertFalse(response.data["is_force_update"])

    def test_latest_active_version_returned(self):
        # ساخت نسخه قدیمی‌تر
        AppVersion.objects.create(
            version_name="1.0.1",
            version_code=2,
            apk_url="https://example.com/app-v1.0.1.apk",
            release_notes="Old fix",
            is_active=True,
        )
        # ساخت نسخه جدیدتر اما غیرفعال
        AppVersion.objects.create(
            version_name="2.0.0",
            version_code=10,
            apk_url="https://example.com/app-v2.0.0.apk",
            release_notes="Draft version",
            is_active=False,
        )
        # ساخت نسخه جدیدتر فعال
        latest = AppVersion.objects.create(
            version_name="1.1.0",
            version_code=5,
            apk_url="https://example.com/app-v1.1.0.apk",
            release_notes="رفع باگ‌ها و بهبود عملکرد",
            is_force_update=True,
            is_active=True,
        )

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["version_name"], "1.1.0")
        self.assertEqual(response.data["version_code"], 5)
        self.assertEqual(response.data["apk_download_url"], "https://example.com/app-v1.1.0.apk")
        self.assertEqual(response.data["release_notes"], "رفع باگ‌ها و بهبود عملکرد")
        self.assertTrue(response.data["is_force_update"])
