"""Shared rendering helper for /manage/ pages: every dashboard template
needs to know which role is looking at it, to show or hide nav links (the
real access control stays in decorators.py, not in the template)."""

from django.shortcuts import render

from apps.accounts.roles import is_shop_manager


def render_manage(request, template_name, context=None):
    context = dict(context or {})
    context.setdefault("is_shop_manager", is_shop_manager(request.user))
    return render(request, template_name, context)
