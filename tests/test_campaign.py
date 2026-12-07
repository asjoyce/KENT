import sys
import os
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from audit import AuditLogger
from policy import PolicyEngine, PolicyConfig
from catalog import Catalog
from checkout import CheckoutAgent
from campaign import CampaignOrchestrator


def make_orchestrator(tmp_log_path, policy_config=None, **kwargs):
    logger = AuditLogger(log_path=tmp_log_path)
    policy = PolicyEngine(policy_config)
    catalog = Catalog()
    return CampaignOrchestrator(catalog=catalog, policy=policy, logger=logger, **kwargs), logger, policy, catalog


def test_finds_high_stock_zero_sales_as_slow_mover():
    with tempfile.TemporaryDirectory() as tmp:
        orchestrator, logger, policy, catalog = make_orchestrator(os.path.join(tmp, "audit.jsonl"))
        slow_movers = orchestrator.find_slow_movers()
        ids = {p.id for p in slow_movers}
        assert "sku_002" in ids  # 120 in stock, never purchased


def test_excludes_product_with_recorded_sale():
    with tempfile.TemporaryDirectory() as tmp:
        log_path = os.path.join(tmp, "audit.jsonl")
        logger = AuditLogger(log_path=log_path)
        policy = PolicyEngine()
        catalog = Catalog()
        checkout = CheckoutAgent(catalog=catalog, policy=policy, logger=logger)
        checkout.purchase(product_id="sku_002", quantity=1, session_id="s1")

        orchestrator = CampaignOrchestrator(catalog=catalog, policy=policy, logger=logger)
        slow_movers = orchestrator.find_slow_movers()
        ids = {p.id for p in slow_movers}
        assert "sku_002" not in ids


def test_excludes_out_of_stock_products():
    with tempfile.TemporaryDirectory() as tmp:
        orchestrator, logger, policy, catalog = make_orchestrator(
            os.path.join(tmp, "audit.jsonl"), slow_mover_stock_threshold=0
        )
        slow_movers = orchestrator.find_slow_movers()
        ids = {p.id for p in slow_movers}
        assert "sku_003" not in ids  # deliberately out of stock


def test_propose_campaign_starts_gated_not_live():
    with tempfile.TemporaryDirectory() as tmp:
        orchestrator, logger, policy, catalog = make_orchestrator(os.path.join(tmp, "audit.jsonl"))
        proposal = orchestrator.propose_campaign("sku_002")
        assert proposal.status == "proposed"
        assert orchestrator.active_discount_for("sku_002") == 0.0


def test_propose_campaign_denied_by_policy_returns_none():
    with tempfile.TemporaryDirectory() as tmp:
        config = PolicyConfig(max_discount_percent=5.0)
        orchestrator, logger, policy, catalog = make_orchestrator(
            os.path.join(tmp, "audit.jsonl"), policy_config=config, default_campaign_discount=20.0
        )
        proposal = orchestrator.propose_campaign("sku_002")
        assert proposal is None


def test_approve_campaign_goes_live():
    with tempfile.TemporaryDirectory() as tmp:
        orchestrator, logger, policy, catalog = make_orchestrator(os.path.join(tmp, "audit.jsonl"))
        proposal = orchestrator.propose_campaign("sku_002")
        orchestrator.approve_campaign(proposal, approved=True)
        assert proposal.status == "live"
        assert orchestrator.active_discount_for("sku_002") == proposal.discount_percent


def test_reject_campaign_stays_inactive():
    with tempfile.TemporaryDirectory() as tmp:
        orchestrator, logger, policy, catalog = make_orchestrator(os.path.join(tmp, "audit.jsonl"))
        proposal = orchestrator.propose_campaign("sku_002")
        orchestrator.approve_campaign(proposal, approved=False)
        assert proposal.status == "rejected"
        assert orchestrator.active_discount_for("sku_002") == 0.0


def test_campaign_discount_capped_by_product_max_discount():
    with tempfile.TemporaryDirectory() as tmp:
        # sku_002's max_discount_percent is 10, well under the 30% default here
        orchestrator, logger, policy, catalog = make_orchestrator(
            os.path.join(tmp, "audit.jsonl"), default_campaign_discount=30.0
        )
        proposal = orchestrator.propose_campaign("sku_002")
        assert proposal.discount_percent <= 10.0


def test_full_trail_reconstructable_by_campaign_id():
    with tempfile.TemporaryDirectory() as tmp:
        orchestrator, logger, policy, catalog = make_orchestrator(os.path.join(tmp, "audit.jsonl"))
        proposal = orchestrator.propose_campaign("sku_002")
        orchestrator.approve_campaign(proposal, approved=True)
        trail = logger.trail_for(proposal.id)
        actions = [e["action"] for e in trail]
        assert actions == ["propose_campaign", "approve_campaign"]
