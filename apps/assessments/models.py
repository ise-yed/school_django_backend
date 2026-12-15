from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import SchoolOwnedModel


class Assessment(SchoolOwnedModel):
    class AssessmentType(models.TextChoices):
        WRITTEN = "WRITTEN", "امتحان کتبی"
        ORAL = "ORAL", "ارزشیابی شفاهی"
        QUIZ = "QUIZ", "کوییز / آزمون کلاسی"
        MIDTERM = "MIDTERM", "میان‌ترم"
        FINAL = "FINAL", "پایان‌ترم"
        HOMEWORK = "HOMEWORK", "تکلیف / پروژه"
        PRACTICAL = "PRACTICAL", "عملی / آزمایشگاهی"

    class GradingType(models.TextChoices):
        NUMERIC = "NUMERIC", "عددی"
        DESCRIPTIVE = "DESCRIPTIVE", "توصیفی"

    classroom = models.ForeignKey(
        "schools.Classroom",
        on_delete=models.CASCADE,
        related_name="assessments",
        verbose_name="کلاس",
    )
    subject_name = models.CharField(max_length=100, verbose_name="نام درس")
    title = models.CharField(max_length=150, verbose_name="عنوان ارزشیابی")
    assessment_type = models.CharField(
        max_length=20,
        choices=AssessmentType.choices,
        default=AssessmentType.WRITTEN,
        verbose_name="نوع ارزشیابی",
    )
    date = models.DateField(verbose_name="تاریخ برگزاری")
    grading_type = models.CharField(
        max_length=20,
        choices=GradingType.choices,
        default=GradingType.NUMERIC,
        verbose_name="نوع نمره‌دهی",
    )
    max_score = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("20.00"),
        validators=[MinValueValidator(Decimal("0.01"))],
        verbose_name="سقف نمره",
    )
    description = models.TextField(
        blank=True,
        default="",
        verbose_name="توضیحات",
    )
    is_published_to_parents = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="نمایش به اولیا",
    )
    published_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="زمان انتشار برای اولیا",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_assessments",
        verbose_name="ایجادکننده",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_assessments",
        verbose_name="آخرین ویرایش‌کننده",
    )

    class Meta:
        verbose_name = "ارزشیابی"
        verbose_name_plural = "ارزشیابی‌ها"
        ordering = ["-date", "-id"]
        indexes = [
            models.Index(
                fields=["school", "classroom", "date"],
                name="idx_assess_school_cls_date",
            ),
            models.Index(
                fields=["school", "is_published_to_parents"],
                name="idx_assess_school_published",
            ),
        ]

    def __str__(self):
        return f"{self.title} - {self.subject_name} ({self.classroom})"


class AssessmentScore(SchoolOwnedModel):
    class DescriptiveGrade(models.TextChoices):
        EXCELLENT = "EXCELLENT", "خیلی خوب"
        GOOD = "GOOD", "خوب"
        ACCEPTABLE = "ACCEPTABLE", "قابل قبول"
        NEEDS_EFFORT = "NEEDS_EFFORT", "نیاز به تلاش بیشتر"

    assessment = models.ForeignKey(
        Assessment,
        on_delete=models.CASCADE,
        related_name="scores",
        verbose_name="ارزشیابی",
    )
    student = models.ForeignKey(
        "students.Student",
        on_delete=models.CASCADE,
        related_name="assessment_scores",
        verbose_name="دانش‌آموز",
    )
    score = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="نمره عددی",
    )
    descriptive_grade = models.CharField(
        max_length=20,
        choices=DescriptiveGrade.choices,
        blank=True,
        default="",
        verbose_name="ارزشیابی توصیفی",
    )
    is_absent = models.BooleanField(
        default=False,
        verbose_name="غایب در امتحان",
    )
    note = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="توضیحات معلم",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_assessment_scores",
        verbose_name="ثبت‌کننده نمره",
    )

    class Meta:
        verbose_name = "نمره ارزشیابی"
        verbose_name_plural = "نمرات ارزشیابی"
        ordering = [
            "-assessment__date",
            "-assessment_id",
            "student__last_name",
            "student__first_name",
        ]
        indexes = [
            models.Index(
                fields=["school", "student"],
                name="idx_assess_score_school_stu",
            ),
            models.Index(
                fields=["school", "assessment"],
                name="idx_assess_score_school_ass",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "assessment", "student"],
                name="uq_assessment_score_school_assessment_student",
            )
        ]

    def __str__(self):
        return f"{self.student} - {self.assessment}: {self.display_result}"

    @property
    def display_result(self) -> str:
        if self.is_absent:
            return "غایب در امتحان"
        if self.assessment.grading_type == Assessment.GradingType.DESCRIPTIVE:
            return self.get_descriptive_grade_display() if self.descriptive_grade else "ثبت‌نشده"
        if self.score is not None:
            return f"{self.score:g} از {self.assessment.max_score:g}"
        return "ثبت‌نشده"