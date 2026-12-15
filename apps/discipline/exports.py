from collections import OrderedDict

from apps.core.excel_utils import (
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


def generate_discipline_export_workbook(
    records,
    *,
    students_roster=None,
) -> bytes:
    """
    تولید فایل اکسل دو شیتی از پرونده‌های انضباطی و تشویقی:
    - شیت ۱: جمع‌بندی وضعیت هر دانش‌آموز (تذکر، تشویقی، جمع تأثیر نمره و نمره پیشنهادی از ۲۰)
    - شیت ۲: ریز تمام موارد انضباطی و تشویقی به ترتیب تاریخ شمسی
    """
    records_list = list(records)
    wb, ws_summary = create_rtl_workbook("جمع‌بندی انضباطی")

    # آماده‌سازی نقشه جمع‌بندی (در صورت ارسال لیست دانش‌آموزان کلاس، حتی دانش‌آموزان بدون مورد هم می‌آیند)
    summary_map: OrderedDict[int, dict] = OrderedDict()

    if students_roster:
        for item in students_roster:
            st = item["student"]
            summary_map[st.id] = {
                "full_name": st.full_name or f"{st.first_name} {st.last_name}".strip(),
                "father_name": st.father_name or "",
                "national_code": st.national_code,
                "classroom_name": item.get("classroom_name") or "—",
                "warnings_count": 0,
                "merits_count": 0,
                "total_count": 0,
                "score_impact_sum": 0,
            }

    for rec in records_list:
        st = rec.student
        if st.id not in summary_map:
            summary_map[st.id] = {
                "full_name": st.full_name or f"{st.first_name} {st.last_name}".strip(),
                "father_name": st.father_name or "",
                "national_code": st.national_code,
                "classroom_name": rec.classroom.name if rec.classroom else "—",
                "warnings_count": 0,
                "merits_count": 0,
                "total_count": 0,
                "score_impact_sum": 0,
            }
        entry = summary_map[st.id]
        entry["total_count"] += 1
        if rec.category == DisciplinaryRecord.Category.MERIT:
            entry["merits_count"] += 1
        else:
            entry["warnings_count"] += 1
        entry["score_impact_sum"] += rec.score_impact or 0

    # شیت ۱: جمع‌بندی
    ws_summary.append(
        [
            "ردیف",
            "نام و نام خانوادگی",
            "نام پدر",
            "کد ملی",
            "کلاس",
            "تعداد تذکر",
            "تعداد تشویقی",
            "کل موارد",
            "جمع تأثیر نمره",
            "نمره انضباطی پیشنهادی (از ۲۰)",
        ]
    )

    for idx, entry in enumerate(summary_map.values(), start=1):
        suggested = calculate_suggested_discipline_score(entry["score_impact_sum"])
        ws_summary.append(
            [
                idx,
                sanitize_excel_value(entry["full_name"]),
                sanitize_excel_value(entry["father_name"]),
                str(entry["national_code"]),
                sanitize_excel_value(entry["classroom_name"]),
                entry["warnings_count"],
                entry["merits_count"],
                entry["total_count"],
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

    # شیت ۲: ریز موارد
    ws_details = add_rtl_sheet(wb, "ریز موارد انضباطی")
    ws_details.append(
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
            "آخرین ویرایش‌کننده",
        ]
    )

    for idx, rec in enumerate(records_list, start=1):
        st = rec.student
        full_name = st.full_name or f"{st.first_name} {st.last_name}".strip()
        ws_details.append(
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
                sanitize_excel_value(format_user_display(rec.updated_by)),
            ]
        )

    style_table_sheet(
        ws_details,
        header_row=1,
        text_columns={5},
        right_aligned_columns={3, 4, 6, 7, 9, 10, 11},
    )

    return workbook_to_bytes(wb)