"""Access control for /manage/ (see docs/ARCHITECTURE.md, "Staff dashboard
and roles"). These checks are the real rule; hiding a link in a template is
never enough on its own.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from apps.accounts.roles import is_shop_manager, is_staff_group


def staff_group_required(view_func):
    """Shop Manager or Staff: any dashboard access at all."""

    @login_required
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not is_staff_group(request.user):
            raise PermissionDenied("Staff access is required.")
        return view_func(request, *args, **kwargs)

    return wrapper


def shop_manager_required(view_func):
    """Shop Manager only."""

    @login_required
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not is_shop_manager(request.user):
            raise PermissionDenied("Shop Manager access is required.")
        return view_func(request, *args, **kwargs)

    return wrapper
