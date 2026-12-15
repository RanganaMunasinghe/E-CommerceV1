"""apps.core.audit: the one place that writes AuditLog rows for staff and
API-key actions (see docs/ARCHITECTURE.md, "Staff dashboard and roles" and
"REST API")."""

import pytest

from apps.accounts.models import ApiKey, User
from apps.core import audit
from apps.core.models import AuditLog


@pytest.mark.django_db
def test_record_for_user_uses_the_users_email_as_actor():
    user = User.objects.create_user(email="manager@example.com", password="a-strong-pass-123")
    audit.record_for_user(user, action="product.created", target_type="Product", target_id="green-tea")
    entry = AuditLog.objects.get()
    assert entry.actor == "manager@example.com"
    assert entry.action == "product.created"
    assert entry.target_type == "Product"
    assert entry.target_id == "green-tea"
    assert entry.api_key_identifier == ""


@pytest.mark.django_db
def test_record_for_api_key_identifies_the_key_by_prefix_not_the_raw_key():
    api_key, raw_key = ApiKey.generate(name="Reorder tool", scopes=["stock:write"])
    audit.record_for_api_key(api_key, action="stock.adjusted", target_type="Product", target_id="green-tea")
    entry = AuditLog.objects.get()
    assert entry.api_key_identifier == api_key.prefix
    assert raw_key not in entry.actor
    assert "Reorder tool" in entry.actor


@pytest.mark.django_db
def test_details_are_stored_as_given():
    audit.record(
        actor="manager@example.com",
        action="order.status_changed",
        target_type="Order",
        target_id="ORD-1",
        details={"to": "PROCESSING"},
    )
    entry = AuditLog.objects.get()
    assert entry.details == {"to": "PROCESSING"}
