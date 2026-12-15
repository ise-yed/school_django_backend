from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.http import HttpResponse
from apps.discipline.exports import generate_discipline_export_workbook
from apps.students.models import Enrollment, Student
from apps.accounts.models import User
from apps.core.fields import JalaliDateField
from apps.core.models import AuditLog
from apps.core.permissions import (
    IsParentReadOnly,
    IsSchoolAdmin,
    IsTeacherOrSchoolAdmin,
)
from apps.core.viewsets import BaseViewSet
from apps.discipline.api.v1.serializers.discipline import (
    AuditLogSerializer,
    DisciplinaryRecordSerializer,
)
from apps.discipline.models import DisciplinaryRecord
from apps.discipline.services import (
    create_disciplinary_record,
    delete_disciplinary_record,
    get_client_ip,
    update_disciplinary_record,
)


class DisciplineAccessPermission(IsTeacherOrSchoolAdmin):
    """
    - ادمین مدرسه و معلم: ثبت، مشاهده و ویرایش (معلم فقط برای کلاس‌های خودش)
    - ولی: فقط مشاهده (Read-only) برای فرزندان تأییدشده خودش
    """
    def has_permission(self, request, view):
        if super().has_permission(request, view):
            return True
        return IsParentReadOnly().has_permission(request, view)


from apps.discipline.api.v1.filters import DisciplinaryRecordFilter


class DisciplinaryRecordViewSet(BaseViewSet):
    queryset = DisciplinaryRecord.objects.select_related(
        "student", "classroom", "created_by", "updated_by"
    )
    serializer_class = DisciplinaryRecordSerializer
    filterset_class = DisciplinaryRecordFilter
    permission_classes = [DisciplineAccessPermission]
    teacher_classroom_lookup = "classroom__teacher_assignments__teacher"
    parent_student_lookup = "student__parent_links__parent_user"

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user

        if user.role == User.Role.PARENT:
            qs = qs.filter(
                student__parent_links__parent_user=user,
                student__parent_links__is_verified=True,
            )

        return qs.distinct()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record = create_disciplinary_record(
            school=self.get_school(),
            user=request.user,
            validated_data=serializer.validated_data,
            ip_address=get_client_ip(request),
        )
        output = self.get_serializer(record).data
        return Response(output, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        record = update_disciplinary_record(
            record=instance,
            user=request.user,
            validated_data=serializer.validated_data,
            ip_address=get_client_ip(request),
        )
        return Response(self.get_serializer(record).data, status=status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        delete_disciplinary_record(
            record=instance,
            user=request.user,
            ip_address=get_client_ip(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(
        detail=True,
        methods=["get"],
        url_path="history",
        permission_classes=[IsTeacherOrSchoolAdmin],
    )
    def history(self, request, pk=None):
        """
        مشاهده‌ی تاریخچه‌ی تغییرات (AuditLog) یک مورد انضباطی خاص توسط معلم همان کلاس یا کادر آموزشی.
        """
        record = self.get_object()
        logs = (
            AuditLog.objects.for_school(self.get_school())
            .filter(target_model="DisciplinaryRecord", target_id=str(record.id))
            .select_related("actor")
            .order_by("-created_at", "-id")
        )
        serializer = AuditLogSerializer(logs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    @action(
        detail=False,
        methods=["get"],
        url_path="export",
        permission_classes=[DisciplineAccessPermission],
    )
    def export_excel(self, request):
        """
        خروجی اکسل پرونده‌های انضباطی با پشتیبانی از فیلترهای:
        ?classroom=&student=&category=&date=&date_from=&date_to=
        """
        qs = self.filter_queryset(self.get_queryset()).select_related(
            "student", "classroom", "created_by", "updated_by"
        )

        # ساخت لیست پایه دانش‌آموزان در صورت فیلتر روی کلاس یا یک دانش‌آموز خاص
        # تا دانش‌آموزان بدون تذکر نیز با نمره ۲۰ در شیت جمع‌بندی بیایند
        students_roster = None
        school = self.get_school()
        user = request.user
        classroom_param = request.query_params.get("classroom")
        student_param = request.query_params.get("student")

        if student_param and student_param.isdigit():
            st_qs = Student.objects.for_school(school).filter(pk=int(student_param))
            if user.role == User.Role.TEACHER:
                st_qs = st_qs.filter(
                    enrollments__classroom__teacher_assignments__teacher=user,
                    enrollments__is_active=True,
                )
            elif user.role == User.Role.PARENT:
                st_qs = st_qs.filter(
                    parent_links__parent_user=user,
                    parent_links__is_verified=True,
                )
            st_obj = st_qs.distinct().first()
            if st_obj:
                enr = (
                    st_obj.enrollments.filter(is_active=True)
                    .select_related("classroom")
                    .order_by("-academic_year__is_current", "-id")
                    .first()
                )
                students_roster = [
                    {
                        "student": st_obj,
                        "classroom_name": enr.classroom.name if enr else "—",
                    }
                ]
        elif classroom_param and classroom_param.isdigit():
            enr_qs = (
                Enrollment.objects.for_school(school)
                .filter(
                    classroom_id=int(classroom_param),
                    is_active=True,
                    student__is_active=True,
                )
                .select_related("student", "classroom")
                .order_by("student__last_name", "student__first_name", "student_id")
            )
            if user.role == User.Role.TEACHER:
                enr_qs = enr_qs.filter(classroom__teacher_assignments__teacher=user)
            elif user.role == User.Role.PARENT:
                enr_qs = enr_qs.filter(
                    student__parent_links__parent_user=user,
                    student__parent_links__is_verified=True,
                )
            students_roster = [
                {"student": e.student, "classroom_name": e.classroom.name}
                for e in enr_qs.distinct()
            ]

        content = generate_discipline_export_workbook(
            qs,
            students_roster=students_roster,
        )
        response = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = 'attachment; filename="discipline_report.xlsx"'
        return response


class DisciplinaryAuditLogViewSet(BaseViewSet):
    """مشاهده‌ی تمام لاگ‌های تغییرات پرونده‌های انضباطی مدرسه (مخصوص کادر آموزشی SCHOOL_ADMIN)."""
    queryset = AuditLog.objects.filter(target_model="DisciplinaryRecord").select_related("actor")
    serializer_class = AuditLogSerializer
    permission_classes = [IsSchoolAdmin]
    http_method_names = ["get", "head", "options"]