import pytest
from rest_framework.test import APIClient
from apps.accounts.models import User
from apps.core.models import AuditLog
from apps.schools.models import AcademicYear, Classroom, Grade, School, TeacherAssignment
from apps.students.models import Enrollment, ParentStudentLink, Student


@pytest.fixture
def discipline_setup(db):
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
        last_name="معلمی",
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

    # معلم ۱ فقط به کلاس «هفتم الف» دسترسی دارد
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
    st2_same_class = Student.objects.create(
        school=school_a,
        first_name="سهراب",
        last_name="علوی",
        father_name="رضا",
        national_code="0123456789",
    )
    st_other_class = Student.objects.create(
        school=school_a,
        first_name="پویا",
        last_name="کریمی",
        father_name="مهدی",
        national_code="0034567895",
    )

    Enrollment.objects.create(
        school=school_a, student=st1, academic_year=year_a, classroom=class_a1
    )
    Enrollment.objects.create(
        school=school_a, student=st2_same_class, academic_year=year_a, classroom=class_a1
    )
    Enrollment.objects.create(
        school=school_a, student=st_other_class, academic_year=year_a, classroom=class_a2
    )

    ParentStudentLink.objects.create(
        school=school_a, parent_user=parent_a1, student=st1, is_verified=True
    )

    return {
        "school_a": school_a,
        "school_b": school_b,
        "admin_a": admin_a,
        "admin_b": admin_b,
        "teacher_a1": teacher_a1,
        "parent_a1": parent_a1,
        "class_a1": class_a1,
        "class_a2": class_a2,
        "st1": st1,
        "st2_same_class": st2_same_class,
        "st_other_class": st_other_class,
    }


@pytest.mark.django_db
def test_create_update_discipline_and_audit_log_tracking(discipline_setup):
    """
    ثبت مورد انضباطی توسط معلم و ویرایش آن توسط ادمین مدرسه + بررسی ثبت دقیق تغییرات در AuditLog.
    """
    client = APIClient()
    client.force_authenticate(user=discipline_setup["teacher_a1"])

    # ۱. ثبت مورد انضباطی توسط معلم کلاس هفتم الف (بدون ارسال classroom؛ تشخیص خودکار کلاس فعال)
    res_create = client.post(
        "/api/v1/discipline/",
        {
            "student": discipline_setup["st1"].id,
            "date": "۱۴۰۴/۰۷/۲۰",
            "category": "BEHAVIORAL",
            "description": "صحبت کردن مکرر هنگام تدریس",
            "score_impact": -1,
        },
        format="json",
    )
    assert res_create.status_code == 201
    record_id = res_create.data["id"]
    assert res_create.data["classroom"] == discipline_setup["class_a1"].id
    assert res_create.data["date"] == "1404-07-20"
    assert res_create.data["created_by_name"] == "رضا معلمی"

    # ۲. ویرایش همان رکورد توسط کادر آموزشی مدرسه
    client.force_authenticate(user=discipline_setup["admin_a"])
    res_patch = client.patch(
        f"/api/v1/discipline/{record_id}/",
        {
            "description": "صحبت کردن در کلاس (پس از تعهد دانش‌آموز بخشیده شد)",
            "score_impact": 0,
        },
        format="json",
    )
    assert res_patch.status_code == 200
    assert res_patch.data["updated_by_name"] == "کاوه مدیری"

    # ۳. بررسی تاریخچه تغییرات (AuditLog) از طریق اکشن /history/
    res_history = client.get(f"/api/v1/discipline/{record_id}/history/")
    assert res_history.status_code == 200
    assert len(res_history.data) == 2

    latest_log = res_history.data[0]
    first_log = res_history.data[1]

    assert latest_log["action"] == AuditLog.Action.UPDATE
    assert latest_log["actor_name"] == "کاوه مدیری"
    assert latest_log["changes"]["score_impact"] == {"old": -1, "new": 0}
    assert latest_log["changes"]["description"]["old"] == "صحبت کردن مکرر هنگام تدریس"

    assert first_log["action"] == AuditLog.Action.CREATE
    assert first_log["actor_name"] == "رضا معلمی"


@pytest.mark.django_db
def test_teacher_cannot_access_or_create_discipline_for_other_classroom(discipline_setup):
    """معلم ۱ فقط مجاز به ثبت و مشاهده پرونده انضباطی کلاس خودش (هفتم الف) است."""
    client = APIClient()

    # ادمین یک مورد انضباطی برای دانش‌آموز کلاس «هفتم ب» ثبت می‌کند
    client.force_authenticate(user=discipline_setup["admin_a"])
    res_admin = client.post(
        "/api/v1/discipline/",
        {
            "student": discipline_setup["st_other_class"].id,
            "date": "1404-07-21",
            "category": "TARDINESS",
            "description": "تاخیر صبحگاهی",
        },
        format="json",
    )
    assert res_admin.status_code == 201
    other_record_id = res_admin.data["id"]

    # معلم ۱ (معلم هفتم الف) نباید بتواند برای دانش‌آموز هفتم ب مورد انضباطی ثبت کند -> 403
    client.force_authenticate(user=discipline_setup["teacher_a1"])
    res_forbidden_create = client.post(
        "/api/v1/discipline/",
        {
            "student": discipline_setup["st_other_class"].id,
            "date": "1404-07-21",
            "category": "BEHAVIORAL",
            "description": "تلاش غیرمجاز",
        },
        format="json",
    )
    assert res_forbidden_create.status_code == 403

    # معلم ۱ نباید پرونده دانش‌آموز هفتم ب را ببیند یا ویرایش کند -> 404
    assert client.get(f"/api/v1/discipline/{other_record_id}/").status_code == 404
    assert (
        client.patch(
            f"/api/v1/discipline/{other_record_id}/", {"description": "تغییر"}
        ).status_code
        == 404
    )


@pytest.mark.django_db
def test_parent_read_only_own_child_and_cross_school_isolation(discipline_setup):
    """
    - ولی فقط پرونده انضباطی فرزند خودش (st1) را می‌بیند و پرونده هم‌کلاسی فرزندش (st2) را نمی‌بیند.
    - ولی اجازه ثبت، ویرایش یا مشاهده AuditLog را ندارد.
    - ادمین مدرسه B هیچ دسترسی به پرونده‌ها یا لاگ‌های مدرسه A ندارد.
    """
    client = APIClient()
    client.force_authenticate(user=discipline_setup["admin_a"])

    # ثبت مورد برای فرزندِ ولی (st1) و هم‌کلاسی‌اش (st2)
    res1 = client.post(
        "/api/v1/discipline/",
        {
            "student": discipline_setup["st1"].id,
            "date": "1404-07-22",
            "category": "MERIT",
            "description": "کسب رتبه اول المپیاد ریاضی مدرسه",
            "score_impact": 2,
        },
        format="json",
    )
    rec1_id = res1.data["id"]

    res2 = client.post(
        "/api/v1/discipline/",
        {
            "student": discipline_setup["st2_same_class"].id,
            "date": "1404-07-22",
            "category": "BEHAVIORAL",
            "description": "مورد مربوط به دانش‌آموز دیگر",
        },
        format="json",
    )
    rec2_id = res2.data["id"]

    # ۱. بررسی دسترسی ولی (PARENT)
    client.force_authenticate(user=discipline_setup["parent_a1"])
    res_parent_list = client.get("/api/v1/discipline/")
    assert res_parent_list.status_code == 200
    returned_ids = [r["id"] for r in res_parent_list.data["results"]]
    assert returned_ids == [rec1_id]

    assert client.get(f"/api/v1/discipline/{rec2_id}/").status_code == 404
    assert client.post("/api/v1/discipline/", {}).status_code == 403
    assert client.get(f"/api/v1/discipline/{rec1_id}/history/").status_code == 403

    # ۲. بررسی ایزولاسیون بین مدارس (ادمین مدرسه B)
    client.force_authenticate(user=discipline_setup["admin_b"])
    assert client.get("/api/v1/discipline/").data["results"] == []
    assert client.get(f"/api/v1/discipline/{rec1_id}/").status_code == 404
    assert client.get("/api/v1/discipline/audit-logs/").data["results"] == []


@pytest.mark.django_db
def test_disciplinary_record_cross_school_scoping(discipline_setup):
    """بررسی SchoolScopedPrimaryKeyRelatedField در سریالایزر انضباطی برای دانش‌آموز و کلاس."""
    school_b = discipline_setup["school_b"]
    st_b = Student.objects.create(
        school=school_b,
        first_name="مانی",
        last_name="شمس",
        father_name="سعید",
        national_code="0079075614",
    )
    grade_b = Grade.objects.create(school=school_b, title="هشتم", level_order=8)
    year_b = AcademicYear.objects.create(
        school=school_b,
        title="۱۴۰۴-۱۴۰۵",
        start_date="2025-09-23",
        end_date="2026-06-21",
        is_current=True,
    )
    class_b = Classroom.objects.create(
        school=school_b, academic_year=year_b, grade=grade_b, name="هشتم الف"
    )

    client = APIClient()
    client.force_authenticate(user=discipline_setup["admin_a"])

    # ۱. تلاش برای ارجاع به دانش‌آموز مدرسه B
    res_st = client.post(
        "/api/v1/discipline/",
        {
            "student": st_b.id,
            "classroom": discipline_setup["class_a1"].id,
            "date": "1404-07-25",
            "category": "BEHAVIORAL",
            "description": "تلاش غیرمجاز با دانش‌آموز مدرسه دیگر",
        },
        format="json",
    )
    assert res_st.status_code == 400
    assert "student" in (res_st.data.get("errors") or res_st.data)

    # ۲. تلاش برای ارجاع به کلاس مدرسه B
    res_cl = client.post(
        "/api/v1/discipline/",
        {
            "student": discipline_setup["st1"].id,
            "classroom": class_b.id,
            "date": "1404-07-25",
            "category": "BEHAVIORAL",
            "description": "تلاش غیرمجاز با کلاس مدرسه دیگر",
        },
        format="json",
    )
    assert res_cl.status_code == 400
    assert "classroom" in (res_cl.data.get("errors") or res_cl.data)
    
@pytest.mark.django_db
def test_teacher_cannot_update_or_delete_other_teacher_or_admin_record(discipline_setup):
    """
    بررسی محدودیت مالکیت معلم روی پرونده انضباطی در یک کلاس مشترک:
    - معلم ۲ در همان کلاس می‌تواند مورد ثبت‌شده توسط معلم ۱ را ببیند (200)،
      اما نمی‌تواند آن را ویرایش (PATCH/PUT) یا حذف (DELETE) کند (403).
    - معلم ۱ می‌تواند مورد ثبت‌شده توسط خودش را ویرایش و حذف کند.
    - معلم نمی‌تواند مورد ثبت‌شده توسط ادمین مدرسه را ویرایش یا حذف کند (403)،
      اما ادمین مدرسه مجاز به ویرایش/حذف همه موارد مدرسه است.
    """
    school_a = discipline_setup["school_a"]
    class_a1 = discipline_setup["class_a1"]
    st1 = discipline_setup["st1"]
    teacher_a1 = discipline_setup["teacher_a1"]
    admin_a = discipline_setup["admin_a"]

    teacher_a2 = User.objects.create_user(
        username="teacher_a2",
        password="pass1234",
        first_name="سعید",
        last_name="کریمی",
        school=school_a,
        role=User.Role.TEACHER,
    )
    TeacherAssignment.objects.create(
        school=school_a,
        teacher=teacher_a2,
        classroom=class_a1,
        subject_name="ادبیات",
        session_number=2,
    )

    client = APIClient()

    # ۱. معلم ۱ یک مورد انضباطی ثبت می‌کند
    client.force_authenticate(user=teacher_a1)
    res_create = client.post(
        "/api/v1/discipline/",
        {
            "student": st1.id,
            "date": "1404-07-26",
            "category": "BEHAVIORAL",
            "description": "ایجاد بی‌نظمی در کلاس ریاضی",
            "score_impact": -1,
        },
        format="json",
    )
    assert res_create.status_code == 201
    teacher1_record_id = res_create.data["id"]

    # ۲. معلم ۲ (هم‌کلاس) می‌تواند ببیند، اما ویرایش و حذف آن مسدود است (403)
    client.force_authenticate(user=teacher_a2)
    assert client.get(f"/api/v1/discipline/{teacher1_record_id}/").status_code == 200
    assert (
        client.patch(
            f"/api/v1/discipline/{teacher1_record_id}/",
            {"description": "تغییر توسط معلم دیگر"},
            format="json",
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/discipline/{teacher1_record_id}/").status_code == 403

    # ۳. خود معلم ۱ (ایجادکننده) می‌تواند آن را ویرایش و حذف کند
    client.force_authenticate(user=teacher_a1)
    res_own_patch = client.patch(
        f"/api/v1/discipline/{teacher1_record_id}/",
        {"description": "اصلاح توضیح توسط خود معلم"},
        format="json",
    )
    assert res_own_patch.status_code == 200
    assert client.delete(f"/api/v1/discipline/{teacher1_record_id}/").status_code == 204

    # ۴. ادمین مدرسه موردی ثبت می‌کند؛ معلم ۱ نباید بتواند آن را ویرایش یا حذف کند
    client.force_authenticate(user=admin_a)
    res_admin_rec = client.post(
        "/api/v1/discipline/",
        {
            "student": st1.id,
            "date": "1404-07-27",
            "category": "TARDINESS",
            "description": "تأخیر ثبت‌شده توسط دفتر مدرسه",
        },
        format="json",
    )
    assert res_admin_rec.status_code == 201
    admin_record_id = res_admin_rec.data["id"]

    client.force_authenticate(user=teacher_a1)
    assert (
        client.patch(
            f"/api/v1/discipline/{admin_record_id}/",
            {"description": "تلاش معلم برای تغییر پرونده ادمین"},
            format="json",
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/discipline/{admin_record_id}/").status_code == 403