"""
Thin wrapper around the Razorpay test-mode API.

If RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET are set (see .env.example), this
uses the real `razorpay` SDK against test-mode endpoints. If they're not
set — e.g. running this scaffold without credentials yet — it falls back
to MockRazorpayClient, which mimics the same interface and response shape
so the rest of the checkout agent doesn't need to know which one it's
talking to.

Swap to live test-mode: set the two env vars, nothing else changes.
"""

import os
import uuid
from abc import ABC, abstractmethod
from typing import Any


class RazorpayClientBase(ABC):
    @abstractmethod
    def create_order(self, amount: float, currency: str, receipt: str) -> dict[str, Any]:
        ...

    @abstractmethod
    def capture_payment(self, order_id: str, amount: float) -> dict[str, Any]:
        ...


class MockRazorpayClient(RazorpayClientBase):
    """
    Deterministic stand-in for Razorpay's test-mode API. Same response
    shape as the real SDK's relevant fields, so swapping clients later
    doesn't require touching the checkout agent.
    """

    def create_order(self, amount: float, currency: str, receipt: str) -> dict[str, Any]:
        return {
            "id": f"order_mock_{uuid.uuid4().hex[:12]}",
            "amount": int(amount * 100),  # Razorpay uses smallest currency unit (paise)
            "currency": currency,
            "receipt": receipt,
            "status": "created",
        }

    def capture_payment(self, order_id: str, amount: float) -> dict[str, Any]:
        return {
            "id": f"pay_mock_{uuid.uuid4().hex[:12]}",
            "order_id": order_id,
            "amount": int(amount * 100),
            "status": "captured",
        }


class RazorpayTestModeClient(RazorpayClientBase):
    """Real Razorpay SDK client, pointed at test-mode keys (rzp_test_...)."""

    def __init__(self, key_id: str, key_secret: str):
        import razorpay  # imported lazily so the mock path has no hard dependency
        self._client = razorpay.Client(auth=(key_id, key_secret))

    def create_order(self, amount: float, currency: str, receipt: str) -> dict[str, Any]:
        return self._client.order.create({
            "amount": int(amount * 100),
            "currency": currency,
            "receipt": receipt,
            "payment_capture": 1,
        })

    def capture_payment(self, order_id: str, amount: float) -> dict[str, Any]:
        # In live test-mode flow, capture happens client-side (checkout.js)
        # then is confirmed via webhook/payment ID. Exposed here for symmetry
        # with the mock and for server-initiated capture flows.
        return self._client.payment.capture(order_id, int(amount * 100))


def get_razorpay_client() -> RazorpayClientBase:
    key_id = os.environ.get("RAZORPAY_KEY_ID")
    key_secret = os.environ.get("RAZORPAY_KEY_SECRET")
    if key_id and key_secret and key_id != "rzp_test_xxxxxxxxxxxx":
        return RazorpayTestModeClient(key_id, key_secret)
    return MockRazorpayClient()
