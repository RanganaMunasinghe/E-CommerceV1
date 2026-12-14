import pytest
from django.conf import settings

from apps.core.models import AuditLog, SiteSettings


@pytest.mark.django_db
def test_site_settings_is_always_one_row():
    SiteSettings.load()
    SiteSettings(site_name="Second attempt", site_url="https://example.com").save()
    assert SiteSettings.objects.count() == 1
    assert SiteSettings.objects.get().site_name == "Second attempt"


@pytest.mark.django_db
def test_site_settings_takes_defaults_from_environment_on_first_use():
    shop = SiteSettings.load()
    assert shop.site_name == settings.SITE_NAME
    assert shop.currency == settings.CURRENCY


@pytest.mark.django_db
def test_site_settings_cannot_be_deleted():
    with pytest.raises(RuntimeError):
        SiteSettings.load().delete()


@pytest.mark.django_db
def test_audit_entries_are_append_only():
    entry = AuditLog.objects.create(
        action="product.price_changed",
        actor="manager@example.com",
        target_type="Product",
        target_id="1",
    )
    entry.action = "changed"
    with pytest.raises(RuntimeError):
        entry.save()
    with pytest.raises(RuntimeError):
        entry.delete()
    assert AuditLog.objects.get(pk=entry.pk).action == "product.price_changed"


@pytest.mark.django_db
def test_home_page_shows_the_shop_name(client):
    response = client.get("/")
    assert response.status_code == 200
    assert settings.SITE_NAME.encode() in response.content


@pytest.mark.django_db
def test_schema_endpoint_responds(client):
    response = client.get("/api/v1/schema/")
    assert response.status_code == 200
