"""One error format for the whole API. See docs/API.md."""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404, JsonResponse
from rest_framework import exceptions, serializers
from rest_framework.views import exception_handler as drf_exception_handler


class Conflict(exceptions.APIException):
    status_code = 409
    default_code = "conflict"
    default_detail = "This does not fit the current state."


def validated(serializer_class, data):
    """Check input and return it, or raise the usual 400 error."""
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class ErrorDetailSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    fields = serializers.DictField(
        child=serializers.ListField(child=serializers.CharField()), required=False
    )


class ErrorSerializer(serializers.Serializer):
    """Only describes the format, for the API schema."""

    error = ErrorDetailSerializer()


def _flatten(detail, path=""):
    """Turn nested validation errors into {"items.0.name": ["..."]}."""
    if isinstance(detail, dict):
        pairs = detail.items()
    elif any(isinstance(item, (dict, list)) for item in detail):
        pairs = enumerate(detail)
    else:
        return {path or "non_field_errors": [str(item) for item in detail]} if detail else {}
    fields = {}
    for key, value in pairs:
        fields.update(_flatten(value, f"{path}.{key}" if path else str(key)))
    return fields


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # Unexpected error: Django logs it and answers 500.
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()

    if isinstance(exc, exceptions.ValidationError):
        error = {
            "code": "invalid",
            "message": "Some of the information is not valid.",
            "fields": _flatten(exc.detail),
        }
    else:
        error = {"code": exc.detail.code, "message": str(exc.detail)}
    if response.status_code == 403 and error["code"] != "password_confirmation_required":
        # Being asked for a password is a normal step. Everything else is picked up by
        # apps.audit.middleware once the request's transaction is over.
        context["request"]._request.denial_reason = error["code"]
    response.data = {"error": error}
    return response


def _json_error(status, code, message):
    return JsonResponse({"error": {"code": code, "message": message}}, status=status)


def not_found(request, exception):
    return _json_error(404, "not_found", "Not found.")


def server_error(request):
    return _json_error(500, "server_error", "Something went wrong on our side.")
