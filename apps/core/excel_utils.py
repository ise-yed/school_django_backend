import datetime
import io

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from rest_framework.exceptions import ValidationError

from apps.core.fields import JalaliDateField

HEADER_FILL = PatternFill(start_color="00666F", end_color="00666F", fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="E0F5F6", end_color="E0F5F6", fill_type="solid")
ZEBRA_FILL = PatternFill(start_color="F7FAFA", end_color="F7FAFA", fill_type="solid")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
TITLE_FONT = Font(bold=True, color="0F1C2C", size=12)
BOLD_FONT = Font(bold=True, color="0F1C2C", size=10)
NORMAL_FONT = Font(color="0F1C2C", size=10)

THIN_BORDER_SIDE = Side(style="thin", color="D6E0E4")
CELL_BORDER = Border(
    left=THIN_BORDER_SIDE,
    right=THIN_BORDER_SIDE,
    top=THIN_BORDER_SIDE,
    bottom=THIN_BORDER_SIDE,
)

CENTER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)
RIGHT_ALIGN = Alignment(horizontal="right", vertical="center", wrap_text=True)

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_excel_value(value):
    """جلوگیری از Formula Injection در سلول‌های متنی اکسل بدون دستکاری اعداد."""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


def format_jalali_date(value: datetime.date | datetime.datetime | None) -> str:
    if not value:
        return ""
    return JalaliDateField().to_representation(value) or ""


def parse_optional_jalali_date(raw_value: str | None, field_name: str) -> datetime.date | None:
    if raw_value is None or not str(raw_value).strip():
        return None
    try:
        return JalaliDateField().to_internal_value(str(raw_value).strip())
    except Exception:
        raise ValidationError(
            {field_name: "فرمت تاریخ شمسی نامعتبر است (مثال: ۱۴۰۴-۰۷-۱۵)."}
        )


def calculate_suggested_discipline_score(total_score_impact: int, base_score: int = 20) -> int:
    return max(0, min(20, base_score + total_score_impact))


def format_user_display(user) -> str:
    if not user:
        return "—"
    full = f"{user.first_name} {user.last_name}".strip()
    return full or user.username or str(user.id)


def create_rtl_workbook(first_sheet_title: str) -> tuple[openpyxl.Workbook, any]:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = first_sheet_title[:31]
    ws.sheet_view.rightToLeft = True
    return wb, ws


def add_rtl_sheet(wb: openpyxl.Workbook, title: str):
    ws = wb.create_sheet(title=title[:31])
    ws.sheet_view.rightToLeft = True
    return ws


def style_table_sheet(
    ws,
    *,
    header_row: int = 1,
    text_columns: set[int] | None = None,
    right_aligned_columns: set[int] | None = None,
) -> None:
    text_columns = text_columns or set()
    right_aligned_columns = right_aligned_columns or set()
    max_col = ws.max_column
    max_row = ws.max_row

    # استایل هدر
    ws.row_dimensions[header_row].height = 26
    for col_idx in range(1, max_col + 1):
        cell = ws.cell(row=header_row, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = CENTER_ALIGN
        cell.border = CELL_BORDER

    # استایل ردیف‌های داده
    for row_idx in range(header_row + 1, max_row + 1):
        is_zebra = (row_idx - header_row) % 2 == 0
        for col_idx in range(1, max_col + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = NORMAL_FONT
            cell.border = CELL_BORDER
            cell.alignment = (
                RIGHT_ALIGN if col_idx in right_aligned_columns else CENTER_ALIGN
            )
            if is_zebra:
                cell.fill = ZEBRA_FILL
            if col_idx in text_columns:
                cell.number_format = "@"

    # تنظیم خودکار عرض ستون‌ها
    for col_idx in range(1, max_col + 1):
        col_letter = get_column_letter(col_idx)
        max_len = 0
        for row_idx in range(header_row, max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                length = len(str(val))
                if length > max_len:
                    max_len = length
        ws.column_dimensions[col_letter].width = max(12, min(max_len + 6, 45))

    ws.freeze_panes = f"A{header_row + 1}"


def workbook_to_bytes(wb: openpyxl.Workbook) -> bytes:
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()