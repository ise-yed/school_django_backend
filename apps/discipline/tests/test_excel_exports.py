import io
import openpyxl
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord
from apps.discipline.models import DisciplinaryRecord
from apps.schools.models import AcademicYear, Classroom, Grade, School, TeacherAssignment
from apps.students.models import Enrollment, ParentStudentLink, Student


@pytest.fixture
def export_setup(db):
    school_a = School.objects.create(name="دبیرستان البرز", code="alborz")
    school_b = School.objects.create(name="دبیرستان علامه", code="allameh")

    admin_a = User.objects.create_user(
        username="admin_a",
        password="pass1234",
        first_name="کاوه",
        last_name="مدیری",
        school=school_a,
        role=User.Role.SCHOOL_ADMIN,
    )
    teacher_a1 = User.objects.create_user(
        username="teacher_a1",
        password="pass1234",
        first_name="رضا",
        last_name="معلمی",
        school=school_a,
        role=User.Role.TEACHER,
    )
    parent_a1 = User.objects.create_user(
        phone_number="09121112233",
        school=school_a,
        role=User.Role.PARENT,
    )
    admin_b = User.objects.create_user(
        username="admin_b",
        password="pass1234",
        school=school_b,
        role=User.Role.SCHOOL_ADMIN,
    )

    year_a = AcademicYear.objects.create(
        school=school_a,
        title="۱۴۰۴-۱۴۰۵",
        start_date="2025-09-23",
        end_date="2026-06-21",
        is_current=True,
    )
    grade7 = Grade.objects.create(school=school_a, title="هفتم", level_order=7)
    class_a1 = Classroom.objects.create(
        school=school_a, academic_year=year_a, grade=grade7, name="هفتم الف"
    )
    class_a2 = Classroom.objects.create(
        school=school_a, academic_year=year_a, grade=grade7, name="هفتم ب"
    )

    TeacherAssignment.objects.create(
        school=school_a,
        teacher=teacher_a1,
        classroom=class_a1,
        subject_name="ریاضی",
        session_number=1,
    )

    st1 = Student.objects.create(
        school=school_a,
        first_name="امیر",
        last_name="رضایی",
        father_name="حسن",
        national_code="0012345679",
    )
    st2 = Student.objects.create(
        school=school_a,
        first_name="سهراب",
        last_name="علوی",
        father_name="رضا",
        national_code="0123456789",
    )
    st_other = Student.objects.create(
        school=school_a,
        first_name="پویا",
        last_name="کریمی",
        father_name="مهدی",
        national_code="0034567895",
    )

    Enrollment.objects.create(school=school_a, student=st1, academic_year=year_a, classroom=class_a1)
    Enrollment.objects.create(school=school_a, student=st2, academic_year=year_a, classroom=class_a1)
    Enrollment.objects.create(school=school_a, student=st_other, academic_year=year_a, classroom=class_a2)

    ParentStudentLink.objects.create(
        school=school_a, parent_user=parent_a1, student=st1, is_verified=True
    )

    # رکورد انضباطی شامل تست Formula Injection برای st1
    DisciplinaryRecord.objects.create(
        school=school_a,
        student=st1,
        classroom=class_a1,
        date="2025-10-12",  # 1404-07-20
        category=DisciplinaryRecord.Category.BEHAVIORAL,
        description="=CMD|' /C calc'!A0 بی‌نظمی",
        score_impact=-2,
        created_by=teacher_a1,
        updated_by=teacher_a1,
    )
    DisciplinaryRecord.objects.create(
        school=school_a,
        student=st1,
        classroom=class_a1,
        date="2025-10-15",  # 1404-07-23
        category=DisciplinaryRecord.Category.MERIT,
        description="پاسخ صحیح در کلاس",
        score_impact=1,
        created_by=teacher_a1,
        updated_by=teacher_a1,
    )
    DisciplinaryRecord.objects.create(
        school=school_a,
        student=st_other,
        classroom=class_a2,
        date="2025-10-12",
        category=DisciplinaryRecord.Category.TARDINESS,
        description="تأخیر در کلاس هفتم ب",
        score_impact=-1,
        created_by=admin_a,
        updated_by=admin_a,
    )

    # سوابق حضور و غیاب
    AttendanceRecord.objects.create(
        school=school_a,
        student=st1,
        classroom=class_a1,
        date="2025-10-12",
        session_number=1,
        status=AttendanceRecord.Status.LATE,
        note="۱۰ دقیقه تأخیر",
        recorded_by=teacher_a1,
    )
    AttendanceRecord.objects.create(
        school=school_a,
        student=st1,
        classroom=class_a1,
        date="2025-10-13",
        session_number=1,
        status=AttendanceRecord.Status.PRESENT,
        recorded_by=teacher_a1,
    )

    return {
        "admin_a": admin_a,
        "admin_b": admin_b,
        "teacher_a1": teacher_a1,
        "parent_a1": parent_a1,
        "class_a1": class_a1,
        "class_a2": class_a2,
        "st1": st1,
        "st2": st2,
        "st_other": st_other,
    }


@pytest.mark.django_db
def test_discipline_export_class_summary_and_formula_sanitization(export_setup):
    client = APIClient()
    client.force_authenticate(user=export_setup["admin_a"])

    res = client.get(
        f"/api/v1/discipline/export/?classroom={export_setup['class_a1'].id}"
    )
    assert res.status_code == 200
    assert "spreadsheetml" in res["Content-Type"]

    wb = openpyxl.load_workbook(io.BytesIO(res.content))
    assert wb.sheetnames == ["جمع‌بندی انضباطی", "ریز موارد انضباطی"]

    ws_sum = wb["جمع‌بندی انضباطی"]
    # هدر + ۲ دانش‌آموز کلاس هفتم الف (st1 با موارد و st2 بدون مورد با نمره ۲۰)
    assert ws_sum.max_row == 3
    rows = list(ws_sum.iter_rows(min_row=2, values_only=True))
    by_nc = {r[3]: r for r in rows}

    assert by_nc["0012345679"][5] == 1   # تذکر
    assert by_nc["0012345679"][6] == 1   # تشویقی
    assert by_nc["0012345679"][8] == -1  # جمع تأثیر نمره (-2 + 1)
    assert by_nc["0012345679"][9] == 19  # نمره پیشنهادی از ۲۰

    assert by_nc["0123456789"][7] == 0   # کل موارد st2
    assert by_nc["0123456789"][9] == 20  # نمره ۲۰ کامل

    # بررسی خنثی‌سازی Formula Injection در شیت ریز موارد
    ws_det = wb["ریز موارد انضباطی"]
    descriptions = [r[8] for r in ws_det.iter_rows(min_row=2, values_only=True)]
    assert any(str(d).startswith("'=CMD") for d in descriptions)


@pytest.mark.django_db
def test_student_single_activity_report_and_permissions(export_setup):
    client = APIClient()

    # ۱. ولی می‌تواند کارنامه فرزند خودش را دانلود کند
    client.force_authenticate(user=export_setup["parent_a1"])
    res_own = client.get(
        f"/api/v1/students/{export_setup['st1'].id}/activity-report/"
    )
    assert res_own.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(res_own.content))
    assert wb.sheetnames == [
        "خلاصه کارنامه فعالیت",
        "پرونده انضباطی و تشویقی",
        "سوابق حضور و غیاب",
    ]
    assert wb["پرونده انضباطی و تشویقی"].max_row == 3  # هدر + ۲ مورد
    assert wb["سوابق حضور و غیاب"].max_row == 3        # هدر + ۲ مورد (حاضر و تأخیر)

    # ولی نباید بتواند کارنامه هم‌کلاسی فرزندش را بگیرد -> 404
    assert (
        client.get(
            f"/api/v1/students/{export_setup['st2'].id}/activity-report/"
        ).status_code
        == 404
    )

    # ۲. ادمین مدرسه B نباید به دانش‌آموز مدرسه A دسترسی داشته باشد -> 404
    client.force_authenticate(user=export_setup["admin_b"])
    assert (
        client.get(
            f"/api/v1/students/{export_setup['st1'].id}/activity-report/"
        ).status_code
        == 404
    )


@pytest.mark.django_db
def test_class_activity_report_teacher_isolation_and_date_filter(export_setup):
    client = APIClient()
    client.force_authenticate(user=export_setup["teacher_a1"])

    # معلم ۱ فقط دانش‌آموزان کلاس هفتم الف را در گزارش جامع می‌بیند (نه st_other از هفتم ب)
    res = client.get("/api/v1/students/activity-report/?date_from=1404-07-20")
    assert res.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(res.content))
    assert wb.sheetnames == [
        "جدول جامع فعالیت‌ها",
        "ریز انضباطی و تشویقی",
        "ریز غیبت‌ها و تأخیرها",
    ]

    ws_sum = wb["جدول جامع فعالیت‌ها"]
    ncs = [r[3] for r in ws_sum.iter_rows(min_row=2, values_only=True)]
    assert "0012345679" in ncs
    assert "0123456789" in ncs
    assert "0034567895" not in ncs

    # در حالت پیش‌فرض (include_present=false) رکورد PRESENT در شیت ۳ نمی‌آید و فقط تأخیر می‌آید
    ws_att = wb["ریز غیبت‌ها و تأخیرها"]
    assert ws_att.max_row == 2  # هدر + ۱ تأخیر

    # تاریخ نامعتبر باید 400 بدهد
    res_bad_date = client.get("/api/v1/students/activity-report/?date_from=invalid")
    assert res_bad_date.status_code == 400