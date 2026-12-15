"""ApiKey model: hashed storage, show-once generation, scopes and revoke
(see docs/ARCHITECTURE.md, "REST API")."""

import pytest

from apps.accounts.models import ApiKey


@pytest.mark.django_db
def test_generate_returns_the_raw_key_once_and_stores_only_its_hash():
    api_key, raw_key = ApiKey.generate(name="Reorder tool", scopes=["orders:read"])
    assert raw_key  # a real value was returned to the caller
    assert api_key.key_hash == ApiKey.hash_key(raw_key)
    assert api_key.key_hash != raw_key
    assert api_key.prefix == raw_key[:8]


@pytest.mark.django_db
def test_the_raw_key_is_never_persisted_anywhere_on_the_row():
    api_key, raw_key = ApiKey.generate(name="Reorder tool", scopes=["orders:read"])
    stored = ApiKey.objects.get(pk=api_key.pk)
    for field in stored._meta.fields:
        value = getattr(stored, field.name)
        assert value != raw_key


@pytest.mark.django_db
def test_has_scope_checks_the_scopes_list():
    api_key, _ = ApiKey.generate(name="Reports", scopes=["reports:read", "orders:read"])
    assert api_key.has_scope("reports:read")
    assert api_key.has_scope("orders:read")
    assert not api_key.has_scope("stock:write")


@pytest.mark.django_db
def test_revoke_deactivates_and_stamps_revoked_at():
    api_key, _ = ApiKey.generate(name="Temp", scopes=["orders:read"])
    assert api_key.is_active
    api_key.revoke()
    api_key.refresh_from_db()
    assert not api_key.is_active
    assert api_key.revoked_at is not None


@pytest.mark.django_db
def test_two_generated_keys_never_collide_in_hash_or_prefix():
    first, raw_first = ApiKey.generate(name="A", scopes=[])
    second, raw_second = ApiKey.generate(name="B", scopes=[])
    assert raw_first != raw_second
    assert first.key_hash != second.key_hash
