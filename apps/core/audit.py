"""Writes AuditLog rows for privileged staff and API-key actions.

Every staff dashboard write and every API-key write calls one of these after
the service call that performed it succeeds, so the log always reflects a
real, committed change (see docs/ARCHITECTURE.md, "Staff dashboard and
roles" and "REST API").

``details`` is stored in a JSONField, so it must only ever contain values
Python's json module can encode. Callers should already pass a small, curated
summary (never a raw form's cleaned_data, a file, or a whole model instance),
but record() also makes the value JSON-safe itself, as a second line of
defence: a Decimal, date, model instance or uploaded file slipping through a
future call site must never crash the write it is meant to be logging.
"""

import datetime
from decimal import Decimal

from django.core.files.uploadedfile import UploadedFile
from django.db.models import Model

from apps.core.models import AuditLog


def _json_safe(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, UploadedFile):
        return f"<uploaded file: {value.name}>"
    if isinstance(value, Model):
        identifier = getattr(value, "slug", None)
        return identifier if identifier is not None else value.pk
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return value


def record(*, actor, action, target_type, target_id, details=None, api_key_identifier=""):
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        details=_json_safe(details) if details else {},
        api_key_identifier=api_key_identifier,
    )


def record_for_user(user, *, action, target_type, target_id, details=None):
    return record(actor=user.email, action=action, target_type=target_type, target_id=target_id, details=details)


def record_for_api_key(api_key, *, action, target_type, target_id, details=None):
    return record(
        actor=f"API key: {api_key.name}",
        api_key_identifier=api_key.prefix,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )
