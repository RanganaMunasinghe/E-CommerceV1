"""apps.core.audit: the one place that writes AuditLog rows for staff and
API-key actions (see docs/ARCHITECTURE.md, "Staff dashboard and roles" and
"REST API")."""

from datetime import date
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import ApiKey, User
from apps.catalog.tests.helpers import make_category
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


# ---- JSON safety: a regression test for "TypeError: Object of type
# Category is not JSON serializable" found by manual testing of
# product_create/product_edit in apps/core/dashboard/views_products.py ----

@pytest.mark.django_db
def test_a_decimal_in_details_is_stored_as_a_string():
    audit.record(
        actor="manager@example.com", action="product.updated", target_type="Product", target_id="p",
        details={"price": Decimal("120.00")},
    )
    entry = AuditLog.objects.get()
    assert entry.details == {"price": "120.00"}


@pytest.mark.django_db
def test_a_model_instance_in_details_is_stored_as_its_slug():
    category = make_category("Tea", "tea")
    audit.record(
        actor="manager@example.com", action="product.updated", target_type="Product", target_id="p",
        details={"category": category},
    )
    entry = AuditLog.objects.get()
    assert entry.details == {"category": "tea"}


@pytest.mark.django_db
def test_a_date_in_details_is_stored_as_an_iso_string():
    audit.record(
        actor="manager@example.com", action="report.viewed", target_type="Report", target_id="r",
        details={"date": date(2026, 12, 15)},
    )
    entry = AuditLog.objects.get()
    assert entry.details == {"date": "2026-12-15"}


@pytest.mark.django_db
def test_an_uploaded_file_in_details_is_never_stored_raw():
    upload = SimpleUploadedFile("photo.jpg", b"not-a-real-image")
    audit.record(
        actor="manager@example.com", action="product.updated", target_type="Product", target_id="p",
        details={"images": [upload]},
    )
    entry = AuditLog.objects.get()
    assert entry.details == {"images": ["<uploaded file: photo.jpg>"]}


@pytest.mark.django_db
def test_nested_dicts_are_made_json_safe_too():
    category = make_category("Tea", "tea")
    audit.record(
        actor="manager@example.com", action="product.updated", target_type="Product", target_id="p",
        details={"before": {"category": category, "price": Decimal("10.00")}},
    )
    entry = AuditLog.objects.get()
    assert entry.details == {"before": {"category": "tea", "price": "10.00"}}
