import pytest
from django.contrib.auth import authenticate
from django.db import IntegrityError, transaction

from apps.accounts.models import User


def test_login_field_is_the_email_address():
    assert User.USERNAME_FIELD == "email"


@pytest.mark.django_db
def test_user_is_stored_in_lower_case_and_can_log_in():
    User.objects.create_user(email="Buyer@Example.com", password="a-strong-pass-123")
    user = User.objects.get()
    assert user.email == "buyer@example.com"
    assert user.check_password("a-strong-pass-123")
    assert authenticate(username="BUYER@example.com", password="a-strong-pass-123") == user


@pytest.mark.django_db
def test_email_is_required():
    with pytest.raises(ValueError):
        User.objects.create_user(email="", password="a-strong-pass-123")


@pytest.mark.django_db
def test_email_must_be_unique_regardless_of_case():
    User.objects.create_user(email="one@example.com", password="a-strong-pass-123")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(email="ONE@example.com", password="another-pass-456")


@pytest.mark.django_db
def test_superuser_has_staff_and_superuser_flags():
    admin = User.objects.create_superuser(email="owner@example.com", password="a-strong-pass-123")
    assert admin.is_staff and admin.is_superuser
