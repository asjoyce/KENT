import sys
import os
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from audit import AuditLogger
from policy import PolicyEngine, PolicyConfig
from catalog import Catalog
from checkout import CheckoutAgent, MockRazorpayClient
from upsell import UpsellAgent


def make_agent(tmp_log_path, policy_config=None, approval_callback=None):
    logger = AuditLogger(log_path=tmp_log_path)
    policy = PolicyEngine(policy_config)
    catalog = Catalog()
    return CheckoutAgent(
        catalog=catalog,
        policy=policy,
        logger=logger,
        razorpay_client=MockRazorpayClient(),
        approval_callback=approval_callback,
    ), logger


def test_successful_purchase_within_auto_approve_ceiling():
    with tempfile.TemporaryDirectory() as tmp:
        agent, logger = make_agent(os.path.join(tmp, "audit.jsonl"))
        result = agent.purchase(product_id="sku_002", quantity=1, session_id="s1")
        assert result.success is True
        assert result.payment_id is not None
        trail = logger.trail_for(result.correlation_id)
        statuses = [e["status"] for e in trail]
        assert "executed" in statuses


def test_purchase_requiring_approval_succeeds_when_approved():
    with tempfile.TemporaryDirectory() as tmp:
        agent, logger = make_agent(
            os.path.join(tmp, "audit.jsonl"),
            approval_callback=lambda reason, ctx: True,
        )
        result = agent.purchase(product_id="sku_001", quantity=1, session_id="s1")
        assert result.success is True
        trail = logger.trail_for(result.correlation_id)
        statuses = [e["status"] for e in trail]
        assert "gated" in statuses
        assert "approved" in statuses
        assert "executed" in statuses


def test_purchase_requiring_approval_fails_when_rejected():
    with tempfile.TemporaryDirectory() as tmp:
        agent, logger = make_agent(
            os.path.join(tmp, "audit.jsonl"),
            approval_callback=lambda reason, ctx: False,
        )
        result = agent.purchase(product_id="sku_001", quantity=1, session_id="s1")
        assert result.success is False
        assert "approval" in result.message.lower() or "approved" in result.message.lower()


def test_out_of_stock_fails_gracefully_not_with_exception():
    with tempfile.TemporaryDirectory() as tmp:
        agent, logger = make_agent(os.path.join(tmp, "audit.jsonl"))
        result = agent.purchase(product_id="sku_003", quantity=1, session_id="s1")
        assert result.success is False
        assert "out of stock" in result.message.lower()
        trail = logger.trail_for(result.correlation_id)
        statuses = [e["status"] for e in trail]
        assert "failed" in statuses
        assert "recovered" in statuses


def test_unknown_product_fails_gracefully():
    with tempfile.TemporaryDirectory() as tmp:
        agent, logger = make_agent(os.path.join(tmp, "audit.jsonl"))
        result = agent.purchase(product_id="does_not_exist", quantity=1, session_id="s1")
        assert result.success is False
        assert "couldn't find" in result.message.lower()


def test_purchase_over_hard_cap_is_denied_not_charged():
    with tempfile.TemporaryDirectory() as tmp:
        agent, logger = make_agent(os.path.join(tmp, "audit.jsonl"))
        result = agent.purchase(product_id="sku_005", quantity=10, session_id="s1")
        assert result.success is False
        assert result.payment_id is None


def test_successful_purchase_triggers_upsell_offer_when_wired_in():
    with tempfile.TemporaryDirectory() as tmp:
        log_path = os.path.join(tmp, "audit.jsonl")
        logger = AuditLogger(log_path=log_path)
        policy = PolicyEngine()
        catalog = Catalog()
        upsell = UpsellAgent(catalog=catalog, policy=policy, logger=logger)
        agent = CheckoutAgent(
            catalog=catalog, policy=policy, logger=logger,
            razorpay_client=MockRazorpayClient(), upsell_agent=upsell,
            approval_callback=lambda reason, ctx: True,
        )
        result = agent.purchase(product_id="sku_001", quantity=1, session_id="s1")
        assert result.success is True
        assert result.upsell_offer is not None
        assert result.upsell_offer.product.id == "sku_002"


def test_purchase_without_upsell_agent_has_no_offer():
    with tempfile.TemporaryDirectory() as tmp:
        agent, logger = make_agent(os.path.join(tmp, "audit.jsonl"), approval_callback=lambda reason, ctx: True)
        result = agent.purchase(product_id="sku_001", quantity=1, session_id="s1")
        assert result.success is True
        assert result.upsell_offer is None


def test_session_transaction_cap_blocks_after_limit():
    with tempfile.TemporaryDirectory() as tmp:
        config = PolicyConfig(max_transactions_per_session=1)
        agent, logger = make_agent(os.path.join(tmp, "audit.jsonl"), policy_config=config)
        first = agent.purchase(product_id="sku_002", quantity=1, session_id="s1")
        second = agent.purchase(product_id="sku_004", quantity=1, session_id="s1")
        assert first.success is True
        assert second.success is False
