"""Customer order API serializers. Money is always a 2-decimal string."""

from decimal import ROUND_HALF_UP, Decimal

from rest_framework import serializers

from apps.orders.constants import DISTRICT_CHOICES
from apps.orders.models import Order, OrderItem

TWO_PLACES = Decimal("0.01")


def _money_string(amount):
    return str(Decimal(amount).quantize(TWO_PLACES, rounding=ROUND_HALF_UP))


class OrderItemSerializer(serializers.ModelSerializer):
    unit_price = serializers.SerializerMethodField()
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = OrderItem
        fields = ["product_name", "unit_price", "quantity", "line_total"]

    def get_unit_price(self, item):
        return _money_string(item.unit_price)

    def get_line_total(self, item):
        return _money_string(item.unit_price * item.quantity)


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    subtotal = serializers.SerializerMethodField()
    delivery_fee = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "order_number", "status", "payment_method", "payment_status", "currency",
            "subtotal", "delivery_fee", "total", "placed_at",
            "shipping_full_name", "shipping_phone", "shipping_line1", "shipping_line2",
            "shipping_city", "shipping_district", "shipping_province",
            "items",
        ]

    def get_subtotal(self, order):
        return _money_string(order.subtotal)

    def get_delivery_fee(self, order):
        return _money_string(order.delivery_fee)

    def get_total(self, order):
        return _money_string(order.total)


class AdminOrderSerializer(serializers.ModelSerializer):
    """Admin API order representation: includes the internal status fields
    staff and tools need that the customer-facing OrderSerializer omits."""

    items = OrderItemSerializer(many=True, read_only=True)
    subtotal = serializers.SerializerMethodField()
    delivery_fee = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()
    customer_email = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "order_number", "customer_email", "status", "payment_method", "payment_status",
            "stock_status", "cancel_reason", "currency", "subtotal", "delivery_fee", "total",
            "placed_at", "items",
        ]

    def get_subtotal(self, order):
        return _money_string(order.subtotal)

    def get_delivery_fee(self, order):
        return _money_string(order.delivery_fee)

    def get_total(self, order):
        return _money_string(order.total)

    def get_customer_email(self, order):
        return order.user.email if order.user_id else order.guest_email


class OrderStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Order.Status.choices)


class CheckoutSerializer(serializers.Serializer):
    """Checkout from the caller's own cart. The API is for signed-in
    customers only (see docs/ARCHITECTURE.md); guest checkout is a web form."""

    full_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=20)
    line1 = serializers.CharField(max_length=200)
    line2 = serializers.CharField(max_length=200, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100)
    district = serializers.ChoiceField(choices=DISTRICT_CHOICES)
    payment_method = serializers.ChoiceField(choices=[Order.PaymentMethod.COD], default=Order.PaymentMethod.COD)

    def address_data(self):
        return {
            "full_name": self.validated_data["full_name"],
            "phone": self.validated_data["phone"],
            "line1": self.validated_data["line1"],
            "line2": self.validated_data.get("line2", ""),
            "city": self.validated_data["city"],
            "district": self.validated_data["district"],
        }
