"""Recording consent. Imports only privacy.models (see docs/ARCHITECTURE.md,
"Python import dependencies"), so the accounts and orders views can use it
while privacy.export and privacy.anonymisation read their data."""

from apps.privacy.models import ConsentRecord

# Bump this whenever the privacy policy or terms change in substance: the
# banner then asks again, and new records carry the new version.
POLICY_VERSION = "2026-12-18"

# Browser cookie remembering the banner choice, as "<version>:<1 or 0>".
BANNER_COOKIE = "privacy_consent"
BANNER_COOKIE_MAX_AGE = 365 * 24 * 60 * 60

Purpose = ConsentRecord.Purpose
Source = ConsentRecord.Source


def record_consent(*, purpose, granted, source, user=None, guest_email="", session_key=""):
    """Store one consent decision under the current policy version."""
    return ConsentRecord.objects.create(
        user=user if user is not None and user.is_authenticated else None,
        guest_email=guest_email or "",
        session_key=session_key or "",
        purpose=purpose,
        granted=bool(granted),
        policy_version=POLICY_VERSION,
        source=source,
    )


def banner_choice(request):
    """True or False if this browser answered the banner for the current
    policy version, otherwise None (the banner is shown)."""
    value = request.COOKIES.get(BANNER_COOKIE, "")
    version, _, answer = value.partition(":")
    if version != POLICY_VERSION or answer not in ("0", "1"):
        return None
    return answer == "1"


def has_optional_cookie_consent(request):
    """The check any future analytics or marketing code must make first.
    The template ships with no optional cookies at all."""
    return banner_choice(request) is True
