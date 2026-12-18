"""Customer order API: GET/POST /api/v1/orders/, GET /api/v1/orders/<number>/.

Session-authenticated, signed-in customers only (see docs/ARCHITECTURE.md).
Guest checkout and guest order lookup are web pages, not part of this API.
"""

from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cart import services as cart_services
from apps.orders import services
from apps.orders.delivery import DeliveryUnavailable
from apps.orders.models import Order
from apps.orders.serializers import CheckoutSerializer, OrderSerializer


class OrdersView(APIView):
    def get(self, request):
        orders = Order.objects.filter(user=request.user).prefetch_related("items")
        return Response(OrderSerializer(orders, many=True).data)

    def post(self, request):
        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        cart = cart_services.get_cart(request)
        if cart is None:
            return _checkout_error("empty_cart", "Your cart is empty.")

        try:
            order = services.place_order(
                cart,
                address=serializer.address_data(),
                payment_method=serializer.validated_data["payment_method"],
                user=request.user,
            )
        except services.EmptyCart:
            return _checkout_error("empty_cart", "Your cart is empty.")
        except DeliveryUnavailable as exc:
            return _checkout_error(
                "delivery_unavailable",
                f"Delivery to {exc.district} is not available.",
                details={"district": exc.district},
            )
        except services.ItemsUnavailable as exc:
            return _checkout_error(
                "items_unavailable",
                "Some items in your cart are no longer available in the quantity you asked for.",
                details={
                    "items": [
                        {"product": u["product"].name, "requested": u["requested"], "available": u["available"]}
                        for u in exc.unavailable
                    ]
                },
            )
        return Response(OrderSerializer(order).data, status=201)


class OrderDetailView(APIView):
    def get(self, request, order_number):
        order = get_object_or_404(
            Order.objects.prefetch_related("items"), order_number=order_number, user=request.user
        )
        return Response(OrderSerializer(order).data)


def _checkout_error(code, message, details=None):
    return Response({"code": code, "message": message, "details": details or {}}, status=409)
