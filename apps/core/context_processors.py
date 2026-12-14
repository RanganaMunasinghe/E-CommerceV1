from apps.core.models import SiteSettings


def site_settings(request):
    """Makes the shop's branding available to every template as `site`."""
    return {"site": SiteSettings.load()}
