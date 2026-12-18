"""Signals the orders app sends, so other apps can react without orders
importing them (orders may not import payments; see docs/ARCHITECTURE.md).
"""

from django.dispatch import Signal

# Sent inside the cancelling transaction, after the Order row is locked and
# its status re-checked, and before any Product row is locked, so receivers
# that lock Payment rows still follow the documented lock order. Arguments:
# order (the locked Order, status not yet changed) and reason (a CancelReason).
order_cancelling = Signal()
