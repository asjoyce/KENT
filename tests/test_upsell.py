import sys
import os
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from audit import AuditLogger
from policy import PolicyEngine, PolicyConfig
from catalog import Catalog
from upsell import UpsellAgent


def make_upsell(tmp_log_path, policy_config=None, default_discount=5.0):
    logger = AuditLogger(log_path=tmp_log_path)
    policy = PolicyEngine(policy_config)
    catalog = Catalog()
    return UpsellAgent(catalog=catalog, policy=policy, logger=logger, default_discount_percent=default_discount), logger


def test_proposes_highest_margin_in_stock_candidate():
    with tempfile.TemporaryDirectory() as tmp:
        upsell, logger = make_upsell(os.path.join(tmp, "audit.jsonl"))
        offer = upsell.propose_upsell(purchased_product_id="sku_001", session_id="s1")
        assert offer is not None
        # sku_001's co-purchase candidates are sku_002 (in stock) and sku_003 (out of stock)
        assert offer.product.id == "sku_002"


def test_excludes_out_of_stock_candidates():
    with tempfile.TemporaryDirectory() as tmp:
        upsell, logger = make_upsell(os.path.join(tmp, "audit.jsonl"))
        offer = upsell.propose_upsell(purchased_product_id="sku_001", session_id="s1")
        assert offer.product.id != "sku_003"  # sku_003 is the deliberate stock-out


def test_returns_none_when_no_co_purchase_data():
    with tempfile.TemporaryDirectory() as tmp:
        upsell, logger = make_upsell(os.path.join(tmp, "audit.jsonl"))
        offer = upsell.propose_upsell(purchased_product_id="sku_002", session_id="s1")
        assert offer is None


def test_discount_capped_by_product_max_discount():
    with tempfile.TemporaryDirectory() as tmp:
        # sku_002's max_discount_percent is 10; ask for more than that as default
        upsell, logger = make_upsell(os.path.join(tmp, "audit.jsonl"), default_discount=25.0)
        offer = upsell.propose_upsell(purchased_product_id="sku_001", session_id="s1")
        assert offer.discount_percent <= 10.0


def test_discount_falls_back_to_zero_when_policy_denies():
    with tempfile.TemporaryDirectory() as tmp:
        config = PolicyConfig(max_discount_percent=0.0)
        upsell, logger = make_upsell(os.path.join(tmp, "audit.jsonl"), policy_config=config)
        offer = upsell.propose_upsell(purchased_product_id="sku_001", session_id="s1")
        assert offer is not None
        assert offer.discount_percent == 0.0


def test_reasoning_is_logged_with_correlation_id():
    with tempfile.TemporaryDirectory() as tmp:
        upsell, logger = make_upsell(os.path.join(tmp, "audit.jsonl"))
        offer = upsell.propose_upsell(purchased_product_id="sku_001", session_id="s1")
        trail = logger.trail_for(offer.correlation_id)
        assert len(trail) == 1
        assert trail[0]["agent"] == "upsell_agent"
        assert "margin" in trail[0]["reasoning"]


def test_record_outcome_logs_acceptance():
    with tempfile.TemporaryDirectory() as tmp:
        upsell, logger = make_upsell(os.path.join(tmp, "audit.jsonl"))
        offer = upsell.propose_upsell(purchased_product_id="sku_001", session_id="s1")
        upsell.record_outcome(offer, accepted=True, session_id="s1")
        trail = logger.trail_for(offer.correlation_id)
        assert trail[-1]["action"] == "upsell_outcome"
        assert trail[-1]["status"] == "executed"


def test_discounted_price_calculation():
    with tempfile.TemporaryDirectory() as tmp:
        upsell, logger = make_upsell(os.path.join(tmp, "audit.jsonl"))
        offer = upsell.propose_upsell(purchased_product_id="sku_001", session_id="s1")
        expected = round(offer.product.price * (1 - offer.discount_percent / 100), 2)
        assert offer.discounted_price == expected
