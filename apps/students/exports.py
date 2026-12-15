from collections import OrderedDict

from apps.attendance.models import AttendanceRecord
from apps.core.excel_utils import (
    BOLD_FONT,
    CELL_BORDER,
    CENTER_ALIGN,
    RIGHT_ALIGN,
    SUBHEADER_FILL,
    TITLE_FONT,
    add_rtl_sheet,
    calculate_suggested_discipline_score,
    create_rtl_workbook,
    format_jalali_date,
    format_user_display,
    sanitize_excel_value,
    style_table_sheet,
    workbook_to_bytes,
)
from apps.discipline.models import DisciplinaryRecord


def _session_label(session_number: int) -> str:
    return "روزانه" if session_number == 0 else f"زنگ {session_number}"


def _student_classroom_label(student) -> tuple[str, str]:
    enrollments = getattr(student, "prefetched_enrollments", None)
    enr = enrollments[0] if enrollments else None
    if enr is None:
        enr = (
            student.enrollments.filter(is_active=True)
            .select_related("classroom", "classroom__grade")
            .order_by("-academic_year__is_current", "-id")
            .first()
        )
    if not enr:
        return "—", "—"
    return enr.classroom.name, enr.classroom.grade.title


def generate_student_activity_workbook(
    *,
    student,
    attendance_records,
    discipline_records,
    date_from=None,
    date_to=None,
) -> bytes:
    """
    گزارش نوع ۲: کارنامه جامع فعالیت یک دانش‌آموز (۳ شیت):
    - شیت ۱: مشخصات دانش‌آموز و خلاصه آماری
    - شیت ۲: ریز پرونده انضباطی و تشویقی
    - شیت ۳: ریز کل سوابق حضور و غیاب
    """
    att_list = list(attendance_records)
    disc_list = list(discipline_records)
    classroom_name, grade_title = _student_classroom_label(student)
    full_name = student.full_name or f"{student.first_name} {student.last_name}".strip()

    present_cnt = sum(1 for a in att_list if a.status == AttendanceRecord.Status.PRESENT)
    late_cnt = sum(1 for a in att_list if a.status == AttendanceRecord.Status.LATE)
    excused_cnt = sum(
        1 for a in att_list if a.status == AttendanceRecord.Status.EXCUSED_ABSENCE
    )
    unexcused_cnt = sum(
        1 for a in att_list if a.status == AttendanceRecord.Status.UNEXCUSED_ABSENCE
    )

    merits_cnt = sum(
        1 for d in disc_list if d.category == DisciplinaryRecord.Category.MERIT
    )
    warnings_cnt = len(disc_list) - merits_cnt
    score_sum = sum((d.score_impact or 0) for d in disc_list)
    suggested_score = calculate_suggested_discipline_score(score_sum)

    range_label = "کل بازه زمانی"
    if date_from or date_to:
        f_str = format_jalali_date(date_from) if date_from else "ابتدا"
        t_str = format_jalali_date(date_to) if date_to else "امروز"
        range_label = f"از {f_str} تا {t_str}"

    # شیت ۱: مشخصات و خلاصه آماری
    wb, ws_overview = create_rtl_workbook("خلاصه کارنامه فعالیت")
    ws_overview.append(["کارنامه جامع فعالیت‌های دانش‌آموز", sanitize_excel_value(full_name)])
    ws_overview.merge_cells("B1:D1")
    ws_overview["A1"].font = TITLE_FONT
    ws_overview["B1"].font = TITLE_FONT
    ws_overview["A1"].fill = SUBHEADER_FILL
    ws_overview["B1"].fill = SUBHEADER_FILL

    info_rows = [
        ("نام و نام خانوادگی", sanitize_excel_value(full_name)),
        ("نام پدر", sanitize_excel_value(student.father_name or "—")),
        ("کد ملی", str(student.national_code)),
        ("کد دانش‌آموزی", str(student.student_code or "—")),
        ("پایه و کلاس", sanitize_excel_value(f"{grade_title} - {classroom_name}")),
        ("بازه گزارش", range_label),
        ("", ""),
        ("تعداد حضور (حاضر)", present_cnt),
        ("تعداد تأخیر", late_cnt),
        ("غیبت موجه", excused_cnt),
        ("غیبت غیرموجه", unexcused_cnt),
        ("مجموع رکوردهای حضور و غیاب", len(att_list)),
        ("تعداد تذکر انضباطی", warnings_cnt),
        ("تعداد مورد تشویقی", merits_cnt),
        ("جمع تأثیر نمره انضباطی", score_sum),
        ("نمره انضباطی پیشنهادی (از ۲۰)", suggested_score),
    ]

    for row_idx, (label, val) in enumerate(info_rows, start=3):
        c1 = ws_overview.cell(row=row_idx, column=1, value=label)
        c2 = ws_overview.cell(row=row_idx, column=2, value=val)
        if label:
            c1.font = BOLD_FONT
            c1.alignment = RIGHT_ALIGN
            c1.border = CELL_BORDER
            c2.alignment = CENTER_ALIGN
            c2.border = CELL_BORDER
            if label in ("کد ملی", "کد دانش‌آموزی"):
                c2.number_format = "@"

    ws_overview.column_dimensions["A"].width = 30
    ws_overview.column_dimensions["B"].width = 32

    # شیت ۲: ریز پرونده انضباطی و تشویقی
    ws_disc = add_rtl_sheet(wb, "پرونده انضباطی و تشویقی")
    ws_disc.append(
        [
            "ردیف",
            "تاریخ (شمسی)",
            "کلاس",
            "دسته‌بندی",
            "تأثیر نمره",
            "شرح مورد",
            "ثبت‌کننده",
        ]
    )
    for idx, rec in enumerate(disc_list, start=1):
        ws_disc.append(
            [
                idx,
                format_jalali_date(rec.date),
                sanitize_excel_value(rec.classroom.name if rec.classroom else "—"),
                sanitize_excel_value(rec.get_category_display()),
                rec.score_impact,
                sanitize_excel_value(rec.description),
                sanitize_excel_value(format_user_display(rec.created_by)),
            ]
        )
    style_table_sheet(
        ws_disc,
        header_row=1,
        right_aligned_columns={3, 4, 6, 7},
    )

    # شیت ۳: ریز سوابق حضور و غیاب
    ws_att = add_rtl_sheet(wb, "سوابق حضور و غیاب")
    ws_att.append(
        [
            "ردیف",
            "تاریخ (شمسی)",
            "کلاس",
            "زنگ",
            "وضعیت حضور",
            "توضیحات",
            "ثبت‌کننده",
        ]
    )
    for idx, rec in enumerate(att_list, start=1):
        ws_att.append(
            [
                idx,
                format_jalali_date(rec.date),
                sanitize_excel_value(rec.classroom.name if rec.classroom else "—"),
                _session_label(rec.session_number),
                sanitize_excel_value(rec.get_status_display()),
                sanitize_excel_value(rec.note or ""),
                sanitize_excel_value(format_user_display(rec.recorded_by)),
            ]
        )
    style_table_sheet(
        ws_att,
        header_row=1,
        right_aligned_columns={3, 5, 6, 7},
    )

    return workbook_to_bytes(wb)


def generate_class_activity_workbook(
    *,
    students,
    attendance_records,
    discipline_records,
    include_present_in_details: bool = False,
) -> bytes:
    """
    گزارش نوع ۳: گزارش جامع فعالیت‌های کلاس (یا کل مدرسه) در ۳ شیت:
    - شیت ۱: جدول جامع دانش‌آموزان (آمار حضور/غیبت/تأخیر + انضباطی و نمره پیشنهادی)
    - شیت ۲: ریز موارد انضباطی و تشویقی
    - شیت ۳: ریز غیبت‌ها و تأخیرها (یا کل حضور و غیاب در صورت include_present_in_details=True)
    """
    students_list = list(students)
    att_list = list(attendance_records)
    disc_list = list(discipline_records)

    summary_map: OrderedDict[int, dict] = OrderedDict()
    for st in students_list:
        cls_name, _ = _student_classroom_label(st)
        summary_map[st.id] = {
            "full_name": st.full_name or f"{st.first_name} {st.last_name}".strip(),
            "father_name": st.father_name or "",
            "national_code": st.national_code,
            "classroom_name": cls_name,
            "present": 0,
            "late": 0,
            "excused": 0,
            "unexcused": 0,
            "warnings": 0,
            "merits": 0,
            "score_impact_sum": 0,
        }

    for rec in att_list:
        entry = summary_map.get(rec.student_id)
        if not entry:
            continue
        if rec.status == AttendanceRecord.Status.PRESENT:
            entry["present"] += 1
        elif rec.status == AttendanceRecord.Status.LATE:
            entry["late"] += 1
        elif rec.status == AttendanceRecord.Status.EXCUSED_ABSENCE:
            entry["excused"] += 1
        elif rec.status == AttendanceRecord.Status.UNEXCUSED_ABSENCE:
            entry["unexcused"] += 1

    for rec in disc_list:
        entry = summary_map.get(rec.student_id)
        if not entry:
            continue
        if rec.category == DisciplinaryRecord.Category.MERIT:
            entry["merits"] += 1
        else:
            entry["warnings"] += 1
        entry["score_impact_sum"] += rec.score_impact or 0

    # شیت ۱: جدول جامع کلاس
    wb, ws_summary = create_rtl_workbook("جدول جامع فعالیت‌ها")
    ws_summary.append(
        [
            "ردیف",
            "نام و نام خانوادگی",
            "نام پدر",
            "کد ملی",
            "کلاس",
            "حاضر",
            "تأخیر",
            "غیبت موجه",
            "غیبت غیرموجه",
            "کل جلسات",
            "تذکر انضباطی",
            "تشویقی",
            "جمع تأثیر نمره",
            "نمره انضباطی پیشنهادی (از ۲۰)",
        ]
    )

    for idx, entry in enumerate(summary_map.values(), start=1):
        total_sessions = (
            entry["present"] + entry["late"] + entry["excused"] + entry["unexcused"]
        )
        suggested = calculate_suggested_discipline_score(entry["score_impact_sum"])
        ws_summary.append(
            [
                idx,
                sanitize_excel_value(entry["full_name"]),
                sanitize_excel_value(entry["father_name"]),
                str(entry["national_code"]),
                sanitize_excel_value(entry["classroom_name"]),
                entry["present"],
                entry["late"],
                entry["excused"],
                entry["unexcused"],
                total_sessions,
                entry["warnings"],
                entry["merits"],
                entry["score_impact_sum"],
                suggested,
            ]
        )

    style_table_sheet(
        ws_summary,
        header_row=1,
        text_columns={4},
        right_aligned_columns={2, 3, 5},
    )

    # شیت ۲: ریز انضباطی
    ws_disc = add_rtl_sheet(wb, "ریز انضباطی و تشویقی")
    ws_disc.append(
        [
            "ردیف",
            "تاریخ (شمسی)",
            "نام و نام خانوادگی",
            "نام پدر",
            "کد ملی",
            "کلاس",
            "دسته‌بندی",
            "تأثیر نمره",
            "شرح مورد",
            "ثبت‌کننده",
        ]
    )
    for idx, rec in enumerate(disc_list, start=1):
        st = rec.student
        full_name = st.full_name or f"{st.first_name} {st.last_name}".strip()
        ws_disc.append(
            [
                idx,
                format_jalali_date(rec.date),
                sanitize_excel_value(full_name),
                sanitize_excel_value(st.father_name),
                str(st.national_code),
                sanitize_excel_value(rec.classroom.name if rec.classroom else "—"),
                sanitize_excel_value(rec.get_category_display()),
                rec.score_impact,
                sanitize_excel_value(rec.description),
                sanitize_excel_value(format_user_display(rec.created_by)),
            ]
        )
    style_table_sheet(
        ws_disc,
        header_row=1,
        text_columns={5},
        right_aligned_columns={3, 4, 6, 7, 9, 10},
    )

    # شیت ۳: ریز غیبت‌ها و تأخیرها (یا کل حضور و غیاب)
    detail_att_list = (
        att_list
        if include_present_in_details
        else [a for a in att_list if a.status != AttendanceRecord.Status.PRESENT]
    )
    sheet_title = (
        "ریز حضور و غیاب" if include_present_in_details else "ریز غیبت‌ها و تأخیرها"
    )
    ws_att = add_rtl_sheet(wb, sheet_title)
    ws_att.append(
        [
            "ردیف",
            "تاریخ (شمسی)",
            "نام و نام خانوادگی",
            "نام پدر",
            "کد ملی",
            "کلاس",
            "زنگ",
            "وضعیت",
            "توضیحات",
            "ثبت‌کننده",
        ]
    )
    for idx, rec in enumerate(detail_att_list, start=1):
        st = rec.student
        full_name = st.full_name or f"{st.first_name} {st.last_name}".strip()
        ws_att.append(
            [
                idx,
                format_jalali_date(rec.date),
                sanitize_excel_value(full_name),
                sanitize_excel_value(st.father_name),
                str(st.national_code),
                sanitize_excel_value(rec.classroom.name if rec.classroom else "—"),
                _session_label(rec.session_number),
                sanitize_excel_value(rec.get_status_display()),
                sanitize_excel_value(rec.note or ""),
                sanitize_excel_value(format_user_display(rec.recorded_by)),
            ]
        )
    style_table_sheet(
        ws_att,
        header_row=1,
        text_columns={5},
        right_aligned_columns={3, 4, 6, 8, 9, 10},
    )

    return workbook_to_bytes(wb)