"""
Demo: campaign orchestrator finds a slow-moving SKU (high stock, zero
recorded sales), proposes a discount campaign, and shows it staying
gated until a merchant explicitly approves it — plus a case where the
proposed discount is denied outright by policy.

Usage: python demo_campaign.py
"""

from audit import AuditLogger
from policy import PolicyEngine, PolicyConfig
from catalog import Catalog
from checkout import CheckoutAgent
from campaign import CampaignOrchestrator


if __name__ == "__main__":
    logger = AuditLogger()
    policy = PolicyEngine()
    catalog = Catalog()

    # Generate a little sales history first: sku_001 gets purchased,
    # sku_002 does not — so sku_002 (120 units in stock) should surface
    # as a slow mover.
    checkout = CheckoutAgent(catalog=catalog, policy=policy, logger=logger)
    checkout.purchase(product_id="sku_004", quantity=1, session_id="history_buyer")

    orchestrator = CampaignOrchestrator(catalog=catalog, policy=policy, logger=logger)

    print("=== Slow movers detected ===")
    slow_movers = orchestrator.find_slow_movers()
    for p in slow_movers:
        print(f"  - {p.id} | {p.name} | stock={p.stock} | margin={p.margin_percent}%")

    if not slow_movers:
        print("  (none found)")
    else:
        target = slow_movers[0]
        print(f"\n=== Proposing campaign for '{target.name}' ===")
        proposal = orchestrator.propose_campaign(target.id)
        print(f"Proposal: {proposal.discount_percent}% off — {proposal.reasoning}")
        print(f"Status before approval: {proposal.status}")

        print("\n=== Merchant reviews and approves ===")
        orchestrator.approve_campaign(proposal, approved=True)
        print(f"Status after approval: {proposal.status}")
        print(f"active_discount_for('{target.id}') = {orchestrator.active_discount_for(target.id)}%")

        print("\n--- Audit trail for this campaign ---")
        for entry in logger.trail_for(proposal.id):
            print(f"  {entry['agent']:20} | {entry['action']:18} | {entry['status']:10} | {entry['reasoning']}")

    print("\n=== A campaign proposal denied by policy (discount exceeds hard cap) ===")
    strict_policy = PolicyEngine(PolicyConfig(max_discount_percent=5.0))
    strict_orchestrator = CampaignOrchestrator(catalog=catalog, policy=strict_policy, logger=logger, default_campaign_discount=15.0)
    denied = strict_orchestrator.propose_campaign("sku_005")
    print(f"Proposal result: {denied}")  # None — denied outright, never reaches a human
