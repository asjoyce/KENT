"""
Standalone demo of the audit + policy layer, with no Razorpay or catalog
dependency yet. Run this to sanity-check the core before building the
catalog / checkout / upsell / campaign layers on top of it.

Usage: python demo_core.py
"""

from audit import AuditLogger, ActionStatus
from policy import PolicyEngine, Decision
import uuid


def run_transaction(logger: AuditLogger, policy: PolicyEngine, *, agent: str, amount: float, category: str, session_id: str):
    correlation_id = str(uuid.uuid4())

    # 1. Agent proposes the action
    logger.log(
        agent=agent,
        action="propose_transaction",
        reasoning=f"Buyer requested a purchase of amount {amount} in category '{category}'.",
        status=ActionStatus.PROPOSED,
        inputs={"amount": amount, "category": category},
        session_id=session_id,
        correlation_id=correlation_id,
    )

    # 2. Policy check (bounded + gated)
    decision = policy.check_transaction(amount=amount, category=category, session_id=session_id)

    if decision.decision == Decision.DENY:
        logger.log(
            agent="policy_engine",
            action="policy_check",
            reasoning=decision.reason,
            status=ActionStatus.REJECTED,
            inputs={"rule": decision.rule},
            session_id=session_id,
            correlation_id=correlation_id,
        )
        print(f"[DENIED] {decision.reason}")
        return

    if decision.decision == Decision.REQUIRE_APPROVAL:
        logger.log(
            agent="policy_engine",
            action="policy_check",
            reasoning=decision.reason,
            status=ActionStatus.GATED,
            inputs={"rule": decision.rule},
            session_id=session_id,
            correlation_id=correlation_id,
        )
        # In the real system this pauses for a human/merchant confirmation.
        # Simulating an approval here for the demo.
        logger.log(
            agent="merchant",
            action="approve_transaction",
            reasoning="Simulated merchant approval for demo purposes.",
            status=ActionStatus.APPROVED,
            session_id=session_id,
            correlation_id=correlation_id,
        )

    # 3. Execute (stand-in for the real Razorpay test-mode call)
    api_call = {"endpoint": "/v1/payments", "method": "POST", "params": {"amount": amount}}
    result = {"payment_id": f"pay_test_{uuid.uuid4().hex[:8]}", "status": "captured"}
    logger.log(
        agent=agent,
        action="charge_payment",
        reasoning="Policy check cleared; executing payment against Razorpay test-mode.",
        status=ActionStatus.EXECUTED,
        api_call=api_call,
        result=result,
        session_id=session_id,
        correlation_id=correlation_id,
    )
    policy.record_transaction(session_id)
    print(f"[EXECUTED] {result['payment_id']} for amount {amount}")


if __name__ == "__main__":
    logger = AuditLogger()
    policy = PolicyEngine()
    session = "demo_session_1"

    run_transaction(logger, policy, agent="checkout_agent", amount=499, category="electronics", session_id=session)
    run_transaction(logger, policy, agent="checkout_agent", amount=1500, category="electronics", session_id=session)
    run_transaction(logger, policy, agent="checkout_agent", amount=9999, category="electronics", session_id=session)

    print("\n--- Recent audit trail ---")
    for entry in logger.recent(limit=20):
        print(f"{entry['timestamp']} | {entry['agent']:16} | {entry['action']:20} | {entry['status']:10} | {entry['reasoning']}")
