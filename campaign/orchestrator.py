"""
Campaign orchestrator.

Runs outside the live checkout flow: looks at catalog stock/margin plus
actual sales history in the audit log, and proposes a campaign (a
discount, primarily) for products that look slow-moving. This is the
most sensitive layer in the whole stack — a campaign changes pricing for
every future buyer, not just one transaction — so unlike checkout's
soft-ceiling auto-approve, EVERY campaign proposal requires an explicit
merchant approval before it can go live, regardless of how small the
discount is. Policy DENY still applies on top of that: a campaign
proposing more than the hard discount cap is rejected outright, no
approval prompt shown.
"""

import uuid
from dataclasses import dataclass, field
from typing import Optional

from audit import AuditLogger, ActionStatus
from policy import PolicyEngine, Decision
from catalog import Catalog, Product


@dataclass
class CampaignProposal:
    id: str
    product: Product
    discount_percent: float
    reasoning: str
    status: str = "proposed"  # proposed -> live | rejected


class CampaignOrchestrator:
    def __init__(
        self,
        catalog: Optional[Catalog] = None,
        policy: Optional[PolicyEngine] = None,
        logger: Optional[AuditLogger] = None,
        slow_mover_stock_threshold: int = 40,
        default_campaign_discount: float = 15.0,
    ):
        self.catalog = catalog or Catalog()
        self.policy = policy or PolicyEngine()
        self.logger = logger or AuditLogger()
        self.slow_mover_stock_threshold = slow_mover_stock_threshold
        self.default_campaign_discount = default_campaign_discount
        self._live_campaigns: dict[str, CampaignProposal] = {}

    def _sales_counts(self) -> dict[str, int]:
        """
        Count executed purchases per product by cross-referencing the
        propose_purchase entry (which carries product_id) with any
        execute_purchase entry sharing the same correlation_id.
        """
        entries = self.logger.all_entries()
        by_correlation: dict[str, list[dict]] = {}
        for e in entries:
            by_correlation.setdefault(e["correlation_id"], []).append(e)

        counts: dict[str, int] = {}
        for group in by_correlation.values():
            product_id = None
            executed = False
            for e in group:
                if e.get("action") == "propose_purchase":
                    product_id = e.get("inputs", {}).get("product_id")
                if e.get("action") == "execute_purchase" and e.get("status") == "executed":
                    executed = True
            if product_id and executed:
                counts[product_id] = counts.get(product_id, 0) + 1
        return counts

    def find_slow_movers(self) -> list[Product]:
        """
        High stock + few or no recorded sales = campaign candidate.
        Excludes fully out-of-stock items — that's a restocking problem,
        not a demand problem.
        """
        sales = self._sales_counts()
        candidates = [
            p for p in self.catalog.all_products()
            if p.in_stock and p.stock >= self.slow_mover_stock_threshold and sales.get(p.id, 0) == 0
        ]
        return sorted(candidates, key=lambda p: p.stock, reverse=True)

    def propose_campaign(self, product_id: str) -> Optional[CampaignProposal]:
        product = self.catalog.get_product(product_id)
        sales = self._sales_counts().get(product_id, 0)
        campaign_id = str(uuid.uuid4())

        discount = min(self.default_campaign_discount, product.max_discount_percent)
        decision = self.policy.check_discount(discount_percent=discount)

        if decision.decision == Decision.DENY:
            self.logger.log(
                agent="campaign_orchestrator",
                action="propose_campaign",
                reasoning=f"Proposed {discount}% campaign on '{product.name}' denied by policy: {decision.reason}",
                status=ActionStatus.REJECTED,
                inputs={"product_id": product_id, "discount_percent": discount},
                correlation_id=campaign_id,
            )
            return None

        reasoning = (
            f"'{product.name}' has {product.stock} units in stock and {sales} recorded sale(s) — "
            f"flagged as a slow mover. Proposing a {discount}% bundle/discount campaign to move stock."
        )

        proposal = CampaignProposal(id=campaign_id, product=product, discount_percent=discount, reasoning=reasoning)

        # Every campaign is gated regardless of policy's own soft/hard ceiling —
        # it affects all future buyers, not one transaction, so it always
        # needs an explicit merchant decision before going live.
        self.logger.log(
            agent="campaign_orchestrator",
            action="propose_campaign",
            reasoning=reasoning,
            status=ActionStatus.GATED,
            inputs={"product_id": product_id, "discount_percent": discount, "stock": product.stock, "sales": sales},
            correlation_id=campaign_id,
        )
        return proposal

    def approve_campaign(self, proposal: CampaignProposal, *, approved: bool, approver: str = "merchant") -> CampaignProposal:
        if approved:
            proposal.status = "live"
            self._live_campaigns[proposal.id] = proposal
            self.logger.log(
                agent=approver,
                action="approve_campaign",
                reasoning=f"Approved {proposal.discount_percent}% campaign on '{proposal.product.name}'; campaign is now live.",
                status=ActionStatus.EXECUTED,
                inputs={"campaign_id": proposal.id},
                correlation_id=proposal.id,
            )
        else:
            proposal.status = "rejected"
            self.logger.log(
                agent=approver,
                action="approve_campaign",
                reasoning=f"Declined the {proposal.discount_percent}% campaign on '{proposal.product.name}'.",
                status=ActionStatus.REJECTED,
                inputs={"campaign_id": proposal.id},
                correlation_id=proposal.id,
            )
        return proposal

    def active_discount_for(self, product_id: str) -> float:
        """
        What checkout/upsell would apply if they consulted live campaigns —
        0.0 if none. Not wired into CheckoutAgent automatically in this
        scaffold; exposed here as the integration point.
        """
        for campaign in self._live_campaigns.values():
            if campaign.product.id == product_id and campaign.status == "live":
                return campaign.discount_percent
        return 0.0
