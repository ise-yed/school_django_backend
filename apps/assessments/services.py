from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.assessments.models import Assessment, AssessmentScore
from apps.core.fields import JalaliDateField
from apps.core.models import AuditLog
from apps.core.normalizers import normalize_persian_text
from apps.notifications.enums import (
    NotificationChannel,
    NotificationDeliveryStatus,
    NotificationType,
)
from apps.notifications.models import Notification, NotificationDelivery
from apps.notifications.services import enqueue_notification_delivery
from apps.schools.models import Classroom, TeacherAssignment
from apps.students.models import Enrollment, ParentStudentLink


def ensure_teacher_has_classroom_access(user: User, classroom: Classroom) -> None:
    if user.role == User.Role.SCHOOL_ADMIN:
        return
    if user.role != User.Role.TEACHER:
        raise PermissionDenied("شما مجوز مدیریت ارزشیابی‌ها را ندارید.")

    has_access = TeacherAssignment.objects.for_school(user.school).filter(
        teacher=user, classroom=classroom
    ).exists()
    if not has_access:
        raise PermissionDenied("شما فقط به کلاس‌های تخصیص‌یافته به خودتان دسترسی دارید.")


def ensure_teacher_can_modify_assessment(user: User, assessment: Assessment) -> None:
    """
    ادمین مدرسه مجاز به ویرایش، حذف، انتشار و ثبت نمره در تمام ارزشیابی‌های مدرسه است؛
    معلم فقط روی ارزشیابی‌هایی که خودش ایجاد کرده مجاز به اعمال تغییر است.
    """
    if user.role == User.Role.TEACHER and assessment.created_by_id != user.id:
        raise PermissionDenied(
            "شما فقط مجاز به ویرایش، حذف یا ثبت نمره در ارزشیابی‌های ایجادشده توسط خودتان هستید."
        )


def _serialize_assessment_snapshot(assessment: Assessment) -> dict:
    return {
        "classroom_id": assessment.classroom_id,
        "subject_name": assessment.subject_name,
        "title": assessment.title,
        "assessment_type": assessment.assessment_type,
        "date": JalaliDateField().to_representation(assessment.date),
        "grading_type": assessment.grading_type,
        "max_score": str(assessment.max_score),
        "description": assessment.description,
        "is_published_to_parents": assessment.is_published_to_parents,
    }


def _dispatch_assessment_notifications(
    *,
    school,
    assessment: Assessment,
    channels: list[str],
) -> int:
    """
    ارسال اعلان درون‌برنامه‌ای (و در صورت انتخاب، پوش/پیامک) به اولیای تأییدشده‌ی
    دانش‌آموزان کلاسِ این ارزشیابی.
    """
    if not channels:
        channels = [NotificationChannel.IN_APP, NotificationChannel.PUSH]

    enrolled_student_ids = list(
        Enrollment.objects.for_school(school)
        .filter(
            classroom=assessment.classroom,
            is_active=True,
            student__is_active=True,
        )
        .values_list("student_id", flat=True)
    )
    if not enrolled_student_ids:
        return 0

    scores_by_student = {
        sc.student_id: sc
        for sc in AssessmentScore.objects.for_school(school)
        .filter(assessment=assessment, student_id__in=enrolled_student_ids)
        .select_related("assessment")
    }

    # اگر حداقل یک نمره ثبت شده باشد، فقط به اولیای دانش‌آموزان نمره‌گرفته (یا غایب) اعلان بده؛
    # و اگر هنوز نمره‌ای ثبت نشده ولی منتشر شده، به کل اولیای کلاس اعلان اطلاع‌رسانی بده.
    target_student_ids = (
        list(scores_by_student.keys()) if scores_by_student else enrolled_student_ids
    )

    links = list(
        ParentStudentLink.objects.for_school(school)
        .filter(
            student_id__in=target_student_ids,
            is_verified=True,
            parent_user__is_active=True,
            student__is_active=True,
        )
        .select_related("parent_user", "student")
        .distinct()
    )
    if not links:
        return 0

    jalali_date = JalaliDateField().to_representation(assessment.date)
    notif_title = f"نتیجه ارزشیابی {assessment.subject_name}: {assessment.title}"

    in_app_map: dict[tuple[int, int], Notification] = {}
    if NotificationChannel.IN_APP in channels:
        notifs_to_create = []
        for link in links:
            student_name = (
                link.student.full_name
                or f"{link.student.first_name} {link.student.last_name}".strip()
            )
            sc = scores_by_student.get(link.student_id)
            result_part = f" • نتیجه: {sc.display_result}" if sc else ""
            body = (
                f"نتیجه ارزشیابی «{assessment.title}» درس {assessment.subject_name} "
                f"(تاریخ {jalali_date}) برای {student_name} ثبت شد{result_part}."
            )
            notifs_to_create.append(
                Notification(
                    school=school,
                    user=link.parent_user,
                    student=link.student,
                    type=NotificationType.ASSESSMENT_RESULT,
                    title=notif_title,
                    message=body,
                    data={
                        "assessment_id": assessment.id,
                        "student_id": link.student_id,
                    },
                )
            )
        created_notifs = Notification.objects.bulk_create(notifs_to_create)
        in_app_map = {(n.user_id, n.student_id): n for n in created_notifs}

    deliveries_to_create = []
    for link in links:
        parent_user = link.parent_user
        student_name = (
            link.student.full_name
            or f"{link.student.first_name} {link.student.last_name}".strip()
        )
        sc = scores_by_student.get(link.student_id)
        result_part = f" • نتیجه: {sc.display_result}" if sc else ""
        body = (
            f"نتیجه ارزشیابی «{assessment.title}» درس {assessment.subject_name} "
            f"(تاریخ {jalali_date}) برای {student_name} ثبت شد{result_part}."
        )
        linked_notif = in_app_map.get((parent_user.id, link.student_id))

        if NotificationChannel.PUSH in channels:
            deliveries_to_create.append(
                NotificationDelivery(
                    school=school,
                    notification=linked_notif,
                    user=parent_user,
                    student=link.student,
                    channel=NotificationChannel.PUSH,
                    type=NotificationType.ASSESSMENT_RESULT,
                    recipient=str(parent_user.id),
                    subject=notif_title,
                    body=body,
                    status=NotificationDeliveryStatus.PENDING,
                    data={
                        "assessment_id": assessment.id,
                        "student_id": link.student_id,
                    },
                )
            )

        if NotificationChannel.SMS in channels and parent_user.phone_number:
            deliveries_to_create.append(
                NotificationDelivery(
                    school=school,
                    notification=linked_notif,
                    user=parent_user,
                    student=link.student,
                    channel=NotificationChannel.SMS,
                    type=NotificationType.ASSESSMENT_RESULT,
                    recipient=parent_user.phone_number,
                    subject=notif_title,
                    body=body,
                    status=NotificationDeliveryStatus.PENDING,
                    data={
                        "assessment_id": assessment.id,
                        "student_id": link.student_id,
                    },
                )
            )

    if deliveries_to_create:
        created_deliveries = NotificationDelivery.objects.bulk_create(
            deliveries_to_create
        )
        for d in created_deliveries:
            enqueue_notification_delivery(delivery_id=d.id)

    return len(links)


def create_assessment(
    *,
    school,
    user: User,
    validated_data: dict,
    ip_address: str | None = None,
) -> Assessment:
    classroom = validated_data["classroom"]
    ensure_teacher_has_classroom_access(user, classroom)

    is_published = validated_data.get("is_published_to_parents", False)
    published_at = timezone.now() if is_published else None

    with transaction.atomic():
        assessment = Assessment.objects.create(
            school=school,
            classroom=classroom,
            subject_name=validated_data["subject_name"],
            title=validated_data["title"],
            assessment_type=validated_data.get(
                "assessment_type", Assessment.AssessmentType.WRITTEN
            ),
            date=validated_data["date"],
            grading_type=validated_data.get(
                "grading_type", Assessment.GradingType.NUMERIC
            ),
            max_score=validated_data.get("max_score", Decimal("20.00")),
            description=validated_data.get("description", ""),
            is_published_to_parents=is_published,
            published_at=published_at,
            created_by=user,
            updated_by=user,
        )
        snapshot = _serialize_assessment_snapshot(assessment)
        AuditLog.objects.create(
            school=school,
            actor=user,
            action=AuditLog.Action.CREATE,
            target_model="Assessment",
            target_id=str(assessment.id),
            changes={k: {"old": None, "new": v} for k, v in snapshot.items()},
            ip_address=ip_address,
        )

    return assessment


def update_assessment(
    *,
    assessment: Assessment,
    user: User,
    validated_data: dict,
    ip_address: str | None = None,
) -> Assessment:
    ensure_teacher_has_classroom_access(user, assessment.classroom)
    ensure_teacher_can_modify_assessment(user, assessment)

    if "classroom" in validated_data and validated_data["classroom"] != assessment.classroom:
        if assessment.scores.exists():
            raise ValidationError(
                {"classroom": "پس از ثبت نمره، امکان تغییر کلاس ارزشیابی وجود ندارد."}
            )
        ensure_teacher_has_classroom_access(user, validated_data["classroom"])

    old_snapshot = _serialize_assessment_snapshot(assessment)
    was_published = assessment.is_published_to_parents

    with transaction.atomic():
        for field in (
            "classroom",
            "subject_name",
            "title",
            "assessment_type",
            "date",
            "grading_type",
            "max_score",
            "description",
            "is_published_to_parents",
        ):
            if field in validated_data:
                setattr(assessment, field, validated_data[field])

        if not was_published and assessment.is_published_to_parents:
            assessment.published_at = timezone.now()
        elif was_published and not assessment.is_published_to_parents:
            assessment.published_at = None

        assessment.updated_by = user
        assessment.save()

        new_snapshot = _serialize_assessment_snapshot(assessment)
        diff = {
            k: {"old": old_snapshot[k], "new": new_snapshot[k]}
            for k in old_snapshot
            if old_snapshot[k] != new_snapshot[k]
        }
        if diff:
            AuditLog.objects.create(
                school=assessment.school,
                actor=user,
                action=AuditLog.Action.UPDATE,
                target_model="Assessment",
                target_id=str(assessment.id),
                changes=diff,
                ip_address=ip_address,
            )

    return assessment


def delete_assessment(
    *,
    assessment: Assessment,
    user: User,
    ip_address: str | None = None,
) -> None:
    ensure_teacher_has_classroom_access(user, assessment.classroom)
    ensure_teacher_can_modify_assessment(user, assessment)

    old_snapshot = _serialize_assessment_snapshot(assessment)
    assessment_id = str(assessment.id)
    school = assessment.school

    with transaction.atomic():
        assessment.delete()
        AuditLog.objects.create(
            school=school,
            actor=user,
            action=AuditLog.Action.DELETE,
            target_model="Assessment",
            target_id=assessment_id,
            changes={k: {"old": v, "new": None} for k, v in old_snapshot.items()},
            ip_address=ip_address,
        )


def publish_assessment(
    *,
    assessment: Assessment,
    user: User,
    is_published_to_parents: bool,
    notify_parents: bool = False,
    channels: list[str] | None = None,
    ip_address: str | None = None,
) -> dict:
    ensure_teacher_has_classroom_access(user, assessment.classroom)
    ensure_teacher_can_modify_assessment(user, assessment)

    old_published = assessment.is_published_to_parents
    notified_count = 0

    with transaction.atomic():
        assessment.is_published_to_parents = is_published_to_parents
        assessment.published_at = timezone.now() if is_published_to_parents else None
        assessment.updated_by = user
        assessment.save(
            update_fields=["is_published_to_parents", "published_at", "updated_by", "updated_at"]
        )

        if old_published != is_published_to_parents:
            AuditLog.objects.create(
                school=assessment.school,
                actor=user,
                action=AuditLog.Action.UPDATE,
                target_model="Assessment",
                target_id=str(assessment.id),
                changes={
                    "is_published_to_parents": {
                        "old": old_published,
                        "new": is_published_to_parents,
                    }
                },
                ip_address=ip_address,
            )

        if is_published_to_parents and notify_parents:
            notified_count = _dispatch_assessment_notifications(
                school=assessment.school,
                assessment=assessment,
                channels=channels or [NotificationChannel.IN_APP, NotificationChannel.PUSH],
            )

    return {
        "assessment": assessment,
        "notified_parents_count": notified_count,
    }


def get_assessment_sheet(
    *,
    school,
    user: User,
    assessment: Assessment,
) -> list[dict]:
    """
    دریافت برگه ثبت نمرات یک ارزشیابی:
    لیست کامل دانش‌آموزان فعال کلاس به همراه نمره فعلی (یا خالی در صورت ثبت‌نشدن).
    """
    ensure_teacher_has_classroom_access(user, assessment.classroom)

    enrollments = (
        Enrollment.objects.for_school(school)
        .filter(
            classroom=assessment.classroom,
            is_active=True,
            student__is_active=True,
        )
        .select_related("student")
        .order_by("student__last_name", "student__first_name", "student_id")
    )

    scores_map = {
        sc.student_id: sc
        for sc in AssessmentScore.objects.for_school(school).filter(
            assessment=assessment
        )
    }

    items = []
    for enr in enrollments:
        st = enr.student
        sc = scores_map.get(st.id)
        items.append(
            {
                "student_id": st.id,
                "first_name": st.first_name,
                "last_name": st.last_name,
                "full_name": st.full_name or f"{st.first_name} {st.last_name}".strip(),
                "father_name": st.father_name,
                "national_code": st.national_code,
                "score_id": sc.id if sc else None,
                "score": float(sc.score) if (sc and sc.score is not None) else None,
                "descriptive_grade": sc.descriptive_grade if sc else "",
                "descriptive_grade_display": (
                    sc.get_descriptive_grade_display()
                    if (sc and sc.descriptive_grade)
                    else ""
                ),
                "is_absent": sc.is_absent if sc else False,
                "note": sc.note if sc else "",
            }
        )
    return items


def bulk_upsert_assessment_scores(
    *,
    school,
    user: User,
    assessment: Assessment,
    scores_payload: list[dict],
    is_published_to_parents: bool | None = None,
    notify_parents: bool = False,
    channels: list[str] | None = None,
    ip_address: str | None = None,
) -> dict:
    """
    ثبت، ویرایش یا پاک‌کردن یک‌جای نمرات دانش‌آموزان یک ارزشیابی در یک تراکنش اتمیک.
    """
    ensure_teacher_has_classroom_access(user, assessment.classroom)
    ensure_teacher_can_modify_assessment(user, assessment)

    enrolled_student_ids = set(
        Enrollment.objects.for_school(school)
        .filter(
            classroom=assessment.classroom,
            is_active=True,
            student__is_active=True,
        )
        .values_list("student_id", flat=True)
    )
    if not enrolled_student_ids:
        raise ValidationError("هیچ دانش‌آموز فعالی در این کلاس ثبت‌نام نشده است.")

    incoming_map: dict[int, dict] = {}
    for item in scores_payload:
        st_id = item["student_id"]
        if st_id not in enrolled_student_ids:
            raise ValidationError(
                {"scores": f"دانش‌آموز با شناسه {st_id} عضو فعال این کلاس نیست."}
            )
        if st_id in incoming_map:
            raise ValidationError(
                {"scores": f"دانش‌آموز با شناسه {st_id} بیش از یک‌بار در لیست ارسال شده است."}
            )

        clear_flag = bool(item.get("clear", False))
        is_absent = bool(item.get("is_absent", False))
        raw_score = item.get("score")
        desc_grade = (item.get("descriptive_grade") or "").strip()
        note = normalize_persian_text(item.get("note") or "")

        if clear_flag:
            incoming_map[st_id] = {"clear": True}
            continue

        if is_absent:
            raw_score = None
            desc_grade = ""
        else:
            if assessment.grading_type == Assessment.GradingType.NUMERIC:
                if raw_score is None:
                    raise ValidationError(
                        {
                            "scores": f"برای دانش‌آموز با شناسه {st_id} وارد کردن نمره عددی یا انتخاب گزینه غایب الزامی است."
                        }
                    )
                if raw_score < Decimal("0") or raw_score > assessment.max_score:
                    raise ValidationError(
                        {
                            "scores": f"نمره دانش‌آموز با شناسه {st_id} باید بین ۰ تا {assessment.max_score:g} باشد."
                        }
                    )
                desc_grade = ""
            else:
                if not desc_grade:
                    raise ValidationError(
                        {
                            "scores": f"برای دانش‌آموز با شناسه {st_id} انتخاب وضعیت توصیفی یا گزینه غایب الزامی است."
                        }
                    )
                raw_score = None

        incoming_map[st_id] = {
            "clear": False,
            "score": raw_score,
            "descriptive_grade": desc_grade,
            "is_absent": is_absent,
            "note": note,
        }

    target_student_ids = list(incoming_map.keys())
    notified_count = 0

    with transaction.atomic():
        existing_map = {
            sc.student_id: sc
            for sc in AssessmentScore.objects.for_school(school)
            .select_for_update()
            .filter(assessment=assessment, student_id__in=target_student_ids)
        }

        now = timezone.now()
        to_create = []
        to_update = []
        to_delete_ids = []
        audit_logs_to_create = []

        for st_id, payload in incoming_map.items():
            if payload["clear"]:
                if st_id in existing_map:
                    existing_sc = existing_map[st_id]
                    to_delete_ids.append(existing_sc.id)
                    audit_logs_to_create.append(
                        AuditLog(
                            school=school,
                            actor=user,
                            action=AuditLog.Action.DELETE,
                            target_model="AssessmentScore",
                            target_id=str(existing_sc.id),
                            changes={
                                "student_id": {"old": st_id, "new": None},
                                "score": {
                                    "old": str(existing_sc.score)
                                    if existing_sc.score is not None
                                    else None,
                                    "new": None,
                                },
                                "descriptive_grade": {
                                    "old": existing_sc.descriptive_grade,
                                    "new": None,
                                },
                                "is_absent": {"old": existing_sc.is_absent, "new": None},
                            },
                            ip_address=ip_address,
                        )
                    )
                continue

            if st_id in existing_map:
                sc = existing_map[st_id]
                diff = {}
                old_score_str = str(sc.score) if sc.score is not None else None
                new_score_str = (
                    str(payload["score"]) if payload["score"] is not None else None
                )
                if old_score_str != new_score_str:
                    diff["score"] = {"old": old_score_str, "new": new_score_str}
                if (sc.descriptive_grade or "") != payload["descriptive_grade"]:
                    diff["descriptive_grade"] = {
                        "old": sc.descriptive_grade or "",
                        "new": payload["descriptive_grade"],
                    }
                if sc.is_absent != payload["is_absent"]:
                    diff["is_absent"] = {"old": sc.is_absent, "new": payload["is_absent"]}
                if (sc.note or "") != payload["note"]:
                    diff["note"] = {"old": sc.note or "", "new": payload["note"]}

                sc.score = payload["score"]
                sc.descriptive_grade = payload["descriptive_grade"]
                sc.is_absent = payload["is_absent"]
                sc.note = payload["note"]
                sc.recorded_by = user
                sc.updated_at = now
                to_update.append(sc)

                if diff:
                    audit_logs_to_create.append(
                        AuditLog(
                            school=school,
                            actor=user,
                            action=AuditLog.Action.UPDATE,
                            target_model="AssessmentScore",
                            target_id=str(sc.id),
                            changes=diff,
                            ip_address=ip_address,
                        )
                    )
            else:
                to_create.append(
                    AssessmentScore(
                        school=school,
                        assessment=assessment,
                        student_id=st_id,
                        score=payload["score"],
                        descriptive_grade=payload["descriptive_grade"],
                        is_absent=payload["is_absent"],
                        note=payload["note"],
                        recorded_by=user,
                    )
                )

        if to_delete_ids:
            AssessmentScore.objects.filter(id__in=to_delete_ids).delete()

        if to_create:
            created_scores = AssessmentScore.objects.bulk_create(to_create)
            for new_sc in created_scores:
                audit_logs_to_create.append(
                    AuditLog(
                        school=school,
                        actor=user,
                        action=AuditLog.Action.CREATE,
                        target_model="AssessmentScore",
                        target_id=str(new_sc.id),
                        changes={
                            "assessment_id": {"old": None, "new": assessment.id},
                            "student_id": {"old": None, "new": new_sc.student_id},
                            "score": {
                                "old": None,
                                "new": str(new_sc.score)
                                if new_sc.score is not None
                                else None,
                            },
                            "descriptive_grade": {
                                "old": None,
                                "new": new_sc.descriptive_grade,
                            },
                            "is_absent": {"old": None, "new": new_sc.is_absent},
                            "note": {"old": None, "new": new_sc.note},
                        },
                        ip_address=ip_address,
                    )
                )

        if to_update:
            AssessmentScore.objects.bulk_update(
                to_update,
                [
                    "score",
                    "descriptive_grade",
                    "is_absent",
                    "note",
                    "recorded_by",
                    "updated_at",
                ],
            )

        if audit_logs_to_create:
            AuditLog.objects.bulk_create(audit_logs_to_create)

        # در صورت درخواست هم‌زمان تغییر وضعیت انتشار برای اولیا
        if is_published_to_parents is not None:
            old_pub = assessment.is_published_to_parents
            assessment.is_published_to_parents = is_published_to_parents
            assessment.published_at = now if is_published_to_parents else None
            assessment.updated_by = user
            assessment.save(
                update_fields=[
                    "is_published_to_parents",
                    "published_at",
                    "updated_by",
                    "updated_at",
                ]
            )
            if old_pub != is_published_to_parents:
                AuditLog.objects.create(
                    school=school,
                    actor=user,
                    action=AuditLog.Action.UPDATE,
                    target_model="Assessment",
                    target_id=str(assessment.id),
                    changes={
                        "is_published_to_parents": {
                            "old": old_pub,
                            "new": is_published_to_parents,
                        }
                    },
                    ip_address=ip_address,
                )

        if assessment.is_published_to_parents and notify_parents:
            notified_count = _dispatch_assessment_notifications(
                school=school,
                assessment=assessment,
                channels=channels or [NotificationChannel.IN_APP, NotificationChannel.PUSH],
            )

    return {
        "assessment_id": assessment.id,
        "created_count": len(to_create),
        "updated_count": len(to_update),
        "deleted_count": len(to_delete_ids),
        "is_published_to_parents": assessment.is_published_to_parents,
        "notified_parents_count": notified_count,
    }