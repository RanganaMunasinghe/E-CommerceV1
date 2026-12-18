"""Privacy records. The privacy text in this project is a template, not legal advice."""

from django.conf import settings
from django.db import models


class ConsentRecord(models.Model):
    """One consent decision: who, for what purpose, granted or not, under
    which policy version, and when. Append-only, so it stays a trustworthy
    history; a changed mind is a new record, never an edit.

    The subject is a signed-in user, a guest email (checkout) or a session
    key (banner). Anonymisation and the retention command clear the guest
    email and session key but keep purpose, decision, version and time.
    """

    class Purpose(models.TextChoices):
        PRIVACY_POLICY = "PRIVACY_POLICY", "Privacy policy and terms"
        OPTIONAL_COOKIES = "OPTIONAL_COOKIES", "Optional cookies"

    class Source(models.TextChoices):
        REGISTRATION = "REGISTRATION", "Registration"
        CHECKOUT = "CHECKOUT", "Checkout"
        BANNER = "BANNER", "Consent banner"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="consent_records"
    )
    guest_email = models.EmailField(blank=True)
    session_key = models.CharField(max_length=40, blank=True)
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    granted = models.BooleanField()
    policy_version = models.CharField(max_length=20)
    source = models.CharField(max_length=20, choices=Source.choices)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        state = "granted" if self.granted else "refused"
        return f"{self.get_purpose_display()} {state} (v{self.policy_version})"

    def save(self, *args, **kwargs):
        # Updates are allowed only through QuerySet.update() by anonymisation/retention.
        if not self._state.adding:
            raise RuntimeError("Consent records are append-only and cannot be changed.")
        super().save(*args, **kwargs)
