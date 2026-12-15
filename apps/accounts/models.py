"""Customer and staff accounts. Login uses the email address, not a username."""

import hashlib
import secrets

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    def get_by_natural_key(self, username):
        # Emails are stored in lower case, so login must match regardless of capitals.
        return self.get(**{self.model.USERNAME_FIELD: username.lower()})

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("is_staff") is not True or extra_fields.get("is_superuser") is not True:
            raise ValueError("A superuser must have is_staff=True and is_superuser=True.")
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False, help_text="Allows access to the staff dashboard and admin.")
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        ordering = ["email"]

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        # Stored in lower case so that login does not depend on capitals.
        self.email = self.email.lower()
        super().save(*args, **kwargs)


class ApiKey(models.Model):
    """A scoped credential for the admin API (see docs/ARCHITECTURE.md, "REST API").

    The raw key is shown to the creator exactly once, at creation time, and
    is never stored or logged: only its SHA-256 hash is kept, so a leaked
    database dump exposes no usable key. ``prefix`` is the key's first 8
    characters, kept only so staff can tell keys apart in a list.
    """

    SCOPE_CHOICES = [
        ("orders:read", "View orders"),
        ("orders:write", "Update order status"),
        ("products:read", "View products"),
        ("products:write", "Update product price and active state"),
        ("stock:write", "Adjust stock"),
        ("reports:read", "View reports"),
    ]
    VALID_SCOPES = {value for value, _ in SCOPE_CHOICES}

    name = models.CharField(max_length=100)
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    prefix = models.CharField(max_length=8, editable=False, db_index=True)
    scopes = models.JSONField(default=list, help_text="List of scope strings, e.g. ['orders:read'].")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.prefix}...)"

    @staticmethod
    def hash_key(raw_key):
        return hashlib.sha256(raw_key.encode()).hexdigest()

    @classmethod
    def generate(cls, *, name, scopes, created_by=None):
        """Create a key and return (ApiKey, raw_key). Only this moment ever
        sees the raw key; callers must show it to the user once and discard it."""
        raw_key = secrets.token_urlsafe(32)
        api_key = cls.objects.create(
            name=name,
            key_hash=cls.hash_key(raw_key),
            prefix=raw_key[:8],
            scopes=list(scopes),
            created_by=created_by,
        )
        return api_key, raw_key

    def has_scope(self, scope):
        return scope in self.scopes

    def revoke(self):
        self.is_active = False
        self.revoked_at = timezone.now()
        self.save(update_fields=["is_active", "revoked_at"])
