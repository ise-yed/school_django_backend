from apps.assessments.models import Assessment, AssessmentScore
from apps.core.excel_utils import (
    BOLD_FONT,
    CELL_BORDER,
    CENTER_ALIGN,
    RIGHT_ALIGN,
    SUBHEADER_FILL,
    TITLE_FONT,
    add_rtl_sheet,
    create_rtl_workbook,
    format_jalali_date,
    format_user_display,
    sanitize_excel_value,
    style_table_sheet,
    workbook_to_bytes,
)
from apps.students.models import Enrollment


def generate_assessment_export_workbook(*, school, assessment: Assessment) -> bytes:
    """
    تولید فایل اکسل دو شیتی از یک ارزشیابی:
    - شیت ۱: مشخصات ارزشیابی و آمار خلاصه (میانگین، بیشترین، کمترین، تعداد غایب)
    - شیت ۲: جدول ریزنمرات کل دانش‌آموزان کلاس
    """
    enrollments = list(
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
        for sc in AssessmentScore.objects.for_school(school)
        .filter(assessment=assessment)
        .select_related("recorded_by")
    }

    numeric_values = [
        float(sc.score)
        for sc in scores_map.values()
        if not sc.is_absent and sc.score is not None
    ]
    absent_count = sum(1 for sc in scores_map.values() if sc.is_absent)
    graded_count = len(scores_map)

    avg_str = (
        f"{sum(numeric_values) / len(numeric_values):.2f}"
        if numeric_values
        else "—"
    )
    max_str = f"{max(numeric_values):g}" if numeric_values else "—"
    min_str = f"{min(numeric_values):g}" if numeric_values else "—"

    # شیت ۱: خلاصه ارزشیابی
    wb, ws_info = create_rtl_workbook("خلاصه ارزشیابی")
    ws_info.append(["گزارش ارزشیابی و نمرات", sanitize_excel_value(assessment.title)])
    ws_info["A1"].font = TITLE_FONT
    ws_info["B1"].font = TITLE_FONT
    ws_info["A1"].fill = SUBHEADER_FILL
    ws_info["B1"].fill = SUBHEADER_FILL

    info_rows = [
        ("عنوان ارزشیابی", sanitize_excel_value(assessment.title)),
        ("نام درس", sanitize_excel_value(assessment.subject_name)),
        ("کلاس", sanitize_excel_value(assessment.classroom.name)),
        ("نوع ارزشیابی", sanitize_excel_value(assessment.get_assessment_type_display())),
        ("تاریخ برگزاری (شمسی)", format_jalali_date(assessment.date)),
        ("نوع نمره‌دهی", sanitize_excel_value(assessment.get_grading_type_display())),
        (
            "سقف نمره",
            float(assessment.max_score)
            if assessment.grading_type == Assessment.GradingType.NUMERIC
            else "—",
        ),
        (
            "وضعیت نمایش به اولیا",
            "منتشرشده برای اولیا" if assessment.is_published_to_parents else "خصوصی (پیش‌نویس)",
        ),
        ("ایجادکننده", sanitize_excel_value(format_user_display(assessment.created_by))),
        ("تعداد کل دانش‌آموزان کلاس", len(enrollments)),
        ("تعداد ثبت‌شده", graded_count),
        ("تعداد غایب در امتحان", absent_count),
        ("میانگین نمرات", avg_str),
        ("بیشترین نمره", max_str),
        ("کمترین نمره", min_str),
    ]

    for row_idx, (label, val) in enumerate(info_rows, start=3):
        c1 = ws_info.cell(row=row_idx, column=1, value=label)
        c2 = ws_info.cell(row=row_idx, column=2, value=val)
        c1.font = BOLD_FONT
        c1.alignment = RIGHT_ALIGN
        c1.border = CELL_BORDER
        c2.alignment = CENTER_ALIGN
        c2.border = CELL_BORDER

    ws_info.column_dimensions["A"].width = 28
    ws_info.column_dimensions["B"].width = 34

    # شیت ۲: ریزنمرات دانش‌آموزان
    ws_scores = add_rtl_sheet(wb, "ریزنمرات کلاس")
    ws_scores.append(
        [
            "ردیف",
            "نام و نام خانوادگی",
            "نام پدر",
            "کد ملی",
            "وضعیت حضور در امتحان",
            "نمره / نتیجه",
            "توضیحات معلم",
        ]
    )

    for idx, enr in enumerate(enrollments, start=1):
        st = enr.student
        full_name = st.full_name or f"{st.first_name} {st.last_name}".strip()
        sc = scores_map.get(st.id)

        if sc is None:
            exam_status = "ثبت‌نشده"
            result_val = "—"
            note_val = ""
        elif sc.is_absent:
            exam_status = "غایب"
            result_val = "غایب"
            note_val = sc.note or ""
        else:
            exam_status = "حاضر"
            if assessment.grading_type == Assessment.GradingType.NUMERIC:
                result_val = float(sc.score) if sc.score is not None else "—"
            else:
                result_val = sc.get_descriptive_grade_display() or "—"
            note_val = sc.note or ""

        ws_scores.append(
            [
                idx,
                sanitize_excel_value(full_name),
                sanitize_excel_value(st.father_name or ""),
                str(st.national_code),
                exam_status,
                sanitize_excel_value(result_val),
                sanitize_excel_value(note_val),
            ]
        )

    style_table_sheet(
        ws_scores,
        header_row=1,
        text_columns={4},
        right_aligned_columns={2, 3, 7},
    )

    return workbook_to_bytes(wb)