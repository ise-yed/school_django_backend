import django_filters
from rest_framework.exceptions import ValidationError

from apps.assessments.models import Assessment, AssessmentScore
from apps.core.fields import JalaliDateField


def _parse_jalali_date(value: str, field_name: str):
    try:
        return JalaliDateField().to_internal_value(value)
    except Exception:
        raise ValidationError(
            {field_name: "فرمت تاریخ نامعتبر است (مثال: ۱۴۰۴-۰۷-۱۵)."}
        )


class AssessmentFilter(django_filters.FilterSet):
    classroom = django_filters.NumberFilter(field_name="classroom_id")
    subject_name = django_filters.CharFilter(lookup_expr="icontains")
    assessment_type = django_filters.CharFilter()
    grading_type = django_filters.CharFilter()
    is_published_to_parents = django_filters.BooleanFilter()
    date = django_filters.CharFilter(method="filter_date")
    date_from = django_filters.CharFilter(method="filter_date_from")
    date_to = django_filters.CharFilter(method="filter_date_to")

    class Meta:
        model = Assessment
        fields = [
            "classroom",
            "subject_name",
            "assessment_type",
            "grading_type",
            "is_published_to_parents",
            "date",
            "date_from",
            "date_to",
        ]

    def filter_date(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(date=_parse_jalali_date(value, "date"))

    def filter_date_from(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(date__gte=_parse_jalali_date(value, "date_from"))

    def filter_date_to(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(date__lte=_parse_jalali_date(value, "date_to"))


class AssessmentScoreFilter(django_filters.FilterSet):
    assessment = django_filters.NumberFilter(field_name="assessment_id")
    student = django_filters.NumberFilter(field_name="student_id")
    classroom = django_filters.NumberFilter(field_name="assessment__classroom_id")
    subject_name = django_filters.CharFilter(
        field_name="assessment__subject_name", lookup_expr="icontains"
    )
    assessment_type = django_filters.CharFilter(
        field_name="assessment__assessment_type"
    )
    date_from = django_filters.CharFilter(method="filter_date_from")
    date_to = django_filters.CharFilter(method="filter_date_to")

    class Meta:
        model = AssessmentScore
        fields = [
            "assessment",
            "student",
            "classroom",
            "subject_name",
            "assessment_type",
            "date_from",
            "date_to",
        ]

    def filter_date_from(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            assessment__date__gte=_parse_jalali_date(value, "date_from")
        )

    def filter_date_to(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            assessment__date__lte=_parse_jalali_date(value, "date_to")
        )