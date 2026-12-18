"""Models owned by the core app: store settings and the audit log.

Core is the foundation: it imports no other app.
"""

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q


class TimeStampedModel(models.Model):
    """Adds created and updated times. Abstract: creates no table of its own."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SiteSettings(TimeStampedModel):
    """Branding and store options for this installation.

    There is exactly one row. Shop staff can change these values in admin
    without a deploy. Secrets are never stored here; they stay in .env.
    """

    SINGLETON_PK = 1

    site_name = models.CharField(max_length=120)
    site_url = models.URLField(max_length=200)
    currency = models.CharField(max_length=3, default="LKR", help_text="ISO 4217 code, for example LKR.")
    primary_colour = models.CharField(
        max_length=7,
        default="#1f6feb",
        validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Use a 6-digit hex colour such as #1f6feb.")],
    )
    logo = models.ImageField(upload_to="branding/", blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    delivery_info = models.TextField(blank=True, help_text="Shown to customers about delivery times and areas.")
    low_stock_threshold = models.PositiveIntegerField(
        default=5,
        help_text="Products with this many units or fewer are listed as low stock.",
    )
    free_delivery_threshold = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Orders whose subtotal reaches this amount get free delivery. Empty means never free.",
    )
    guest_data_retention_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="How long guest data is kept, in days. Empty means the retention command does nothing.",
    )

    class Meta:
        verbose_name = "site settings"
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="site_settings_single_row"),
        ]

    def __str__(self):
        return self.site_name

    def save(self, *args, **kwargs):
        # Always write to row 1, so a second instance cannot create a second row.
        self.pk = self.SINGLETON_PK
        # Overwriting row 1 must keep its original created_at (an update would otherwise write NULL).
        existing_created = (
            type(self).objects.filter(pk=self.SINGLETON_PK).values_list("created_at", flat=True).first()
        )
        if existing_created is not None:
            self.created_at = existing_created
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Site settings cannot be deleted.")

    @classmethod
    def load(cls):
        """Return the one settings row, creating it from .env defaults the first time."""
        obj, _ = cls.objects.get_or_create(
            pk=cls.SINGLETON_PK,
            defaults={
                "site_name": settings.SITE_NAME,
                "site_url": settings.SITE_URL,
                "currency": settings.CURRENCY,
            },
        )
        return obj


class AuditLog(models.Model):
    """Record of privileged actions and of every write made with an API key.

    Entries are append-only: they cannot be edited or deleted, even in admin.
    An API key is recorded by its public identifier only, so core never
    depends on the accounts app.
    """

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    action = models.CharField(max_length=80)
    actor = models.CharField(max_length=254, help_text="Email of the staff user, or the API key label.")
    api_key_identifier = models.CharField(max_length=32, blank=True)
    target_type = models.CharField(max_length=60)
    target_id = models.CharField(max_length=64)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.action} by {self.actor}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Audit entries are append-only and cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Audit entries cannot be deleted.")
