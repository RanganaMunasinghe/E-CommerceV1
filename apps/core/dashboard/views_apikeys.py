"""API key management for /manage/ (see docs/ARCHITECTURE.md, "Staff
dashboard and roles" — API keys and staff groups are Shop Manager only).

The raw key is shown exactly once, right after creation, then never again:
only its hash is stored (see apps.accounts.models.ApiKey).
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect

from apps.accounts.forms import ApiKeyForm
from apps.accounts.models import ApiKey
from apps.core.audit import record_for_user
from apps.core.dashboard.decorators import shop_manager_required
from apps.core.dashboard.utils import render_manage


@shop_manager_required
def apikey_list(request):
    keys = ApiKey.objects.all()
    return render_manage(request, "manage/apikeys/list.html", {"keys": keys})


@shop_manager_required
def apikey_create(request):
    raw_key = None
    if request.method == "POST":
        form = ApiKeyForm(request.POST)
        if form.is_valid():
            api_key, raw_key = ApiKey.generate(
                name=form.cleaned_data["name"], scopes=form.cleaned_data["scopes"], created_by=request.user
            )
            record_for_user(
                request.user,
                action="apikey.created",
                target_type="ApiKey",
                target_id=api_key.prefix,
                details={"name": api_key.name, "scopes": api_key.scopes},
            )
            return render_manage(
                request, "manage/apikeys/created.html", {"api_key": api_key, "raw_key": raw_key}
            )
    else:
        form = ApiKeyForm()
    return render_manage(request, "manage/apikeys/form.html", {"form": form})


@shop_manager_required
def apikey_revoke(request, pk):
    api_key = get_object_or_404(ApiKey, pk=pk)
    if request.method == "POST":
        api_key.revoke()
        record_for_user(
            request.user, action="apikey.revoked", target_type="ApiKey", target_id=api_key.prefix
        )
        messages.success(request, f"{api_key.name} has been revoked.")
    return redirect("dashboard_apikey_list")
