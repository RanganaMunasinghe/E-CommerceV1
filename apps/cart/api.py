"""Cart API: GET /api/v1/cart/, POST /api/v1/cart/items/, PATCH and DELETE
/api/v1/cart/items/<id>/. Session-authenticated, guests included; CSRF is
required for every unsafe method (see apps.cart.authentication)."""

from django.conf import settings
from django.http import Http404
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cart import services
from apps.cart.authentication import CartSessionAuthentication
from apps.cart.serializers import AddItemSerializer, CartSerializer, UpdateItemSerializer
from apps.core.models import SiteSettings
from apps.core.throttling import CartWriteThrottle


def _cart_context():
    shop = SiteSettings.load()
    return {"currency": shop.currency, "low_stock_threshold": shop.low_stock_threshold,
            "reservation_minutes": settings.CART_RESERVATION_MINUTES}


def _empty_cart_data():
    """What an empty, not-yet-created cart looks like. Reading never creates one."""
    context = _cart_context()
    return {
        "id": None,
        "currency": context["currency"],
        "items": [],
        "item_count": 0,
        "subtotal": "0.00",
        "reservation_minutes": context["reservation_minutes"],
    }


def _out_of_stock(available):
    return Response(
        {"code": "out_of_stock", "message": f"Only {available} unit(s) available.", "details": {"available": available}},
        status=409,
    )


def _reservation_expired():
    return Response(
        {
            "code": "reservation_expired",
            "message": "This hold has expired. Remove the item and add it again.",
            "details": {},
        },
        status=409,
    )


class CartView(APIView):
    authentication_classes = [CartSessionAuthentication]
    permission_classes = [AllowAny]

    def get(self, request):
        cart = services.get_cart(request)
        if cart is None:
            return Response(_empty_cart_data())
        return Response(CartSerializer(cart, context=_cart_context()).data)


class CartItemsView(APIView):
    authentication_classes = [CartSessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [CartWriteThrottle]

    def post(self, request):
        serializer = AddItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cart = services.get_or_create_cart(request)
        try:
            services.add_item(
                cart,
                serializer.validated_data["product_id"],
                serializer.validated_data["quantity"],
                user=request.user if request.user.is_authenticated else None,
            )
        except services.OutOfStock as exc:
            return _out_of_stock(exc.available)
        return Response(CartSerializer(cart, context=_cart_context()).data, status=201)


class CartItemDetailView(APIView):
    authentication_classes = [CartSessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [CartWriteThrottle]

    def patch(self, request, item_id):
        serializer = UpdateItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cart = services.get_cart(request)
        if cart is None:
            raise Http404("No CartItem matches the given query.")
        try:
            services.update_item(
                cart,
                item_id,
                serializer.validated_data["quantity"],
                user=request.user if request.user.is_authenticated else None,
            )
        except services.OutOfStock as exc:
            return _out_of_stock(exc.available)
        except services.ReservationExpired:
            return _reservation_expired()
        return Response(CartSerializer(cart, context=_cart_context()).data)

    def delete(self, request, item_id):
        cart = services.get_cart(request)
        if cart is None:
            raise Http404("No CartItem matches the given query.")
        services.remove_item(cart, item_id, user=request.user if request.user.is_authenticated else None)
        return Response(CartSerializer(cart, context=_cart_context()).data)
