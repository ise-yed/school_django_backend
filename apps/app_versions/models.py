from django.db import models


class AppVersion(models.Model):
    """
    مدل نگهداری نسخه‌های برنامه موبایل.
    هر رکورد یک نسخه از APK را نمایش می‌دهد.
    """

    version_name = models.CharField(
        max_length=20,
        verbose_name="نام نسخه",
        help_text="مثال: 1.2.0",
    )
    version_code = models.PositiveIntegerField(
        unique=True,
        verbose_name="کد نسخه (build number)",
        help_text="عدد صحیح افزایشی — مثال: 12",
    )
    apk_file = models.FileField(
        upload_to="apks/",
        null=True,
        blank=True,
        verbose_name="فایل APK",
        help_text="فایل APK را آپلود کنید (اولویت بر URL خارجی دارد)",
    )
    apk_url = models.URLField(
        null=True,
        blank=True,
        verbose_name="لینک خارجی APK",
        help_text="در صورتی که فایل APK آپلود نشده، این URL استفاده می‌شود",
    )
    release_notes = models.TextField(
        blank=True,
        verbose_name="یادداشت‌های انتشار",
        help_text="تغییرات این نسخه را بنویسید",
    )
    is_force_update = models.BooleanField(
        default=False,
        verbose_name="بروزرسانی اجباری",
        help_text="اگر فعال باشد، کاربران مجبور به بروزرسانی می‌شوند",
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="فعال",
        help_text="فقط نسخه‌های فعال به کاربران نمایش داده می‌شوند",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاریخ ایجاد")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="آخرین بروزرسانی")

    class Meta:
        ordering = ["-version_code"]
        verbose_name = "نسخه برنامه"
        verbose_name_plural = "نسخه‌های برنامه"

    def __str__(self):
        return f"v{self.version_name} (build {self.version_code})"
