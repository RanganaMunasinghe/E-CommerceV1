"""PayHere Retrieval API client: look up payments for an order ID.

Written from https://support.payhere.lk/api-&-mobile-sdk/retrieval-api
(re-read 18 December 2026):

1. Authorization code = Base64("<App ID>:<App Secret>").
2. POST <base>/merchant/v1/oauth/token with "Authorization: Basic <code>"
   and grant_type=client_credentials; the answer has access_token.
3. GET <base>/merchant/v1/payment/search?order_id=<id> with
   "Authorization: Bearer <access_token>".
   Top-level status: 1 success, 0 pending, -1 no records, -2 declined.
   data[].status: RECEIVED, REFUND REQUESTED, REFUND PROCESSING, REFUNDED,
   CHARGEBACKED. One order ID may return several payments.

Limit: 20 requests in 10 seconds on /merchant/v1/. Live calls also need
PayHere to whitelist the server IP. Uses only the standard library, so the
project needs no new dependency. Credentials are never logged.
"""

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

SANDBOX_BASE = "https://sandbox.payhere.lk"
LIVE_BASE = "https://www.payhere.lk"
TIMEOUT_SECONDS = 10
# 20 requests per 10 seconds is one per 0.5 s; 0.6 s leaves a margin.
MIN_SECONDS_BETWEEN_REQUESTS = 0.6


class RetrievalError(Exception):
    """The lookup could not be completed. Never delays a stock release."""


def is_configured():
    return bool(settings.PAYHERE_APP_ID and settings.PAYHERE_APP_SECRET)


def _base():
    return SANDBOX_BASE if settings.PAYHERE_SANDBOX else LIVE_BASE


class RetrievalClient:
    def __init__(self):
        self._token = None
        self._last_request = 0.0

    def _throttle(self):
        wait = MIN_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _request(self, request):
        self._throttle()
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RetrievalError(f"HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise RetrievalError(type(exc).__name__) from None

    def _access_token(self):
        if self._token:
            return self._token
        code = base64.b64encode(f"{settings.PAYHERE_APP_ID}:{settings.PAYHERE_APP_SECRET}".encode()).decode()
        request = urllib.request.Request(
            f"{_base()}/merchant/v1/oauth/token",
            data=urllib.parse.urlencode({"grant_type": "client_credentials"}).encode(),
            headers={"Authorization": f"Basic {code}", "Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        body = self._request(request)
        token = body.get("access_token") if isinstance(body, dict) else None
        if not token:
            raise RetrievalError("No access token in the response")
        self._token = token
        return token

    def search(self, order_id):
        """Return the list of payments PayHere holds for this order ID (possibly empty)."""
        request = urllib.request.Request(
            f"{_base()}/merchant/v1/payment/search?{urllib.parse.urlencode({'order_id': order_id})}",
            headers={"Authorization": f"Bearer {self._access_token()}", "Content-Type": "application/json"},
            method="GET",
        )
        body = self._request(request)
        if not isinstance(body, dict):
            raise RetrievalError("Unexpected response")
        if body.get("status") == -1:
            return []
        if body.get("status") != 1:
            # 0 (pending), -2 (declined / authentication error) and anything else.
            raise RetrievalError(f"Lookup status {body.get('status')}")
        return body.get("data") or []
