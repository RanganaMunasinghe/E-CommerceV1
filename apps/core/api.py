"""One error shape for every API response: {code, message, details}.

Set as REST_FRAMEWORK["EXCEPTION_HANDLER"] in config/settings/base.py.
"""

from rest_framework import status
from rest_framework.views import exception_handler as drf_exception_handler

FALLBACK_CODES = {
    status.HTTP_400_BAD_REQUEST: "validation_error",
    status.HTTP_401_UNAUTHORIZED: "not_authenticated",
    status.HTTP_403_FORBIDDEN: "permission_denied",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
    status.HTTP_429_TOO_MANY_REQUESTS: "throttled",
}


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        # Not an API error (a bug): let Django report it as a server error.
        return None

    data = response.data
    fallback = FALLBACK_CODES.get(response.status_code, "error")
    if isinstance(data, dict) and "detail" in data:
        detail = data["detail"]
        message = str(detail)
        code = getattr(detail, "code", None) or fallback
        details = {}
    else:
        # Validation errors: a dict of field errors, or a list of non-field errors.
        message = "The request is not valid."
        code = fallback
        details = data if isinstance(data, dict) else {"errors": data}

    response.data = {"code": code, "message": message, "details": details}
    return response
