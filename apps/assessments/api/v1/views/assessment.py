from django.db.models import Avg, Count, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.models import User
from apps.assessments.api.v1.filters import AssessmentFilter, AssessmentScoreFilter
from apps.assessments.api.v1.serializers.assessment import (
    AssessmentScoreSerializer,
    AssessmentSerializer,
    BulkAssessmentScoreSubmitSerializer,
    PublishAssessmentSerializer,
)
from apps.assessments.exports import generate_assessment_export_workbook
from apps.assessments.models import Assessment, AssessmentScore
from apps.assessments.services import (
    bulk_upsert_assessment_scores,
    create_assessment,
    delete_assessment,
    get_assessment_sheet,
    publish_assessment,
    update_assessment,
)
from apps.core.models import AuditLog
from apps.core.permissions import (
    IsParentReadOnly,
    IsSchoolAdmin,
    IsTeacherOrSchoolAdmin,
)
from apps.core.serializers import AuditLogSerializer
from apps.core.viewsets import BaseViewSet
from apps.students.models import Enrollment


class AssessmentScoreAccessPermission(IsTeacherOrSchoolAdmin):
    """
    - ادمین مدرسه و معلم: مشاهده نمرات در محدوده دسترسی خود
    - ولی: فقط مشاهده (Read-only) نمرات منتشرشده‌ی فرزندان تأییدشده‌ی خودش
    """

    def has_permission(self, request, view):
        if super().has_permission(request, view):
            return True
        return IsParentReadOnly().has_permission(request, view)


class AssessmentViewSet(BaseViewSet):
    """
    مدیریت ارزشیابی‌ها و امتحانات کلاسی توسط معلمان و ادمین مدرسه.
    """

    queryset = Assessment.objects.select_related(
        "classroom", "classroom__grade", "created_by", "updated_by"
    )
    serializer_class = AssessmentSerializer
    filterset_class = AssessmentFilter
    permission_classes = [IsTeacherOrSchoolAdmin]
    teacher_classroom_lookup = "classroom__teacher_assignments__teacher"

    def get_queryset(self):
        qs = super().get_queryset()

        # محاسبه دقیق آمار بدون تکرار ناشی از JOINهای teacher_assignments
        graded_subquery = (
            AssessmentScore.objects.filter(assessment_id=OuterRef("pk"))
            .values("assessment_id")
            .annotate(cnt=Count("id"))
            .values("cnt")[:1]
        )
        absent_subquery = (
            AssessmentScore.objects.filter(assessment_id=OuterRef("pk"), is_absent=True)
            .values("assessment_id")
            .annotate(cnt=Count("id"))
            .values("cnt")[:1]
        )
        avg_subquery = (
            AssessmentScore.objects.filter(
                assessment_id=OuterRef("pk"),
                is_absent=False,
                score__isnull=False,
            )
            .values("assessment_id")
            .annotate(avg=Avg("score"))
            .values("avg")[:1]
        )
        total_students_subquery = (
            Enrollment.objects.filter(
                classroom_id=OuterRef("classroom_id"),
                is_active=True,
                student__is_active=True,
            )
            .values("classroom_id")
            .annotate(cnt=Count("id"))
            .values("cnt")[:1]
        )

        return qs.annotate(
            annotated_graded_count=Coalesce(Subquery(graded_subquery), 0),
            annotated_absent_count=Coalesce(Subquery(absent_subquery), 0),
            annotated_total_students_count=Coalesce(
                Subquery(total_students_subquery), 0
            ),
            annotated_average_score=Subquery(avg_subquery),
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        assessment = create_assessment(
            school=self.get_school(),
            user=request.user,
            validated_data=serializer.validated_data,
            ip_address=self.get_client_ip(),
        )
        return Response(
            self.get_serializer(assessment).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        assessment = update_assessment(
            assessment=instance,
            user=request.user,
            validated_data=serializer.validated_data,
            ip_address=self.get_client_ip(),
        )
        return Response(self.get_serializer(assessment).data, status=status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        delete_assessment(
            assessment=instance,
            user=request.user,
            ip_address=self.get_client_ip(),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get"], url_path="sheet")
    def sheet(self, request, pk=None):
        """دریافت لیست کل دانش‌آموزان کلاس + نمره ثبت‌شده برای این ارزشیابی."""
        assessment = self.get_object()
        students = get_assessment_sheet(
            school=self.get_school(),
            user=request.user,
            assessment=assessment,
        )
        return Response(
            {
                "assessment": self.get_serializer(assessment).data,
                "students": students,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="bulk-submit")
    def bulk_submit(self, request, pk=None):
        """ثبت یا ویرایش یک‌جای نمرات دانش‌آموزان این ارزشیابی."""
        assessment = self.get_object()
        serializer = BulkAssessmentScoreSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        result = bulk_upsert_assessment_scores(
            school=self.get_school(),
            user=request.user,
            assessment=assessment,
            scores_payload=data["scores"],
            is_published_to_parents=data.get("is_published_to_parents"),
            notify_parents=data.get("notify_parents", False),
            channels=data.get("channels"),
            ip_address=self.get_client_ip(),
        )
        return Response(result, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="publish")
    def publish(self, request, pk=None):
        """انتشار یا لغو انتشار ارزشیابی برای اولیا همراه با اعلان اختیاری."""
        assessment = self.get_object()
        serializer = PublishAssessmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        result = publish_assessment(
            assessment=assessment,
            user=request.user,
            is_published_to_parents=data["is_published_to_parents"],
            notify_parents=data.get("notify_parents", False),
            channels=data.get("channels"),
            ip_address=self.get_client_ip(),
        )
        return Response(
            {
                "assessment": self.get_serializer(result["assessment"]).data,
                "notified_parents_count": result["notified_parents_count"],
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"], url_path="export")
    def export_excel(self, request, pk=None):
        """خروجی اکسل ریزنمرات یک ارزشیابی."""
        assessment = self.get_object()
        content = generate_assessment_export_workbook(
            school=self.get_school(),
            assessment=assessment,
        )
        response = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = (
            f'attachment; filename="assessment_{assessment.id}_scores.xlsx"'
        )
        return response

    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request, pk=None):
        """تاریخچه تغییرات (AuditLog) یک ارزشیابی و نمرات آن."""
        assessment = self.get_object()
        score_ids = list(
            assessment.scores.values_list("id", flat=True)
        )
        score_id_strs = [str(sid) for sid in score_ids]

        logs = (
            AuditLog.objects.for_school(self.get_school())
            .filter(
                Q(target_model="Assessment", target_id=str(assessment.id))
                | Q(target_model="AssessmentScore", target_id__in=score_id_strs)
            )
            .select_related("actor")
            .order_by("-created_at", "-id")
        )
        return Response(AuditLogSerializer(logs, many=True).data, status=status.HTTP_200_OK)


class AssessmentScoreViewSet(BaseViewSet):
    """
    مشاهده کارنامه نمرات دانش‌آموزان:
    - ادمین مدرسه: همه‌ی نمرات مدرسه
    - معلم: نمرات کلاس‌های تخصیص‌یافته به خودش
    - ولی: فقط نمرات ارزشیابی‌های منتشرشده (is_published_to_parents=True) برای فرزندان تأییدشده‌اش
    """

    queryset = AssessmentScore.objects.select_related(
        "assessment",
        "assessment__classroom",
        "student",
        "recorded_by",
    )
    serializer_class = AssessmentScoreSerializer
    filterset_class = AssessmentScoreFilter
    permission_classes = [AssessmentScoreAccessPermission]
    teacher_classroom_lookup = "assessment__classroom__teacher_assignments__teacher"
    parent_student_lookup = "student__parent_links__parent_user"
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user

        if user.role == User.Role.PARENT:
            qs = qs.filter(
                student__parent_links__parent_user=user,
                student__parent_links__is_verified=True,
                student__is_active=True,
                assessment__is_published_to_parents=True,
            )

        return qs.distinct()


class AssessmentAuditLogViewSet(BaseViewSet):
    """مشاهده تمام لاگ‌های تغییرات ارزشیابی و نمرات مدرسه (مخصوص SCHOOL_ADMIN)."""

    queryset = AuditLog.objects.filter(
        target_model__in=["Assessment", "AssessmentScore"]
    ).select_related("actor")
    serializer_class = AuditLogSerializer
    permission_classes = [IsSchoolAdmin]
    http_method_names = ["get", "head", "options"]