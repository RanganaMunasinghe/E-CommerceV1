from django import forms
from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.contrib.auth.password_validation import validate_password

from apps.accounts.models import User


class UserCreationForm(forms.ModelForm):
    """Used in admin to create a user with email and password."""

    password1 = forms.CharField(label="Password", strip=False, widget=forms.PasswordInput)
    password2 = forms.CharField(
        label="Password confirmation",
        strip=False,
        widget=forms.PasswordInput,
        help_text="Enter the same password again.",
    )

    class Meta:
        model = User
        fields = ("email", "full_name")

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("The two password fields do not match.")
        if password2:
            validate_password(password2, self.instance)
        return password2

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password2"])
        if commit:
            user.save()
        return user


class RegistrationForm(UserCreationForm):
    """Public sign-up form: same fields and password rules as the admin's
    creation form, reused so the rules never drift apart."""


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("full_name",)


class UserChangeForm(forms.ModelForm):
    """Used in admin to edit a user. The password hash is shown but cannot be edited here."""

    password = ReadOnlyPasswordHashField(
        label="Password",
        help_text="Passwords are stored as hashes. Use the password change link to set a new one.",
    )

    class Meta:
        model = User
        fields = ("email", "full_name", "is_active", "is_staff", "is_superuser", "groups", "user_permissions")

    def clean_password(self):
        return self.initial.get("password")
