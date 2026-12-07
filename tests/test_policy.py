import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from policy import PolicyEngine, PolicyConfig, Decision


def test_auto_allow_under_ceiling():
    engine = PolicyEngine()
    result = engine.check_transaction(amount=500, category="electronics", session_id="s1")
    assert result.decision == Decision.ALLOW


def test_requires_approval_between_ceiling_and_cap():
    engine = PolicyEngine()
    result = engine.check_transaction(amount=2000, category="electronics", session_id="s1")
    assert result.decision == Decision.REQUIRE_APPROVAL


def test_denies_over_hard_cap():
    engine = PolicyEngine()
    result = engine.check_transaction(amount=99999, category="electronics", session_id="s1")
    assert result.decision == Decision.DENY
    assert result.rule == "max_transaction_amount"


def test_denies_disallowed_category():
    config = PolicyConfig(allowed_categories=["groceries"])
    engine = PolicyEngine(config)
    result = engine.check_transaction(amount=100, category="electronics", session_id="s1")
    assert result.decision == Decision.DENY
    assert result.rule == "category_allow_list"


def test_denies_over_session_transaction_cap():
    config = PolicyConfig(max_transactions_per_session=1)
    engine = PolicyEngine(config)
    engine.record_transaction("s1")
    result = engine.check_transaction(amount=100, category="electronics", session_id="s1")
    assert result.decision == Decision.DENY
    assert result.rule == "max_transactions_per_session"


def test_kill_switch_blocks_everything():
    config = PolicyConfig(kill_switch=True)
    engine = PolicyEngine(config)
    result = engine.check_transaction(amount=1, category="electronics", session_id="s1")
    assert result.decision == Decision.DENY
    assert result.rule == "kill_switch"


def test_discount_auto_allow():
    engine = PolicyEngine()
    result = engine.check_discount(discount_percent=5)
    assert result.decision == Decision.ALLOW


def test_discount_requires_approval():
    engine = PolicyEngine()
    result = engine.check_discount(discount_percent=15)
    assert result.decision == Decision.REQUIRE_APPROVAL


def test_discount_denied_over_cap():
    engine = PolicyEngine()
    result = engine.check_discount(discount_percent=50)
    assert result.decision == Decision.DENY
