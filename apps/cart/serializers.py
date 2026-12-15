from rest_framework import serializers

from apps.catalog.availability import availability as stock_availability
from apps.cart.models import CartItem


class AddItemSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1)


class UpdateItemSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1)


class CartItemProductSerializer(serializers.Serializer):
    """The slice of product information a cart line needs, including live stock."""

    id = serializers.IntegerField()
    slug = serializers.CharField()
    name = serializers.CharField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2)
    stock_status = serializers.SerializerMethodField()
    units_left = serializers.SerializerMethodField()

    def _availability(self, product):
        return stock_availability(product, self.context.get("low_stock_threshold", 5))

    def get_stock_status(self, product):
        return self._availability(product)["state"]

    def get_units_left(self, product):
        return self._availability(product)["units_left"]


class CartItemSerializer(serializers.ModelSerializer):
    product = CartItemProductSerializer(read_only=True)
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = ["id", "product", "quantity", "expires_at", "line_total"]

    def get_line_total(self, item):
        return item.product.price * item.quantity


class CartSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    currency = serializers.SerializerMethodField()
    items = serializers.SerializerMethodField()
    item_count = serializers.SerializerMethodField()
    subtotal = serializers.SerializerMethodField()
    reservation_minutes = serializers.SerializerMethodField()

    def get_currency(self, cart):
        return self.context.get("currency")

    def _items(self, cart):
        return list(cart.items.select_related("product").order_by("id"))

    def get_items(self, cart):
        return CartItemSerializer(self._items(cart), many=True, context=self.context).data

    def get_item_count(self, cart):
        return sum(item.quantity for item in self._items(cart))

    def get_subtotal(self, cart):
        return sum((item.product.price * item.quantity for item in self._items(cart)), start=0)

    def get_reservation_minutes(self, cart):
        return self.context.get("reservation_minutes")
