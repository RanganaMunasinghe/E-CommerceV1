from apps.privacy import consent


def consent_banner(request):
    """Shows the consent banner until this browser answers it for the current policy version."""
    return {"show_consent_banner": consent.banner_choice(request) is None}
