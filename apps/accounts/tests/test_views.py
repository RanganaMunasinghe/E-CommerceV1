import pytest
from django.core import mail
from django.urls import reverse

from apps.accounts.models import User

REGISTER_DATA = {
    "email": "newbuyer@example.com",
    "full_name": "Nimal Perera",
    "password1": "a-strong-pass-123",
    "password2": "a-strong-pass-123",
    "accept_privacy": "on",
}


@pytest.mark.django_db
def test_registration_creates_a_user_and_logs_them_in(client):
    response = client.post(reverse("register"), REGISTER_DATA)
    assert response.status_code == 302
    assert response.url == reverse("profile")
    user = User.objects.get(email="newbuyer@example.com")
    assert user.full_name == "Nimal Perera"
    assert user.check_password("a-strong-pass-123")
    profile = client.get(reverse("profile"))
    assert profile.status_code == 200


@pytest.mark.django_db
def test_registration_rejects_mismatched_passwords(client):
    data = dict(REGISTER_DATA, password2="different-pass-456")
    response = client.post(reverse("register"), data)
    assert response.status_code == 200
    assert not User.objects.exists()


@pytest.mark.django_db
def test_registration_rejects_a_duplicate_email(client):
    User.objects.create_user(email="newbuyer@example.com", password="existing-pass-789")
    response = client.post(reverse("register"), REGISTER_DATA)
    assert response.status_code == 200
    assert User.objects.count() == 1


@pytest.mark.django_db
def test_login_and_logout(client):
    User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")
    response = client.post(reverse("login"), {"username": "buyer@example.com", "password": "a-strong-pass-123"})
    assert response.status_code == 302
    assert client.get(reverse("profile")).status_code == 200

    client.post(reverse("logout"))
    assert client.get(reverse("profile")).status_code == 302


@pytest.mark.django_db
def test_login_rejects_a_wrong_password(client):
    User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")
    response = client.post(reverse("login"), {"username": "buyer@example.com", "password": "wrong-password"})
    assert response.status_code == 200
    assert client.get(reverse("profile")).status_code == 302  # still anonymous


@pytest.mark.django_db
def test_password_reset_sends_an_email_for_a_known_address(client):
    User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")
    response = client.post(reverse("password_reset"), {"email": "buyer@example.com"})
    assert response.status_code == 302
    assert len(mail.outbox) == 1
    assert "buyer@example.com" in mail.outbox[0].to


@pytest.mark.django_db
def test_password_reset_for_an_unknown_address_sends_nothing_but_still_succeeds(client):
    response = client.post(reverse("password_reset"), {"email": "nobody@example.com"})
    assert response.status_code == 302
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_profile_requires_login(client):
    assert client.get(reverse("profile")).status_code == 302


@pytest.mark.django_db
def test_profile_updates_full_name(client):
    user = User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123", full_name="Old Name")
    client.force_login(user)
    response = client.post(reverse("profile"), {"full_name": "New Name"})
    assert response.status_code == 302
    user.refresh_from_db()
    assert user.full_name == "New Name"
