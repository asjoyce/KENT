"""
End-to-end checkout demo: an AI buyer completes a purchase against
Razorpay test-mode (or the mock client, if no keys are set), with the
full audit trail printed at the end.

Usage: python demo_checkout.py
"""

from audit import AuditLogger
from policy import PolicyEngine
from catalog import Catalog
from checkout import CheckoutAgent


def print_trail(logger: AuditLogger, correlation_id: str, label: str):
    print(f"\n--- Audit trail: {label} ---")
    for entry in logger.trail_for(correlation_id):
        print(f"  {entry['agent']:16} | {entry['action']:20} | {entry['status']:10} | {entry['reasoning']}")


if __name__ == "__main__":
    logger = AuditLogger()
    policy = PolicyEngine()
    catalog = Catalog()

    # Approval callback: auto-approves anything under ₹3000 for this demo,
    # simulating a merchant/buyer confirmation step in a real UI.
    def demo_approval(reason: str, context: dict) -> bool:
        print(f"  [approval requested] {reason} -> context={context}")
        return context["amount"] < 3000

    agent = CheckoutAgent(catalog=catalog, policy=policy, logger=logger, approval_callback=demo_approval)

    print("=== Scenario 1: normal purchase, well within limits ===")
    result = agent.purchase(product_id="sku_002", quantity=1, session_id="buyer_1")
    print(f"Result: success={result.success} | {result.message}")
    print_trail(logger, result.correlation_id, "successful purchase")

    print("\n=== Scenario 2: purchase requiring approval (auto-approved by demo callback) ===")
    result = agent.purchase(product_id="sku_001", quantity=1, session_id="buyer_1")
    print(f"Result: success={result.success} | {result.message}")
    print_trail(logger, result.correlation_id, "gated then approved purchase")

    print("\n=== Scenario 3: staged graceful failure — out of stock ===")
    result = agent.purchase(product_id="sku_003", quantity=1, session_id="buyer_1")
    print(f"Result: success={result.success} | {result.message}")
    print_trail(logger, result.correlation_id, "graceful failure: out of stock")

    print("\n=== Scenario 4: unknown product id ===")
    result = agent.purchase(product_id="sku_999", quantity=1, session_id="buyer_1")
    print(f"Result: success={result.success} | {result.message}")
    print_trail(logger, result.correlation_id, "graceful failure: unknown product")

    print("\n=== Scenario 5: purchase over the hard cap — denied ===")
    result = agent.purchase(product_id="sku_005", quantity=10, session_id="buyer_1")
    print(f"Result: success={result.success} | {result.message}")
    print_trail(logger, result.correlation_id, "denied: over hard cap")
