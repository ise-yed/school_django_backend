from django.contrib.auth import authenticate
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import AccessToken
from apps.accounts.models import User
from apps.core.normalizers import (
    normalize_and_validate_national_code,
    normalize_digits,
    normalize_phone,
)
from apps.core.normalizers import (
    normalize_and_validate_national_code,
    normalize_digits,
    normalize_persian_text,
    normalize_phone,
)


class MeProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    school_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "phone_number",
            "first_name",
            "last_name",
            "full_name",
            "role",
            "school_id",
            "is_active",
        ]
        read_only_fields = [
            "id",
            "username",
            "full_name",
            "role",
            "school_id",
            "is_active",
        ]

    def get_full_name(self, obj) -> str:
        return f"{obj.first_name} {obj.last_name}".strip()

    def validate_first_name(self, value):
        return normalize_persian_text(value)

    def validate_last_name(self, value):
        return normalize_persian_text(value)

    def validate_phone_number(self, value):
        user = self.instance
        if not value or not str(value).strip():
            if user and user.role == User.Role.PARENT:
                raise serializers.ValidationError("شماره موبایل برای اولیا الزامی است.")
            return None

        try:
            normalized = normalize_phone(value)
        except ValueError as e:
            raise serializers.ValidationError(str(e))

        if user:
            conflict_exists = (
                User.objects.filter(
                    school_id=user.school_id,
                    phone_number=normalized,
                    role=user.role,
                )
                .exclude(pk=user.pk)
                .exists()
            )
            if conflict_exists:
                raise serializers.ValidationError(
                    "این شماره موبایل قبلاً برای کاربر دیگری با همین نقش ثبت شده است."
                )

        return normalized
    
def get_tokens_for_user(user: User) -> dict:
    access = AccessToken.for_user(user)
    access["role"] = user.role
    access["school_id"] = user.school_id
    token_str = str(access)
    return {
        "token": token_str,
        "access": token_str,
        "user": {
            "id": user.id,
            "username": user.username,
            "phone_number": user.phone_number,
            "full_name": f"{user.first_name} {user.last_name}".strip(),
            "role": user.role,
            "school_id": user.school_id,
        },
    }


class StaffLoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user = authenticate(username=attrs["username"], password=attrs["password"])
        if not user or not user.is_active:
            raise AuthenticationFailed("نام کاربری یا رمز عبور اشتباه است.")
        if user.role == User.Role.PARENT:
            raise AuthenticationFailed("اولیا باید از طریق شماره موبایل و کد یک‌بارمصرف وارد شوند.")
        if user.school and not user.school.is_active:
            raise AuthenticationFailed("مدرسه‌ی شما غیرفعال است.")
        return get_tokens_for_user(user)


class OTPRequestSerializer(serializers.Serializer):
    phone_number = serializers.CharField()
    student_national_code = serializers.CharField(required=False, allow_blank=True)

    def validate_phone_number(self, value):
        try:
            return normalize_phone(value)
        except ValueError as e:
            raise serializers.ValidationError(str(e))

    def validate_student_national_code(self, value):
        if not value:
            return ""
        try:
            return normalize_and_validate_national_code(value)
        except ValueError as e:
            raise serializers.ValidationError(str(e))


class OTPVerifySerializer(serializers.Serializer):
    phone_number = serializers.CharField()
    code = serializers.CharField(max_length=6)
    student_national_code = serializers.CharField(required=False, allow_blank=True)
    school_id = serializers.IntegerField(required=False)

    def validate_phone_number(self, value):
        try:
            return normalize_phone(value)
        except ValueError as e:
            raise serializers.ValidationError(str(e))

    def validate_code(self, value):
        return normalize_digits(value)

    def validate_student_national_code(self, value):
        if not value:
            return ""
        try:
            return normalize_and_validate_national_code(value)
        except ValueError as e:
            raise serializers.ValidationError(str(e))