import django_filters
from rest_framework.exceptions import ValidationError

from apps.core.fields import JalaliDateField
from apps.discipline.models import DisciplinaryRecord


class DisciplinaryRecordFilter(django_filters.FilterSet):
    classroom = django_filters.NumberFilter(field_name="classroom_id")
    student = django_filters.NumberFilter(field_name="student_id")
    category = django_filters.CharFilter()
    date = django_filters.CharFilter(method="filter_date")
    date_from = django_filters.CharFilter(method="filter_date_from")
    date_to = django_filters.CharFilter(method="filter_date_to")

    class Meta:
        model = DisciplinaryRecord
        fields = ["classroom", "student", "category", "date", "date_from", "date_to"]

    def _parse_date(self, value, field_name):
        try:
            return JalaliDateField().to_internal_value(value)
        except Exception:
            raise ValidationError(
                {field_name: "فرمت تاریخ نامعتبر است (مثال: ۱۴۰۴-۰۷-۱۵)."}
            )

    def filter_date(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(date=self._parse_date(value, "date"))

    def filter_date_from(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(date__gte=self._parse_date(value, "date_from"))

    def filter_date_to(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(date__lte=self._parse_date(value, "date_to"))