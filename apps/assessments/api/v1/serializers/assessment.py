from decimal import Decimal

from rest_framework import serializers

from apps.assessments.models import Assessment, AssessmentScore
from apps.core.fields import JalaliDateField, SchoolScopedPrimaryKeyRelatedField
from apps.core.normalizers import normalize_persian_text
from apps.notifications.enums import NotificationChannel
from apps.schools.models import Classroom


class AssessmentSerializer(serializers.ModelSerializer):
    date = JalaliDateField()
    classroom = SchoolScopedPrimaryKeyRelatedField(
        queryset=Classroom.objects.all(),
    )
    classroom_name = serializers.CharField(source="classroom.name", read_only=True)
    grade_title = serializers.CharField(source="classroom.grade.title", read_only=True)
    assessment_type_display = serializers.CharField(
        source="get_assessment_type_display", read_only=True
    )
    grading_type_display = serializers.CharField(
        source="get_grading_type_display", read_only=True
    )
    created_by_name = serializers.SerializerMethodField()
    updated_by_name = serializers.SerializerMethodField()
    graded_count = serializers.SerializerMethodField()
    absent_count = serializers.SerializerMethodField()
    total_students_count = serializers.SerializerMethodField()
    average_score = serializers.SerializerMethodField()

    class Meta:
        model = Assessment
        fields = [
            "id",
            "classroom",
            "classroom_name",
            "grade_title",
            "subject_name",
            "title",
            "assessment_type",
            "assessment_type_display",
            "date",
            "grading_type",
            "grading_type_display",
            "max_score",
            "description",
            "is_published_to_parents",
            "published_at",
            "graded_count",
            "absent_count",
            "total_students_count",
            "average_score",
            "created_by",
            "created_by_name",
            "updated_by",
            "updated_by_name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "published_at",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]

    def _user_display(self, user) -> str | None:
        if not user:
            return None
        full = f"{user.first_name} {user.last_name}".strip()
        return full or user.username or str(user.id)

    def get_created_by_name(self, obj) -> str | None:
        return self._user_display(obj.created_by)

    def get_updated_by_name(self, obj) -> str | None:
        return self._user_display(obj.updated_by)

    def get_graded_count(self, obj) -> int:
        annotated = getattr(obj, "annotated_graded_count", None)
        if annotated is not None:
            return int(annotated)
        return obj.scores.count()

    def get_absent_count(self, obj) -> int:
        annotated = getattr(obj, "annotated_absent_count", None)
        if annotated is not None:
            return int(annotated)
        return obj.scores.filter(is_absent=True).count()

    def get_total_students_count(self, obj) -> int:
        annotated = getattr(obj, "annotated_total_students_count", None)
        if annotated is not None:
            return int(annotated)
        return obj.classroom.enrollments.filter(
            is_active=True, student__is_active=True
        ).count()

    def get_average_score(self, obj) -> float | None:
        if obj.grading_type != Assessment.GradingType.NUMERIC:
            return None
        annotated = getattr(obj, "annotated_average_score", None)
        if annotated is not None:
            return round(float(annotated), 2)
        vals = list(
            obj.scores.filter(is_absent=False, score__isnull=False).values_list(
                "score", flat=True
            )
        )
        if not vals:
            return None
        return round(float(sum(vals) / len(vals)), 2)

    def validate_subject_name(self, value):
        cleaned = normalize_persian_text(value)
        if not cleaned:
            raise serializers.ValidationError("نام درس الزامی است.")
        return cleaned

    def validate_title(self, value):
        cleaned = normalize_persian_text(value)
        if not cleaned:
            raise serializers.ValidationError("عنوان ارزشیابی الزامی است.")
        return cleaned

    def validate_description(self, value):
        return normalize_persian_text(value or "")

    def validate(self, attrs):
        request = self.context.get("request")
        school = getattr(request.user, "school", None) if request else None

        classroom = attrs.get("classroom", getattr(self.instance, "classroom", None))
        if school and classroom and classroom.school_id != school.id:
            raise serializers.ValidationError(
                {"classroom": "کلاس انتخاب‌شده متعلق به مدرسه‌ی شما نیست."}
            )

        grading_type = attrs.get(
            "grading_type",
            getattr(self.instance, "grading_type", Assessment.GradingType.NUMERIC),
        )
        max_score = attrs.get(
            "max_score",
            getattr(self.instance, "max_score", Decimal("20.00")),
        )
        if grading_type == Assessment.GradingType.NUMERIC and (
            max_score is None or max_score <= Decimal("0")
        ):
            raise serializers.ValidationError(
                {"max_score": "سقف نمره برای ارزشیابی عددی باید بزرگ‌تر از صفر باشد."}
            )

        return attrs


class BulkAssessmentScoreItemSerializer(serializers.Serializer):
    student_id = serializers.IntegerField()
    score = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, allow_null=True
    )
    descriptive_grade = serializers.ChoiceField(
        choices=AssessmentScore.DescriptiveGrade.choices,
        required=False,
        allow_blank=True,
        allow_null=True,
        default="",
    )
    is_absent = serializers.BooleanField(default=False)
    note = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    clear = serializers.BooleanField(default=False)


class BulkAssessmentScoreSubmitSerializer(serializers.Serializer):
    scores = BulkAssessmentScoreItemSerializer(many=True, allow_empty=False)
    is_published_to_parents = serializers.BooleanField(required=False)
    notify_parents = serializers.BooleanField(default=False)
    channels = serializers.ListField(
        child=serializers.ChoiceField(choices=NotificationChannel.choices),
        required=False,
        default=[NotificationChannel.IN_APP, NotificationChannel.PUSH],
    )


class PublishAssessmentSerializer(serializers.Serializer):
    is_published_to_parents = serializers.BooleanField()
    notify_parents = serializers.BooleanField(default=False)
    channels = serializers.ListField(
        child=serializers.ChoiceField(choices=NotificationChannel.choices),
        required=False,
        default=[NotificationChannel.IN_APP, NotificationChannel.PUSH],
    )


class AssessmentScoreSerializer(serializers.ModelSerializer):
    student_full_name = serializers.SerializerMethodField()
    father_name = serializers.CharField(source="student.father_name", read_only=True)
    national_code = serializers.CharField(source="student.national_code", read_only=True)
    assessment_title = serializers.CharField(source="assessment.title", read_only=True)
    subject_name = serializers.CharField(source="assessment.subject_name", read_only=True)
    assessment_type = serializers.CharField(
        source="assessment.assessment_type", read_only=True
    )
    assessment_type_display = serializers.CharField(
        source="assessment.get_assessment_type_display", read_only=True
    )
    assessment_date = JalaliDateField(source="assessment.date", read_only=True)
    grading_type = serializers.CharField(source="assessment.grading_type", read_only=True)
    max_score = serializers.DecimalField(
        source="assessment.max_score",
        max_digits=6,
        decimal_places=2,
        read_only=True,
    )
    classroom = serializers.IntegerField(source="assessment.classroom_id", read_only=True)
    classroom_name = serializers.CharField(
        source="assessment.classroom.name", read_only=True
    )
    is_published_to_parents = serializers.BooleanField(
        source="assessment.is_published_to_parents", read_only=True
    )
    descriptive_grade_display = serializers.CharField(
        source="get_descriptive_grade_display", read_only=True
    )
    display_result = serializers.CharField(read_only=True)
    recorded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = AssessmentScore
        fields = [
            "id",
            "assessment",
            "assessment_title",
            "subject_name",
            "assessment_type",
            "assessment_type_display",
            "assessment_date",
            "grading_type",
            "max_score",
            "classroom",
            "classroom_name",
            "is_published_to_parents",
            "student",
            "student_full_name",
            "father_name",
            "national_code",
            "score",
            "descriptive_grade",
            "descriptive_grade_display",
            "display_result",
            "is_absent",
            "note",
            "recorded_by",
            "recorded_by_name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_student_full_name(self, obj) -> str:
        return obj.student.full_name or f"{obj.student.first_name} {obj.student.last_name}".strip()

    def get_recorded_by_name(self, obj) -> str | None:
        if not obj.recorded_by:
            return None
        full = f"{obj.recorded_by.first_name} {obj.recorded_by.last_name}".strip()
        return full or obj.recorded_by.username or str(obj.recorded_by.id)