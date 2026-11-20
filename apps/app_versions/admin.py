from django.contrib import admin
from .models import AppVersion


@admin.register(AppVersion)
class AppVersionAdmin(admin.ModelAdmin):
    list_display = (
        "version_name",
        "version_code",
        "is_active",
        "is_force_update",
        "created_at",
    )
    list_filter = ("is_active", "is_force_update")
    search_fields = ("version_name", "version_code")
    readonly_fields = ("created_at", "updated_at")
    ordering = ("-version_code",)

    fieldsets = (
        (
            "اطلاعات نسخه",
            {
                "fields": (
                    "version_name",
                    "version_code",
                    "is_active",
                    "is_force_update",
                )
            },
        ),
        (
            "فایل APK",
            {
                "fields": ("apk_file", "apk_url"),
                "description": "یا فایل APK آپلود کنید یا URL خارجی وارد کنید.",
            },
        ),
        (
            "توضیحات",
            {"fields": ("release_notes",)},
        ),
        (
            "تاریخ‌ها",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )
