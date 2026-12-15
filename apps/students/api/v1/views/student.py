from django.db.models import Prefetch
from rest_framework.decorators import action
from rest_framework.response import Response
from apps.accounts.models import User
from apps.core.permissions import (
    IsParentReadOnly,
    IsSchoolAdminOrTeacherReadOnly,
    IsTeacherOrSchoolAdmin,
)
from apps.core.viewsets import BaseViewSet
from apps.students.api.v1.serializers.student import (
    EnrollmentSerializer,
    StudentSearchResultSerializer,
    StudentSerializer,
)
from apps.students.api.v1.filters import EnrollmentFilter, StudentFilter
from apps.students.models import Enrollment, Student
from apps.students.services import apply_student_search_and_filters
from django.http import HttpResponse
from apps.attendance.models import AttendanceRecord
from apps.core.excel_utils import parse_optional_jalali_date
from apps.discipline.models import DisciplinaryRecord
from apps.students.exports import (
    generate_class_activity_workbook,
    generate_student_activity_workbook,
)

class StudentAccessPermission(IsSchoolAdminOrTeacherReadOnly):
    """
    - ادمین مدرسه: دسترسی کامل (CRUD)
    - معلم: دسترسی مشاهده (Read-only) فقط به دانش‌آموزان کلاس‌های خودش
    - ولی: دسترسی مشاهده (Read-only) فقط به فرزندان خودش
    """
    def has_permission(self, request, view):
        if super().has_permission(request, view):
            return True
        return IsParentReadOnly().has_permission(request, view)


class StudentViewSet(BaseViewSet):
    queryset = Student.objects.all()
    serializer_class = StudentSerializer
    filterset_class = StudentFilter
    permission_classes = [StudentAccessPermission]
    teacher_classroom_lookup = None
    parent_student_lookup = None
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user

        # دسترسی معلم: فقط دانش‌آموزان فعال با ثبت‌نام فعال در کلاس‌های تخصیص‌یافته به معلم در سال تحصیلی جاری
        if user.role == User.Role.TEACHER:
            qs = qs.filter(
                is_active=True,
                enrollments__classroom__teacher_assignments__teacher=user,
                enrollments__is_active=True,
                enrollments__academic_year__is_current=True,
                enrollments__classroom__is_active=True,
            )

        # دسترسی ولی: فقط فرزندان فعال و تأییدشده‌ی خودش
        elif user.role == User.Role.PARENT:
            qs = qs.filter(
                is_active=True,
                parent_links__parent_user=user,
                parent_links__is_verified=True,
            )

        # فیلتر وضعیت فعال/غیرفعال برای ادمین مدرسه
        is_active_param = self.request.query_params.get("is_active")
        if is_active_param is not None:
            if is_active_param.lower() in ("true", "1"):
                qs = qs.filter(is_active=True)
            elif is_active_param.lower() in ("false", "0"):
                qs = qs.filter(is_active=False)

        # اعمال فیلترهای جستجو و pg_trgm
        qs = apply_student_search_and_filters(qs, self.request.query_params)

        active_enrollments = Enrollment.objects.filter(
            is_active=True, academic_year__is_current=True
        ).select_related("classroom", "classroom__grade")

        # اگر کوئری با similarity مرتب نشده باشد، distinct عادی اعمال شود
        if "q" not in self.request.query_params:
            qs = qs.distinct()
        else:
            # در صورت وجود JOIN از سمت معلم یا فیلتر کلاس، جلوگیری از تکرار رکوردها با حفظ ترتیب امتیاز شباهت
            qs = qs.filter(pk__in=qs.values("pk"))
            qs = apply_student_search_and_filters(
                Student.objects.filter(pk__in=qs.values("pk")),
                self.request.query_params,
            )

        return qs.prefetch_related(
            Prefetch("enrollments", queryset=active_enrollments, to_attr="prefetched_enrollments")
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="search",
        permission_classes=[IsTeacherOrSchoolAdmin],
        serializer_class=StudentSearchResultSerializer,
    )
    def search(self, request):
        """
        جستجوی فازی دانش‌آموزان (مخصوص معلم و کادر آموزشی) با پشتیبانی از:
        ?q=...&first_name=...&last_name=...&father_name=...&national_code=...&classroom=...
        """
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
    @action(
        detail=True,
        methods=["get"],
        url_path="activity-report",
        permission_classes=[StudentAccessPermission],
    )
    def student_activity_report(self, request, pk=None):
        """
        گزارش نوع ۲: کارنامه اکسل کامل فعالیت‌های یک دانش‌آموز (حضور و غیاب + انضباطی).
        پارامترهای اختیاری: ?date_from=1404-07-01&date_to=1404-09-30
        """
        student = self.get_object()
        school = self.get_school()
        user = request.user

        date_from = parse_optional_jalali_date(
            request.query_params.get("date_from"), "date_from"
        )
        date_to = parse_optional_jalali_date(
            request.query_params.get("date_to"), "date_to"
        )

        att_qs = AttendanceRecord.objects.for_school(school).filter(
            student=student
        ).select_related("classroom", "recorded_by")
        disc_qs = DisciplinaryRecord.objects.for_school(school).filter(
            student=student
        ).select_related("classroom", "created_by")

        if user.role == User.Role.TEACHER:
            att_qs = att_qs.filter(
                classroom__teacher_assignments__teacher=user
            ).distinct()
            disc_qs = disc_qs.filter(
                classroom__teacher_assignments__teacher=user
            ).distinct()

        if date_from:
            att_qs = att_qs.filter(date__gte=date_from)
            disc_qs = disc_qs.filter(date__gte=date_from)
        if date_to:
            att_qs = att_qs.filter(date__lte=date_to)
            disc_qs = disc_qs.filter(date__lte=date_to)

        content = generate_student_activity_workbook(
            student=student,
            attendance_records=att_qs,
            discipline_records=disc_qs,
            date_from=date_from,
            date_to=date_to,
        )
        response = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = (
            f'attachment; filename="student_activity_{student.national_code}.xlsx"'
        )
        return response

    @action(
        detail=False,
        methods=["get"],
        url_path="activity-report",
        permission_classes=[StudentAccessPermission],
    )
    def class_activity_report(self, request):
        """
        گزارش نوع ۳: گزارش اکسل جامع فعالیت‌های کلاس یا کل مدرسه (حضور و غیاب + انضباطی).
        پارامترهای اختیاری: ?classroom=&date_from=&date_to=&include_present=true|false
        """
        students_qs = self.filter_queryset(self.get_queryset())
        students_list = list(students_qs)
        student_ids = [s.id for s in students_list]

        school = self.get_school()
        user = request.user

        date_from = parse_optional_jalali_date(
            request.query_params.get("date_from"), "date_from"
        )
        date_to = parse_optional_jalali_date(
            request.query_params.get("date_to"), "date_to"
        )
        include_present = str(
            request.query_params.get("include_present", "false")
        ).lower() in ("true", "1")
        classroom_param = request.query_params.get("classroom")

        att_qs = (
            AttendanceRecord.objects.for_school(school)
            .filter(student_id__in=student_ids)
            .select_related("student", "classroom", "recorded_by")
        )
        disc_qs = (
            DisciplinaryRecord.objects.for_school(school)
            .filter(student_id__in=student_ids)
            .select_related("student", "classroom", "created_by")
        )

        if classroom_param and classroom_param.isdigit():
            att_qs = att_qs.filter(classroom_id=int(classroom_param))
            disc_qs = disc_qs.filter(classroom_id=int(classroom_param))

        if user.role == User.Role.TEACHER:
            att_qs = att_qs.filter(
                classroom__teacher_assignments__teacher=user
            ).distinct()
            disc_qs = disc_qs.filter(
                classroom__teacher_assignments__teacher=user
            ).distinct()

        if date_from:
            att_qs = att_qs.filter(date__gte=date_from)
            disc_qs = disc_qs.filter(date__gte=date_from)
        if date_to:
            att_qs = att_qs.filter(date__lte=date_to)
            disc_qs = disc_qs.filter(date__lte=date_to)

        content = generate_class_activity_workbook(
            students=students_list,
            attendance_records=att_qs,
            discipline_records=disc_qs,
            include_present_in_details=include_present,
        )
        response = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = (
            'attachment; filename="class_activity_report.xlsx"'
        )
        return response


class EnrollmentViewSet(BaseViewSet):
    queryset = Enrollment.objects.select_related("student", "classroom", "academic_year")
    serializer_class = EnrollmentSerializer
    filterset_class = EnrollmentFilter
    permission_classes = [IsSchoolAdminOrTeacherReadOnly]
    teacher_classroom_lookup = None

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.role == User.Role.TEACHER:
            qs = qs.filter(
                classroom__teacher_assignments__teacher=user,
                is_active=True,
                academic_year__is_current=True,
                student__is_active=True,
                classroom__is_active=True,
            )
        return qs