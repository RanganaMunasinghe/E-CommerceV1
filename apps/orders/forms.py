"""Checkout, saved-address and guest order-lookup forms."""

from django import forms
from django.conf import settings

from apps.core.models import SiteSettings
from apps.orders.constants import DISTRICT_CHOICES
from apps.orders.models import Address, Order


def payment_method_choices():
    """COD always; PayHere only once its merchant credentials are set and the
    shop currency is one PayHere accepts. Checked by setting names here so
    orders never imports the payments app."""
    choices = [(Order.PaymentMethod.COD, Order.PaymentMethod.COD.label)]
    payhere_ready = settings.PAYHERE_MERCHANT_ID and settings.PAYHERE_MERCHANT_SECRET
    if payhere_ready and SiteSettings.load().currency in ("LKR", "USD"):
        choices.append((Order.PaymentMethod.PAYHERE, "Pay online with PayHere (card or mobile wallet)"))
    return choices

ADDRESS_FIELDS = ["full_name", "phone", "line1", "line2", "city", "district"]


class AddressForm(forms.ModelForm):
    class Meta:
        model = Address
        fields = ADDRESS_FIELDS + ["is_default"]
        widgets = {
            "line2": forms.TextInput(),
        }


class CheckoutForm(forms.Form):
    """Shipping address plus, for a guest, the email to reach them at."""

    email = forms.EmailField(required=False, help_text="Required for guest checkout.")
    full_name = forms.CharField(max_length=150)
    phone = forms.CharField(max_length=20)
    line1 = forms.CharField(max_length=200)
    line2 = forms.CharField(max_length=200, required=False)
    city = forms.CharField(max_length=100)
    district = forms.ChoiceField(choices=DISTRICT_CHOICES)
    payment_method = forms.ChoiceField(choices=(), initial=Order.PaymentMethod.COD, widget=forms.RadioSelect)
    save_address = forms.BooleanField(required=False, help_text="Save this address for next time.")
    accept_privacy = forms.BooleanField(
        required=True,
        label="I have read and agree to the privacy policy and terms",
        error_messages={"required": "Please agree to the privacy policy and terms to place your order."},
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["payment_method"].choices = payment_method_choices()
        if user is not None and user.is_authenticated:
            del self.fields["email"]
        else:
            del self.fields["save_address"]

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip()
        if not email:
            raise forms.ValidationError("An email address is required for guest checkout.")
        return email

    def address_data(self):
        return {field: self.cleaned_data[field] for field in ADDRESS_FIELDS}


class GuestOrderLookupForm(forms.Form):
    order_number = forms.CharField(max_length=20)
    email = forms.EmailField()
