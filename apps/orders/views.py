"""Checkout, order history/detail, cancellation, guest lookup and saved
addresses. Reading any of these pages changes nothing."""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.cart import services as cart_services
from apps.core.throttling import rate_limit
from apps.orders import delivery, services
from apps.orders.forms import AddressForm, CheckoutForm, GuestOrderLookupForm
from apps.orders.models import Address, Order
from apps.privacy import consent

CONFIRMATION_SESSION_KEY = "just_placed_order_numbers"


@rate_limit("checkout")
def checkout(request):
    cart = cart_services.get_cart(request)
    items = list(cart.items.select_related("product").order_by("id")) if cart else []
    if not items:
        messages.info(request, "Your cart is empty.")
        return redirect("cart_page")
    for item in items:
        item.line_total = item.product.price * item.quantity
    subtotal = sum((item.line_total for item in items), start=Decimal("0"))

    initial = {}
    address_id = request.GET.get("address")
    saved_addresses = []
    if request.user.is_authenticated:
        saved_addresses = list(request.user.addresses.order_by("-created_at"))
        chosen = None
        if address_id:
            chosen = next((a for a in saved_addresses if str(a.pk) == address_id), None)
        elif not request.GET:
            # No address picked explicitly yet: start from the customer's default, if any.
            chosen = next((a for a in saved_addresses if a.is_default), None)
        if chosen is not None:
            initial = {
                "full_name": chosen.full_name, "phone": chosen.phone, "line1": chosen.line1,
                "line2": chosen.line2, "city": chosen.city, "district": chosen.district,
            }

    if request.method == "POST":
        form = CheckoutForm(request.POST, user=request.user, initial=initial)
        if form.is_valid():
            try:
                order = services.place_order(
                    cart,
                    address=form.address_data(),
                    payment_method=form.cleaned_data["payment_method"],
                    user=request.user if request.user.is_authenticated else None,
                    guest_email=form.cleaned_data.get("email", ""),
                )
            except services.EmptyCart:
                messages.info(request, "Your cart is empty.")
                return redirect("cart_page")
            except delivery.DeliveryUnavailable as exc:
                form.add_error("district", f"Sorry, we do not deliver to {exc.district} at the moment.")
                return _render_checkout(request, form, items, subtotal, saved_addresses)
            except services.ItemsUnavailable as exc:
                for item in exc.unavailable:
                    if item["available"] <= 0:
                        messages.error(request, f"{item['product'].name} is no longer available.")
                    else:
                        messages.error(
                            request,
                            f"Only {item['available']} unit(s) of {item['product'].name} are available now.",
                        )
                return redirect("cart_page")

            # Recorded once the order exists; a failed checkout records nothing.
            consent.record_consent(
                purpose=consent.Purpose.PRIVACY_POLICY,
                granted=True,
                source=consent.Source.CHECKOUT,
                user=request.user,
                guest_email=order.guest_email,
            )

            if request.user.is_authenticated and form.cleaned_data.get("save_address"):
                services.save_address(request.user, form.address_data())

            placed = request.session.setdefault(CONFIRMATION_SESSION_KEY, [])
            placed.append(order.order_number)
            request.session.modified = True
            if order.payment_method == Order.PaymentMethod.PAYHERE:
                # The URL name belongs to the payments app; reversing by name keeps orders free of imports from it.
                return redirect("payhere_pay", order_number=order.order_number)
            return redirect("order_confirmation", order_number=order.order_number)
    else:
        form = CheckoutForm(user=request.user, initial=initial)

    return _render_checkout(request, form, items, subtotal, saved_addresses)


def _render_checkout(request, form, items, subtotal, saved_addresses):
    threshold = delivery.free_delivery_threshold()
    return render(
        request,
        "orders/checkout.html",
        {
            "form": form,
            "items": items,
            "subtotal": subtotal,
            "subtotal_text": f"{subtotal:.2f}",  # Decimal formatting, never float
            "saved_addresses": saved_addresses,
            "delivery_fees": delivery.fee_table(),
            "free_delivery_threshold": threshold,
            "delivery_free": threshold is not None and subtotal >= threshold,
        },
    )


def order_for_placing_session(request, order_number):
    """The order, if this request is its logged-in owner or the session that
    placed it; otherwise 404. The order number stays in the session (it is
    never removed), so a refresh keeps working. Guests without that session
    use the separate order-number-plus-email lookup page instead. Also used
    by the PayHere pay, return and cancel pages."""
    placed = request.session.get(CONFIRMATION_SESSION_KEY, [])
    order = get_object_or_404(Order.objects.prefetch_related("items"), order_number=order_number)
    owns_it = request.user.is_authenticated and order.user_id == request.user.id
    if not owns_it and order_number not in placed:
        raise Http404("No Order matches the given query.")
    return order


def order_confirmation(request, order_number):
    """Shown right after checkout, and on any later refresh from the same session."""
    order = order_for_placing_session(request, order_number)
    return render(request, "orders/confirmation.html", {"order": order, "can_pay": _can_pay_now(order)})


def _can_pay_now(order):
    return (
        order.payment_method == Order.PaymentMethod.PAYHERE
        and order.status == Order.Status.PENDING
        and order.payment_status == Order.PaymentStatus.UNPAID
        and order.stock_status == Order.StockStatus.HELD
        and order.payment_due_at is not None
        and timezone.now() < order.payment_due_at
    )


@login_required
def order_history(request):
    orders = Order.objects.filter(user=request.user).prefetch_related("items")
    return render(request, "orders/order_history.html", {"orders": orders})


@login_required
def order_detail(request, order_number):
    order = get_object_or_404(
        Order.objects.prefetch_related("items"), order_number=order_number, user=request.user
    )
    return render(request, "orders/order_detail.html", {"order": order})


@login_required
@require_POST
def cancel_order(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, user=request.user)
    try:
        services.cancel_order(order, by=Order.CancelReason.CUSTOMER)
        messages.success(request, f"Order {order_number} was cancelled.")
    except services.CannotCancel:
        messages.error(request, f"Order {order_number} can no longer be cancelled.")
    return redirect("order_detail", order_number=order_number)


# The lookup is a GET form; only an actual lookup (query given) counts.
@rate_limit("guest_lookup", methods=("GET",), when=lambda request: bool(request.GET))
def guest_order_lookup(request):
    order = None
    form = GuestOrderLookupForm(request.GET or None)
    if request.GET and form.is_valid():
        order = (
            Order.objects.prefetch_related("items")
            .filter(
                order_number=form.cleaned_data["order_number"],
                guest_email__iexact=form.cleaned_data["email"],
            )
            .first()
        )
        if order is None:
            # Same message either value is wrong, so order numbers cannot be probed.
            messages.error(request, "No matching order was found. Check the order number and email.")
    return render(request, "orders/guest_lookup.html", {"form": form, "order": order})


@login_required
def address_list(request):
    addresses = request.user.addresses.order_by("-created_at")
    return render(request, "orders/address_list.html", {"addresses": addresses})


@login_required
def address_create(request):
    if request.method == "POST":
        form = AddressForm(request.POST)
        if form.is_valid():
            address = form.save(commit=False)
            address.user = request.user
            address.save()
            if form.cleaned_data["is_default"]:
                services.set_default_address(request.user, address)
            messages.success(request, "Address saved.")
            return redirect("address_list")
    else:
        form = AddressForm()
    return render(request, "orders/address_form.html", {"form": form})


@login_required
def address_edit(request, pk):
    address = get_object_or_404(Address, pk=pk, user=request.user)
    if request.method == "POST":
        form = AddressForm(request.POST, instance=address)
        if form.is_valid():
            form.save()
            if form.cleaned_data["is_default"]:
                services.set_default_address(request.user, address)
            messages.success(request, "Address updated.")
            return redirect("address_list")
    else:
        form = AddressForm(instance=address)
    return render(request, "orders/address_form.html", {"form": form, "address": address})


@login_required
@require_POST
def address_delete(request, pk):
    address = get_object_or_404(Address, pk=pk, user=request.user)
    address.delete()
    messages.success(request, "Address removed.")
    return redirect("address_list")
