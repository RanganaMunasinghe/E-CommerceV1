"""Admin API for orders: /api/v1/admin/orders/ and the daily-sales report
(see docs/ARCHITECTURE.md, "REST API"). API-key authenticated only; no
delete endpoint. Every write is recorded in the audit log.
"""

from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.authentication import ApiKeyAuthentication
from apps.accounts.permissions import require_scope
from apps.core.audit import record_for_api_key
from apps.orders import selectors, services
from apps.orders.models import Order
from apps.orders.serializers import AdminOrderSerializer, OrderStatusUpdateSerializer, _money_string


def _error(code, message, details=None, status=409):
    return Response({"code": code, "message": message, "details": details or {}}, status=status)


class AdminOrdersView(APIView):
    """GET: list orders, filterable by status, date range and a search term."""

    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [require_scope("orders:read")]

    def get(self, request):
        orders = selectors.filter_orders(
            status=request.query_params.get("status") or None,
            date_from=request.query_params.get("date_from") or None,
            date_to=request.query_params.get("date_to") or None,
            search=request.query_params.get("search") or None,
        )
        return Response(AdminOrderSerializer(orders, many=True).data)


class AdminOrderStatusView(APIView):
    """PATCH: move an order to a new status, following the staff transition
    rules (see docs/ARCHITECTURE.md, "Valid transitions"). Cancelling
    releases stock exactly once."""

    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [require_scope("orders:write")]

    def patch(self, request, order_number):
        order = get_object_or_404(Order, order_number=order_number)
        serializer = OrderStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data["status"]

        try:
            order = services.update_order_status(order, new_status, by=Order.CancelReason.STAFF)
        except services.InvalidTransition as exc:
            return _error(
                "invalid_transition",
                f"Cannot move this order from {exc.from_status} to {exc.to_status}.",
                details={"from": exc.from_status, "to": exc.to_status},
            )

        record_for_api_key(
            request.auth,
            action="order.status_changed",
            target_type="Order",
            target_id=order.order_number,
            details={"to": new_status},
        )
        return Response(AdminOrderSerializer(order).data)


class AdminDailySalesReportView(APIView):
    """GET /api/v1/admin/reports/daily-sales/?date=YYYY-MM-DD (default today)."""

    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [require_scope("reports:read")]

    def get(self, request):
        raw_date = request.query_params.get("date")
        if raw_date:
            try:
                day = date.fromisoformat(raw_date)
            except ValueError:
                return _error("invalid_date", "date must be in YYYY-MM-DD format.", status=400)
        else:
            day = None
        summary = selectors.daily_sales_summary(day)
        return Response(
            {
                "date": summary["date"].isoformat(),
                "order_count": summary["order_count"],
                "revenue": _money_string(summary["revenue"]),
                "currency": summary["currency"],
            }
        )
