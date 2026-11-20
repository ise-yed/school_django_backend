import datetime
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord
from apps.discipline.models import DisciplinaryRecord
from apps.notifications.enums import AnnouncementTargetType, NotificationChannel
from apps.notifications.services import create_and_dispatch_announcement
from apps.schools.models import AcademicYear, Classroom, Grade, School, TeacherAssignment
from apps.students.models import Enrollment, ParentStudentLink, Student


class Command(BaseCommand):
    help = "ایجاد داده‌های تستی کامل برای تمام نقش‌ها (سوپریوزر، ادمین مدرسه، معلم و اولیا)"

    @transaction.atomic
    def handle(self, *args, **options):
        # ۱. ساخت مدیر سیستم (SUPERUSER)
        superuser, created = User.objects.get_or_create(
            username="superadmin",
            defaults={
                "first_name": "مدیر",
                "last_name": "کل سامانه",
                "role": User.Role.SUPERUSER,
                "is_staff": True,
                "is_superuser": True,
                "is_active": True,
            },
        )
        superuser.set_password("123456")
        superuser.save()

        # ۲. ساخت دو مدرسه فعال
        school_a, _ = School.objects.update_or_create(
            code="alborz",
            defaults={"name": "دبیرستان ماندگار البرز", "is_active": True},
        )
        school_b, _ = School.objects.update_or_create(
            code="allameh",
            defaults={"name": "دبیرستان علامه حلی", "is_active": True},
        )

        # ۳. ساخت ادمین‌های مدارس (SCHOOL_ADMIN)
        admin_a, _ = User.objects.update_or_create(
            username="admin_alborz",
            defaults={
                "school": school_a,
                "role": User.Role.SCHOOL_ADMIN,
                "first_name": "کاوه",
                "last_name": "مدیری",
                "phone_number": "09120001122",
                "is_active": True,
            },
        )
        admin_a.set_password("123456")
        admin_a.save()

        admin_b, _ = User.objects.update_or_create(
            username="admin_allameh",
            defaults={
                "school": school_b,
                "role": User.Role.SCHOOL_ADMIN,
                "first_name": "بهرام",
                "last_name": "رادان",
                "phone_number": "09120003344",
                "is_active": True,
            },
        )
        admin_b.set_password("123456")
        admin_b.save()

        # ۴. ساخت معلمان در مدرسه البرز (TEACHER)
        teacher_1, _ = User.objects.update_or_create(
            username="teacher_reza",
            defaults={
                "school": school_a,
                "role": User.Role.TEACHER,
                "first_name": "رضا",
                "last_name": "علوی",
                "phone_number": "09121001001",
                "is_active": True,
            },
        )
        teacher_1.set_password("123456")
        teacher_1.save()

        teacher_2, _ = User.objects.update_or_create(
            username="teacher_saeed",
            defaults={
                "school": school_a,
                "role": User.Role.TEACHER,
                "first_name": "سعید",
                "last_name": "کریمی",
                "phone_number": "09121001002",
                "is_active": True,
            },
        )
        teacher_2.set_password("123456")
        teacher_2.save()

        # ۵. ساخت سال تحصیلی، پایه و کلاس‌ها در مدرسه البرز
        year_a, _ = AcademicYear.objects.update_or_create(
            school=school_a,
            title="۱۴۰۴-۱۴۰۵",
            defaults={
                "start_date": datetime.date(2025, 9, 23),
                "end_date": datetime.date(2026, 6, 21),
                "is_current": True,
            },
        )
        grade7, _ = Grade.objects.update_or_create(
            school=school_a, title="هفتم", defaults={"level_order": 7}
        )
        grade8, _ = Grade.objects.update_or_create(
            school=school_a, title="هشتم", defaults={"level_order": 8}
        )

        class_7a, _ = Classroom.objects.update_or_create(
            school=school_a,
            academic_year=year_a,
            grade=grade7,
            name="هفتم الف",
            defaults={"is_active": True},
        )
        class_7b, _ = Classroom.objects.update_or_create(
            school=school_a,
            academic_year=year_a,
            grade=grade7,
            name="هفتم ب",
            defaults={"is_active": True},
        )
        class_8a, _ = Classroom.objects.update_or_create(
            school=school_a,
            academic_year=year_a,
            grade=grade8,
            name="هشتم الف",
            defaults={"is_active": True},
        )

        # ۶. تخصیص برنامه معلمان (TeacherAssignment)
        # معلم ۱ (teacher_reza): کلاس هفتم الف (زنگ ۱ و ۲ بدون محدودیت روز + شنبه زنگ ۳)
        TeacherAssignment.objects.get_or_create(
            school=school_a,
            teacher=teacher_1,
            classroom=class_7a,
            subject_name="ریاضی",
            day_of_week=None,
            session_number=1,
        )
        TeacherAssignment.objects.get_or_create(
            school=school_a,
            teacher=teacher_1,
            classroom=class_7a,
            subject_name="فیزیک",
            day_of_week=None,
            session_number=2,
        )
        TeacherAssignment.objects.get_or_create(
            school=school_a,
            teacher=teacher_2,
            classroom=class_7b,
            subject_name="ادبیات فارسی",
            day_of_week=None,
            session_number=1,
        )

        # ۷. ساخت دانش‌آموزان و ثبت‌نام کلاس (Enrollment)
        st1, _ = Student.objects.update_or_create(
            school=school_a,
            national_code="0012345679",
            defaults={
                "first_name": "امیر",
                "last_name": "رضایی",
                "full_name": "امیر رضایی",
                "father_name": "حسن",
                "student_code": "1001",
                "is_active": True,
            },
        )
        st2, _ = Student.objects.update_or_create(
            school=school_a,
            national_code="0123456789",
            defaults={
                "first_name": "سهراب",
                "last_name": "علوی",
                "full_name": "سهراب علوی",
                "father_name": "رضا",
                "student_code": "1002",
                "is_active": True,
            },
        )
        st3, _ = Student.objects.update_or_create(
            school=school_a,
            national_code="0034567895",
            defaults={
                "first_name": "پویا",
                "last_name": "کریمی",
                "full_name": "پویا کریمی",
                "father_name": "مهدی",
                "student_code": "1003",
                "is_active": True,
            },
        )

        Enrollment.objects.update_or_create(
            school=school_a,
            student=st1,
            academic_year=year_a,
            defaults={"classroom": class_7a, "is_active": True},
        )
        Enrollment.objects.update_or_create(
            school=school_a,
            student=st2,
            academic_year=year_a,
            defaults={"classroom": class_7a, "is_active": True},
        )
        Enrollment.objects.update_or_create(
            school=school_a,
            student=st3,
            academic_year=year_a,
            defaults={"classroom": class_7b, "is_active": True},
        )

        # دانش‌آموز در مدرسه دوم (علامه حلی) برای تست ولیِ چندمدرسه‌ای
        year_b, _ = AcademicYear.objects.update_or_create(
            school=school_b,
            title="۱۴۰۴-۱۴۰۵",
            defaults={
                "start_date": datetime.date(2025, 9, 23),
                "end_date": datetime.date(2026, 6, 21),
                "is_current": True,
            },
        )
        grade_b7, _ = Grade.objects.update_or_create(
            school=school_b, title="هفتم", defaults={"level_order": 7}
        )
        class_b7, _ = Classroom.objects.update_or_create(
            school=school_b,
            academic_year=year_b,
            grade=grade_b7,
            name="هفتم الف",
            defaults={"is_active": True},
        )
        st_b1, _ = Student.objects.update_or_create(
            school=school_b,
            national_code="0079075614",
            defaults={
                "first_name": "کیان",
                "last_name": "علوی",
                "full_name": "کیان علوی",
                "father_name": "رضا",
                "is_active": True,
            },
        )
        Enrollment.objects.update_or_create(
            school=school_b,
            student=st_b1,
            academic_year=year_b,
            defaults={"classroom": class_b7, "is_active": True},
        )

        # ۸. ساخت اولیا (PARENT)
        # الف) ولی تک‌مدرسه‌ای (فقط در دبیرستان البرز): 09121112233
        parent_single, _ = User.objects.update_or_create(
            school=school_a,
            phone_number="09121112233",
            role=User.Role.PARENT,
            defaults={
                "first_name": "حسن",
                "last_name": "رضایی",
                "is_active": True,
            },
        )
        ParentStudentLink.objects.update_or_create(
            school=school_a,
            parent_user=parent_single,
            student=st1,
            defaults={"relation": ParentStudentLink.Relation.FATHER, "is_verified": True},
        )

        # ب) ولی چندمدرسه‌ای (دارای فرزند در هر دو مدرسه البرز و علامه حلی): 09123334455
        parent_multi_a, _ = User.objects.update_or_create(
            school=school_a,
            phone_number="09123334455",
            role=User.Role.PARENT,
            defaults={
                "first_name": "رضا",
                "last_name": "علوی",
                "is_active": True,
            },
        )
        ParentStudentLink.objects.update_or_create(
            school=school_a,
            parent_user=parent_multi_a,
            student=st2,
            defaults={"relation": ParentStudentLink.Relation.FATHER, "is_verified": True},
        )

        parent_multi_b, _ = User.objects.update_or_create(
            school=school_b,
            phone_number="09123334455",
            role=User.Role.PARENT,
            defaults={
                "first_name": "رضا",
                "last_name": "علوی",
                "is_active": True,
            },
        )
        ParentStudentLink.objects.update_or_create(
            school=school_b,
            parent_user=parent_multi_b,
            student=st_b1,
            defaults={"relation": ParentStudentLink.Relation.FATHER, "is_verified": True},
        )

        # ۹. ثبت نمونه حضور و غیاب، مورد انضباطی و اعلان درون‌برنامه‌ای
        today = datetime.date.today()
        AttendanceRecord.objects.update_or_create(
            school=school_a,
            student=st1,
            date=today,
            session_number=1,
            defaults={
                "classroom": class_7a,
                "status": AttendanceRecord.Status.PRESENT,
                "recorded_by": teacher_1,
                "note": "",
            },
        )
        AttendanceRecord.objects.update_or_create(
            school=school_a,
            student=st2,
            date=today,
            session_number=1,
            defaults={
                "classroom": class_7a,
                "status": AttendanceRecord.Status.LATE,
                "recorded_by": teacher_1,
                "note": "۱۰ دقیقه تأخیر",
            },
        )

        DisciplinaryRecord.objects.get_or_create(
            school=school_a,
            student=st1,
            classroom=class_7a,
            date=today,
            category=DisciplinaryRecord.Category.MERIT,
            defaults={
                "description": "مشارکت عالی در حل تمرین‌های ریاضی",
                "score_impact": 2,
                "created_by": teacher_1,
                "updated_by": teacher_1,
            },
        )

        if not school_a.announcements.exists():
            create_and_dispatch_announcement(
                school=school_a,
                user=admin_a,
                validated_data={
                    "title": "خوش‌آمدگویی سال تحصیلی جدید",
                    "body": "اولیای گرامی، به سامانه هوشمند دبیرستان البرز خوش آمدید.",
                    "target_type": AnnouncementTargetType.SCHOOL,
                    "channels": [NotificationChannel.IN_APP],
                },
            )

        self.stdout.write(self.style.SUCCESS("✅ داده‌های تستی با موفقیت ساخته شدند!"))