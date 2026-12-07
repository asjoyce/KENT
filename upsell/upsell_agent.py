"""
Upsell & cross-sell agent.

Triggers after a successful checkout. Reads the catalog's co-purchase map
and per-item margin to propose a relevant add-on — never a random one —
and logs the *reason* it was chosen (co-purchase pattern + margin), which
is what makes this "explainable" rather than a black-box recommendation.

Any discount offered as part of the upsell is checked against
PolicyEngine.check_discount() before being shown — an upsell agent
proposing a bigger discount than policy allows is exactly the kind of
uncontrolled money action the "bounded and gated" bar exists to prevent.
"""

import uuid
from dataclasses import dataclass
from typing import Optional

from audit import AuditLogger, ActionStatus
from policy import PolicyEngine, Decision
from catalog import Catalog, Product


@dataclass
class UpsellOffer:
    product: Product
    discount_percent: float
    reasoning: str
    correlation_id: str

    @property
    def discounted_price(self) -> float:
        return round(self.product.price * (1 - self.discount_percent / 100), 2)


class UpsellAgent:
    def __init__(
        self,
        catalog: Optional[Catalog] = None,
        policy: Optional[PolicyEngine] = None,
        logger: Optional[AuditLogger] = None,
        default_discount_percent: float = 5.0,
    ):
        self.catalog = catalog or Catalog()
        self.policy = policy or PolicyEngine()
        self.logger = logger or AuditLogger()
        self.default_discount_percent = default_discount_percent

    def propose_upsell(self, *, purchased_product_id: str, session_id: str) -> Optional[UpsellOffer]:
        """
        Returns the single best upsell candidate for the item just purchased,
        or None if there's nothing suitable (no co-purchase data, or every
        candidate is out of stock).
        """
        correlation_id = str(uuid.uuid4())
        purchased = self.catalog.get_product(purchased_product_id)

        candidates = [
            p for p in self.catalog.co_purchased_with(purchased_product_id)
            if p.in_stock
        ]

        if not candidates:
            self.logger.log(
                agent="upsell_agent",
                action="propose_upsell",
                reasoning=f"No in-stock co-purchase candidates found for '{purchased.name}'; no upsell offered.",
                status=ActionStatus.REJECTED,
                inputs={"purchased_product_id": purchased_product_id},
                session_id=session_id,
                correlation_id=correlation_id,
            )
            return None

        # Rank by margin — highest-margin relevant item is the best upsell,
        # not just the first co-purchase match.
        best = max(candidates, key=lambda p: p.margin_percent)

        discount = min(self.default_discount_percent, best.max_discount_percent)
        decision = self.policy.check_discount(discount_percent=discount)

        if decision.decision == Decision.DENY:
            # Fall back to no discount rather than silently dropping the upsell.
            discount = 0.0
            reasoning_suffix = f" (requested discount denied by policy: {decision.reason}; offering at full price instead)"
        else:
            reasoning_suffix = ""

        reasoning = (
            f"'{best.name}' is frequently bought with '{purchased.name}' "
            f"and carries a {best.margin_percent}% margin (highest among {len(candidates)} in-stock candidates)."
            f"{reasoning_suffix}"
        )

        self.logger.log(
            agent="upsell_agent",
            action="propose_upsell",
            reasoning=reasoning,
            status=ActionStatus.PROPOSED,
            inputs={
                "purchased_product_id": purchased_product_id,
                "candidate_count": len(candidates),
                "chosen_product_id": best.id,
                "discount_percent": discount,
            },
            session_id=session_id,
            correlation_id=correlation_id,
        )

        return UpsellOffer(
            product=best,
            discount_percent=discount,
            reasoning=reasoning,
            correlation_id=correlation_id,
        )

    def record_outcome(self, offer: UpsellOffer, *, accepted: bool, session_id: str) -> None:
        """Call this once the buyer accepts or declines the offer — closes the loop for AOV tracking."""
        self.logger.log(
            agent="upsell_agent",
            action="upsell_outcome",
            reasoning=f"Buyer {'accepted' if accepted else 'declined'} the upsell of '{offer.product.name}'.",
            status=ActionStatus.EXECUTED if accepted else ActionStatus.REJECTED,
            inputs={"product_id": offer.product.id, "discount_percent": offer.discount_percent},
            session_id=session_id,
            correlation_id=offer.correlation_id,
        )
