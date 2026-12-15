import io
from unittest.mock import patch

import openpyxl
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.assessments.models import Assessment, AssessmentScore
from apps.core.models import AuditLog
from apps.notifications.enums import NotificationType
from apps.notifications.models import Notification, NotificationDelivery
from apps.schools.models import AcademicYear, Classroom, Grade, School, TeacherAssignment
from apps.students.models import Enrollment, ParentStudentLink, Student


@pytest.fixture
def assessment_setup(db):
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
    admin_b = User.objects.create_user(
        username="admin_b",
        password="pass1234",
        school=school_b,
        role=User.Role.SCHOOL_ADMIN,
    )
    teacher_a1 = User.objects.create_user(
        username="teacher_a1",
        password="pass1234",
        first_name="رضا",
        last_name="علوی",
        school=school_a,
        role=User.Role.TEACHER,
    )
    teacher_a2 = User.objects.create_user(
        username="teacher_a2",
        password="pass1234",
        first_name="سعید",
        last_name="کریمی",
        school=school_a,
        role=User.Role.TEACHER,
    )
    parent_a1 = User.objects.create_user(
        phone_number="09121112233",
        school=school_a,
        role=User.Role.PARENT,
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

    # معلم ۱ دو زنگ مختلف در کلاس هفتم الف دارد (برای تست عدم تکرار در آمار)
    TeacherAssignment.objects.create(
        school=school_a,
        teacher=teacher_a1,
        classroom=class_a1,
        subject_name="ریاضی",
        session_number=1,
    )
    TeacherAssignment.objects.create(
        school=school_a,
        teacher=teacher_a1,
        classroom=class_a1,
        subject_name="هندسه",
        session_number=2,
    )
    # معلم ۲ نیز در همان کلاس هفتم الف تدریس دارد (برای تست مالکیت ارزشیابی)
    TeacherAssignment.objects.create(
        school=school_a,
        teacher=teacher_a2,
        classroom=class_a1,
        subject_name="ادبیات",
        session_number=3,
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

    return {
        "school_a": school_a,
        "school_b": school_b,
        "admin_a": admin_a,
        "admin_b": admin_b,
        "teacher_a1": teacher_a1,
        "teacher_a2": teacher_a2,
        "parent_a1": parent_a1,
        "class_a1": class_a1,
        "class_a2": class_a2,
        "st1": st1,
        "st2": st2,
        "st_other": st_other,
    }


@pytest.mark.django_db
def test_numeric_assessment_sheet_bulk_submit_publish_and_parent_visibility(
    assessment_setup, django_capture_on_commit_callbacks
):
    """
    ۱. معلم ۱ یک ارزشیابی عددی خصوصی (is_published_to_parents=False) می‌سازد.
    ۲. نمرات کلاس را یک‌جا ثبت می‌کند (یک نمره اعشاری + یک غایب) و آمار لیست بدون تکرار دقیق است.
    ۳. پیش از انتشار، ولی هیچ نمره‌ای نمی‌بیند.
    ۴. پس از انتشار همراه با notify_parents=True، ولی هم نمره فرزندش را می‌بیند و هم اعلان دریافت می‌کند.
    """
    client = APIClient()
    client.force_authenticate(user=assessment_setup["teacher_a1"])

    # ۱. ساخت ارزشیابی عددی
    res_create = client.post(
        "/api/v1/assessments/",
        {
            "classroom": assessment_setup["class_a1"].id,
            "subject_name": "ریاضی",
            "title": "امتحان فصل دوم",
            "assessment_type": "WRITTEN",
            "date": "۱۴۰۴/۰۸/۱۰",
            "grading_type": "NUMERIC",
            "max_score": "20.00",
            "is_published_to_parents": False,
        },
        format="json",
    )
    assert res_create.status_code == 201
    assessment_id = res_create.data["id"]
    assert res_create.data["date"] == "1404-08-10"
    assert res_create.data["is_published_to_parents"] is False

    # ۲. ثبت یک‌جای نمرات
    res_bulk = client.post(
        f"/api/v1/assessments/{assessment_id}/bulk-submit/",
        {
            "scores": [
                {
                    "student_id": assessment_setup["st1"].id,
                    "score": "18.75",
                    "note": "عملکرد بسیار خوب",
                },
                {
                    "student_id": assessment_setup["st2"].id,
                    "is_absent": True,
                    "note": "غیبت در روز امتحان",
                },
            ]
        },
        format="json",
    )
    assert res_bulk.status_code == 200
    assert res_bulk.data["created_count"] == 2

    # بررسی دقیق آمار لیست (با وجود ۲ زنگ معلم ۱ در همان کلاس)
    res_list = client.get("/api/v1/assessments/")
    assert res_list.status_code == 200
    assert len(res_list.data["results"]) == 1
    item = res_list.data["results"][0]
    assert item["graded_count"] == 2
    assert item["absent_count"] == 1
    assert item["total_students_count"] == 2
    assert item["average_score"] == 18.75

    # بررسی خطای نمره خارج از سقف (>20)
    res_invalid = client.post(
        f"/api/v1/assessments/{assessment_id}/bulk-submit/",
        {"scores": [{"student_id": assessment_setup["st1"].id, "score": "21.5"}]},
        format="json",
    )
    assert res_invalid.status_code == 400

    # ۳. پیش از انتشار: ولی نباید نتیجه را ببیند
    client.force_authenticate(user=assessment_setup["parent_a1"])
    res_parent_before = client.get("/api/v1/assessments/scores/")
    assert res_parent_before.status_code == 200
    assert res_parent_before.data["results"] == []
    # ولی به اندپوینت مدیریت ارزشیابی دسترسی ندارد
    assert client.get("/api/v1/assessments/").status_code == 403

    # ۴. انتشار ارزشیابی برای اولیا همراه با ارسال اعلان
    client.force_authenticate(user=assessment_setup["teacher_a1"])
    with patch(
        "apps.notifications.tasks.send_notification_delivery_task.delay"
    ) as mock_delay:
        with django_capture_on_commit_callbacks(execute=True):
            res_pub = client.post(
                f"/api/v1/assessments/{assessment_id}/publish/",
                {
                    "is_published_to_parents": True,
                    "notify_parents": True,
                    "channels": ["in_app", "push"],
                },
                format="json",
            )
    assert res_pub.status_code == 200
    assert res_pub.data["assessment"]["is_published_to_parents"] is True
    assert res_pub.data["notified_parents_count"] == 1
    assert mock_delay.call_count == 1
    assert Notification.objects.filter(
        user=assessment_setup["parent_a1"],
        type=NotificationType.ASSESSMENT_RESULT,
    ).exists()
    assert NotificationDelivery.objects.filter(
        user=assessment_setup["parent_a1"],
        type=NotificationType.ASSESSMENT_RESULT,
    ).exists()

    # ۵. پس از انتشار: ولی فقط نمره فرزند خودش (st1) را می‌بیند
    client.force_authenticate(user=assessment_setup["parent_a1"])
    res_parent_after = client.get("/api/v1/assessments/scores/")
    assert res_parent_after.status_code == 200
    assert len(res_parent_after.data["results"]) == 1
    score_item = res_parent_after.data["results"][0]
    assert score_item["student"] == assessment_setup["st1"].id
    assert float(score_item["score"]) == 18.75
    assert score_item["note"] == "عملکرد بسیار خوب"


@pytest.mark.django_db
def test_descriptive_assessment_ownership_isolation_and_excel_export(assessment_setup):
    """
    بررسی نمره‌دهی توصیفی، محدودیت مالکیت معلم هم‌کلاس، ایزولاسیون بین مدارس و خروجی اکسل.
    """
    client = APIClient()
    client.force_authenticate(user=assessment_setup["teacher_a1"])

    # معلم ۱ ارزشیابی توصیفی می‌سازد
    res_create = client.post(
        "/api/v1/assessments/",
        {
            "classroom": assessment_setup["class_a1"].id,
            "subject_name": "علوم",
            "title": "ارزشیابی آزمایشگاه",
            "assessment_type": "PRACTICAL",
            "date": "1404-08-15",
            "grading_type": "DESCRIPTIVE",
        },
        format="json",
    )
    assert res_create.status_code == 201
    assessment_id = res_create.data["id"]

    # ثبت نمره توصیفی
    res_bulk = client.post(
        f"/api/v1/assessments/{assessment_id}/bulk-submit/",
        {
            "scores": [
                {
                    "student_id": assessment_setup["st1"].id,
                    "descriptive_grade": "EXCELLENT",
                    "note": "دقت بالا در انجام آزمایش",
                }
            ]
        },
        format="json",
    )
    assert res_bulk.status_code == 200

    # معلم ۲ (در همان کلاس) می‌تواند ببیند ولی نمی‌تواند ویرایش/نمره‌دهی/انتشار/حذف کند -> 403
    client.force_authenticate(user=assessment_setup["teacher_a2"])
    assert client.get(f"/api/v1/assessments/{assessment_id}/").status_code == 200
    assert (
        client.patch(
            f"/api/v1/assessments/{assessment_id}/", {"title": "تغییر غیرمجاز"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/assessments/{assessment_id}/publish/",
            {"is_published_to_parents": True},
            format="json",
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/assessments/{assessment_id}/").status_code == 403

    # ادمین مدرسه B هیچ دسترسی ندارد -> 404
    client.force_authenticate(user=assessment_setup["admin_b"])
    assert client.get(f"/api/v1/assessments/{assessment_id}/").status_code == 404
    assert client.get("/api/v1/assessments/scores/").data["results"] == []

    # ادمین مدرسه A می‌تواند خروجی اکسل و لاگ تغییرات بگیرد
    client.force_authenticate(user=assessment_setup["admin_a"])
    res_excel = client.get(f"/api/v1/assessments/{assessment_id}/export/")
    assert res_excel.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(res_excel.content))
    assert wb.sheetnames == ["خلاصه ارزشیابی", "ریزنمرات کلاس"]
    ws_scores = wb["ریزنمرات کلاس"]
    assert ws_scores.max_row == 3  # هدر + ۲ دانش‌آموز کلاس هفتم الف

    res_hist = client.get(f"/api/v1/assessments/{assessment_id}/history/")
    assert res_hist.status_code == 200
    assert len(res_hist.data) >= 2
    assert AuditLog.objects.filter(target_model="AssessmentScore").exists()