"""Privacy and terms pages, the consent banner, and the customer's own
'Download my data' and 'Delete my account' pages."""

import json

from django import forms
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.privacy import consent
from apps.privacy.anonymisation import CannotAnonymise, anonymise_user
from apps.privacy.export import export_user_data


def privacy_policy(request):
    return render(request, "privacy/privacy_policy.html", {"policy_version": consent.POLICY_VERSION})


def terms(request):
    return render(request, "privacy/terms.html", {"policy_version": consent.POLICY_VERSION})


@require_POST
def banner_consent(request):
    granted = request.POST.get("choice") == "accept"
    if not request.session.session_key:
        request.session.save()
    consent.record_consent(
        purpose=consent.Purpose.OPTIONAL_COOKIES,
        granted=granted,
        source=consent.Source.BANNER,
        user=request.user,
        session_key=request.session.session_key,
    )
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, request.is_secure()):
        next_url = "/"
    response = redirect(next_url)
    response.set_cookie(
        consent.BANNER_COOKIE,
        f"{consent.POLICY_VERSION}:{'1' if granted else '0'}",
        max_age=consent.BANNER_COOKIE_MAX_AGE,
        samesite="Lax",
        secure=request.is_secure(),
        httponly=True,
    )
    return response


@login_required
def download_my_data(request):
    data = export_user_data(request.user)
    filename = f"my-data-{timezone.now():%Y-%m-%d}.json"
    response = HttpResponse(json.dumps(data, indent=2, ensure_ascii=False), content_type="application/json")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "no-store"
    return response


class DeleteAccountForm(forms.Form):
    password = forms.CharField(label="Your password", strip=False, widget=forms.PasswordInput)

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("That password is not correct.")
        return password


@login_required
def delete_my_account(request):
    form = DeleteAccountForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            anonymise_user(request.user)
        except CannotAnonymise as exc:
            messages.error(request, str(exc))
            return redirect("delete_my_account")
        logout(request)
        messages.success(request, "Your account has been deleted and your personal details removed.")
        return redirect("home")
    return render(request, "privacy/delete_account.html", {"form": form})
