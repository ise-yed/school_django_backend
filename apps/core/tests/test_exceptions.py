import pytest
from django.core.exceptions import (
    BadRequest as DjangoBadRequest,
    ObjectDoesNotExist,
    PermissionDenied as DjangoPermissionDenied,
    SuspiciousOperation,
    ValidationError as DjangoValidationError,
)
from django.db import DatabaseError, IntegrityError
from django.db.models import ProtectedError
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError as DRFValidationError
from rest_framework.views import APIView

from apps.core.exceptions import (
    _extract_error_code,
    _get_message_from_data,
    _stringify_error,
    custom_exception_handler,
)


def dummy_context():
    view = APIView()
    return {"view": view, "request": None}


def test_validation_error_formatting():
    exc = DRFValidationError({"field_name": ["این فیلد الزامی است."]})
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error_code"] == "validation_error"
    assert "field_name" in response.data["errors"]
    assert response.data["errors"]["field_name"] == ["این فیلد الزامی است."]
    assert "message" in response.data


def test_django_validation_error_mapping():
    exc = DjangoValidationError({"email": ["ایمیل نامعتبر است."]})
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error_code"] == "validation_error"
    assert response.data["errors"]["email"] == ["ایمیل نامعتبر است."]


def test_django_permission_denied_mapping():
    exc = DjangoPermissionDenied("دسترسی غیرمجاز")
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.data["error_code"] == "permission_denied"
    assert response.data["message"] == "دسترسی غیرمجاز"
    assert response.data["errors"] is None


def test_not_found_mapping():
    exc = ObjectDoesNotExist("یافت نشد")
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.data["error_code"] == "not_found"


def test_http404_mapping():
    exc = Http404()
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.data["error_code"] == "not_found"


def test_django_bad_request_mapping():
    exc = DjangoBadRequest("درخواست نامعتبر")
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error_code"] == "bad_request"


def test_suspicious_operation_mapping():
    exc = SuspiciousOperation("عملیات مشکوک")
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error_code"] == "suspicious_operation"


def test_protected_error_mapping():
    exc = ProtectedError("نمی‌توان حذف کرد", [])
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.data["error_code"] == "protected_object"


def test_integrity_error_mapping():
    exc = IntegrityError("کلید تکراری")
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.data["error_code"] == "integrity_error"


def test_database_error_mapping():
    exc = DatabaseError("خطای اتصال دیتابیس")
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response.data["error_code"] == "database_error"


def test_unhandled_exception_mapping(settings):
    settings.DEBUG = True
    exc = ZeroDivisionError("division by zero")
    response = custom_exception_handler(exc, dummy_context())

    assert response is not None
    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response.data["error_code"] == "unhandled_error"
    assert "division by zero" in response.data["message"]
    assert response.data["status_code"] == 500

    settings.DEBUG = False
    response_prod = custom_exception_handler(exc, dummy_context())
    assert response_prod.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response_prod.data["error_code"] == "server_error"
    assert response_prod.data["message"] == "A server error occurred."
    assert "status_code" not in response_prod.data


def test_helper_functions():
    assert _stringify_error(["a", "b"]) == ["a", "b"]
    assert _extract_error_code({"detail": "err"}, default="def") == "def"
    assert _get_message_from_data({"detail": "مشکل رخ داد"}, fallback="fb") == "مشکل رخ داد"
    assert _get_message_from_data(["خطای اول"], fallback="fb") == "خطای اول"
