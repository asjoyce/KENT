"""
Demo: upsell agent proposing an add-on after a successful checkout, and a
simple before/after average-order-value comparison to back the "grows
revenue" claim with a number rather than a vibe.

Usage: python demo_upsell.py
"""

from audit import AuditLogger
from policy import PolicyEngine
from catalog import Catalog
from checkout import CheckoutAgent
from upsell import UpsellAgent


def run_purchase_with_upsell(agent: CheckoutAgent, upsell: UpsellAgent, product_id: str, session_id: str, accept_upsell: bool):
    result = agent.purchase(product_id=product_id, quantity=1, session_id=session_id)
    if not result.success:
        return result, 0.0

    order_value = agent.catalog.get_product(product_id).price
    print(f"Purchased: {agent.catalog.get_product(product_id).name} — ₹{order_value}")

    if result.upsell_offer:
        offer = result.upsell_offer
        print(f"  Upsell offered: '{offer.product.name}' at ₹{offer.discounted_price} "
              f"({offer.discount_percent}% off) — reason: {offer.reasoning}")
        if accept_upsell:
            # accepting the upsell = a second purchase call for that product
            second = agent.purchase(product_id=offer.product.id, quantity=1, session_id=session_id)
            upsell.record_outcome(offer, accepted=second.success, session_id=session_id)
            if second.success:
                order_value += offer.discounted_price
                print(f"  Upsell accepted -> order value now ₹{order_value}")
        else:
            upsell.record_outcome(offer, accepted=False, session_id=session_id)
            print("  Upsell declined.")
    else:
        print("  No upsell offered (no suitable candidate).")

    return result, order_value


if __name__ == "__main__":
    logger = AuditLogger()
    catalog = Catalog()

    auto_approve = lambda reason, ctx: True  # demo stand-in for a real merchant/buyer confirm step

    print("=== Without upsell agent ===")
    policy_a = PolicyEngine()
    agent_a = CheckoutAgent(catalog=catalog, policy=policy_a, logger=logger, approval_callback=auto_approve)
    orders_without = []
    for i in range(3):
        result = agent_a.purchase(product_id="sku_001", quantity=1, session_id=f"buyer_no_upsell_{i}")
        if result.success:
            orders_without.append(agent_a.catalog.get_product("sku_001").price)
    aov_without = sum(orders_without) / len(orders_without)
    print(f"Average order value (no upsell): ₹{aov_without:.2f}\n")

    print("=== With upsell agent (buyers accept ~2/3 of the time) ===")
    policy_b = PolicyEngine()
    upsell = UpsellAgent(catalog=catalog, policy=policy_b, logger=logger)
    agent_b = CheckoutAgent(catalog=catalog, policy=policy_b, logger=logger, approval_callback=auto_approve, upsell_agent=upsell)
    orders_with = []
    accept_pattern = [True, True, False]
    for i, accept in enumerate(accept_pattern):
        _, value = run_purchase_with_upsell(agent_b, upsell, "sku_001", f"buyer_with_upsell_{i}", accept)
        orders_with.append(value)
    aov_with = sum(orders_with) / len(orders_with)
    print(f"\nAverage order value (with upsell): ₹{aov_with:.2f}")

    lift = ((aov_with - aov_without) / aov_without) * 100
    print(f"\nAOV lift from upsell agent: {lift:.1f}%")
