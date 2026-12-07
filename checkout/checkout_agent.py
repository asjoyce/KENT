"""
Conversational in-app checkout agent.

This is the seam where a buyer (human or an external AI agent) turns a
catalog lookup into an actual Razorpay test-mode transaction. Every step
is logged through AuditLogger and every money action passes through
PolicyEngine before it executes — nothing here calls Razorpay directly
without clearing the policy gate first.

Flow for one purchase request:
  1. resolve product from catalog
  2. check stock -> graceful failure if unavailable
  3. check policy (amount, category, session cap)
     - DENY -> reject, log, stop
     - REQUIRE_APPROVAL -> gate, wait for approval callback
     - ALLOW -> proceed
  4. create Razorpay order (test-mode or mock)
  5. capture payment
  6. record the transaction against the session's policy counter
"""

import uuid
from dataclasses import dataclass
from typing import Callable, Optional

from audit import AuditLogger, ActionStatus
from policy import PolicyEngine, Decision
from catalog import Catalog, CatalogError
from .razorpay_client import RazorpayClientBase, get_razorpay_client

if False:  # TYPE_CHECKING-style guard to avoid a hard import cycle at runtime
    from upsell import UpsellOffer


@dataclass
class PurchaseResult:
    success: bool
    message: str
    correlation_id: str
    payment_id: Optional[str] = None
    order_id: Optional[str] = None
    upsell_offer: Optional["UpsellOffer"] = None


class CheckoutAgent:
    def __init__(
        self,
        catalog: Optional[Catalog] = None,
        policy: Optional[PolicyEngine] = None,
        logger: Optional[AuditLogger] = None,
        razorpay_client: Optional[RazorpayClientBase] = None,
        approval_callback: Optional[Callable[[str, dict], bool]] = None,
        upsell_agent: Optional[object] = None,
    ):
        self.catalog = catalog or Catalog()
        self.policy = policy or PolicyEngine()
        self.logger = logger or AuditLogger()
        self.razorpay = razorpay_client or get_razorpay_client()
        # approval_callback(reason, context) -> bool. Defaults to auto-reject
        # (safer default than auto-approve) if a real UI hook isn't wired up.
        self.approval_callback = approval_callback or (lambda reason, context: False)
        # Optional UpsellAgent — imported lazily by callers to avoid a hard
        # dependency here; if provided, it's asked for an offer right after
        # a successful purchase.
        self.upsell_agent = upsell_agent

    def purchase(self, *, product_id: str, quantity: int, session_id: str) -> PurchaseResult:
        correlation_id = str(uuid.uuid4())

        self.logger.log(
            agent="checkout_agent",
            action="propose_purchase",
            reasoning=f"Buyer requested {quantity}x '{product_id}'.",
            status=ActionStatus.PROPOSED,
            inputs={"product_id": product_id, "quantity": quantity},
            session_id=session_id,
            correlation_id=correlation_id,
        )

        # --- Step 1 & 2: resolve product, check stock ---
        try:
            product = self.catalog.get_product(product_id)
        except CatalogError as e:
            return self._fail_gracefully(
                correlation_id, session_id, agent="checkout_agent",
                action="resolve_product", reasoning=str(e),
                message=f"Sorry, I couldn't find a product matching '{product_id}'.",
            )

        if not self.catalog.check_stock(product_id, quantity):
            return self._fail_gracefully(
                correlation_id, session_id, agent="checkout_agent",
                action="check_stock",
                reasoning=f"'{product.name}' has insufficient stock ({product.stock} available, {quantity} requested).",
                message=f"'{product.name}' is currently out of stock. "
                        f"Would you like me to suggest an alternative or notify you when it's back?",
            )

        amount = product.price * quantity

        # --- Step 3: policy check ---
        decision = self.policy.check_transaction(amount=amount, category=product.category, session_id=session_id)

        if decision.decision == Decision.DENY:
            self.logger.log(
                agent="policy_engine", action="policy_check", reasoning=decision.reason,
                status=ActionStatus.REJECTED, inputs={"rule": decision.rule, "amount": amount},
                session_id=session_id, correlation_id=correlation_id,
            )
            return PurchaseResult(
                success=False,
                message=f"Sorry, I can't complete this purchase: {decision.reason}",
                correlation_id=correlation_id,
            )

        if decision.decision == Decision.REQUIRE_APPROVAL:
            self.logger.log(
                agent="policy_engine", action="policy_check", reasoning=decision.reason,
                status=ActionStatus.GATED, inputs={"rule": decision.rule, "amount": amount},
                session_id=session_id, correlation_id=correlation_id,
            )
            approved = self.approval_callback(decision.reason, {"product": product.name, "amount": amount})
            self.logger.log(
                agent="merchant_or_buyer", action="approve_purchase",
                reasoning="Approval callback result." if approved else "Approval callback declined or unavailable.",
                status=ActionStatus.APPROVED if approved else ActionStatus.REJECTED,
                session_id=session_id, correlation_id=correlation_id,
            )
            if not approved:
                return PurchaseResult(
                    success=False,
                    message=f"This purchase (₹{amount}) needs explicit approval before it can proceed, "
                            f"and wasn't approved.",
                    correlation_id=correlation_id,
                )

        # --- Step 4 & 5: execute against Razorpay (test-mode or mock) ---
        try:
            order = self.razorpay.create_order(amount=amount, currency="INR", receipt=correlation_id)
            payment = self.razorpay.capture_payment(order["id"], amount=amount)
        except Exception as e:  # network/API failure — graceful handling, not a crash
            return self._fail_gracefully(
                correlation_id, session_id, agent="checkout_agent",
                action="razorpay_call", reasoning=f"Razorpay call failed: {e}",
                message="Something went wrong processing the payment. No charge was made — please try again.",
            )

        self.logger.log(
            agent="checkout_agent",
            action="execute_purchase",
            reasoning=f"Policy cleared; order and payment created for '{product.name}' x{quantity}.",
            status=ActionStatus.EXECUTED,
            api_call={"endpoint": "orders.create + payments.capture", "amount": amount},
            result=payment,
            session_id=session_id,
            correlation_id=correlation_id,
        )
        self.policy.record_transaction(session_id)

        upsell_offer = None
        if self.upsell_agent is not None:
            upsell_offer = self.upsell_agent.propose_upsell(
                purchased_product_id=product_id, session_id=session_id
            )

        return PurchaseResult(
            success=True,
            message=f"Purchased {quantity}x '{product.name}' for ₹{amount}.",
            correlation_id=correlation_id,
            payment_id=payment["id"],
            order_id=order["id"],
            upsell_offer=upsell_offer,
        )

    def _fail_gracefully(self, correlation_id, session_id, *, agent, action, reasoning, message) -> PurchaseResult:
        self.logger.log(
            agent=agent, action=action, reasoning=reasoning,
            status=ActionStatus.FAILED, session_id=session_id, correlation_id=correlation_id,
        )
        self.logger.log(
            agent=agent, action=f"{action}_recovery",
            reasoning="Returned a clear, non-crashing response to the buyer instead of failing silently.",
            status=ActionStatus.RECOVERED, session_id=session_id, correlation_id=correlation_id,
        )
        return PurchaseResult(success=False, message=message, correlation_id=correlation_id)
