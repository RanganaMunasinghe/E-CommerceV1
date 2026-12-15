"""Writes AuditLog rows for privileged staff and API-key actions.

Every staff dashboard write and every API-key write calls one of these after
the service call that performed it succeeds, so the log always reflects a
real, committed change (see docs/ARCHITECTURE.md, "Staff dashboard and
roles" and "REST API").
"""

from apps.core.models import AuditLog


def record(*, actor, action, target_type, target_id, details=None, api_key_identifier=""):
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        details=details or {},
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
