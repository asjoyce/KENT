"""
Policy engine — the "bounded and gated" layer.

Rules live here as code, not as instructions to an LLM. An agent can
*propose* anything; only this module decides whether it's allowed to
actually execute. Every check returns a PolicyDecision so the caller can
log exactly which rule fired.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Decision(str, Enum):
    ALLOW = "allow"                  # under all limits, no gate needed
    REQUIRE_APPROVAL = "require_approval"  # within hard bounds, but needs a human/merchant confirm
    DENY = "deny"                    # violates a hard bound, never executes


@dataclass
class PolicyConfig:
    # Hard bounds — violating these is an automatic DENY, no override.
    max_transaction_amount: float = 5000.0          # in smallest test-mode currency unit context (e.g. INR)
    max_transactions_per_session: int = 5
    max_discount_percent: float = 20.0
    allowed_categories: list[str] = field(default_factory=lambda: ["all"])  # "all" = no restriction

    # Soft bounds — under these, auto-allow; at/above, require explicit approval.
    auto_approve_transaction_ceiling: float = 1000.0
    auto_approve_discount_ceiling: float = 10.0

    kill_switch: bool = False  # flip true to hard-stop all money actions immediately


@dataclass
class PolicyDecision:
    decision: Decision
    reason: str
    rule: str


class PolicyEngine:
    def __init__(self, config: Optional[PolicyConfig] = None):
        self.config = config or PolicyConfig()
        self._session_tx_counts: dict[str, int] = {}

    def check_transaction(
        self, *, amount: float, category: str, session_id: str
    ) -> PolicyDecision:
        cfg = self.config

        if cfg.kill_switch:
            return PolicyDecision(Decision.DENY, "Kill switch is active — all money actions halted.", "kill_switch")

        if amount > cfg.max_transaction_amount:
            return PolicyDecision(
                Decision.DENY,
                f"Amount {amount} exceeds hard cap {cfg.max_transaction_amount}.",
                "max_transaction_amount",
            )

        if cfg.allowed_categories != ["all"] and category not in cfg.allowed_categories:
            return PolicyDecision(
                Decision.DENY,
                f"Category '{category}' is not in the allow-list {cfg.allowed_categories}.",
                "category_allow_list",
            )

        count = self._session_tx_counts.get(session_id, 0)
        if count >= cfg.max_transactions_per_session:
            return PolicyDecision(
                Decision.DENY,
                f"Session {session_id} has hit the per-session transaction cap ({cfg.max_transactions_per_session}).",
                "max_transactions_per_session",
            )

        if amount > cfg.auto_approve_transaction_ceiling:
            return PolicyDecision(
                Decision.REQUIRE_APPROVAL,
                f"Amount {amount} is within bounds but above the auto-approve ceiling "
                f"({cfg.auto_approve_transaction_ceiling}) — needs explicit confirmation.",
                "auto_approve_transaction_ceiling",
            )

        return PolicyDecision(Decision.ALLOW, "Within all bounds — auto-approved.", "auto_allow")

    def check_discount(self, *, discount_percent: float) -> PolicyDecision:
        cfg = self.config

        if cfg.kill_switch:
            return PolicyDecision(Decision.DENY, "Kill switch is active — all money actions halted.", "kill_switch")

        if discount_percent > cfg.max_discount_percent:
            return PolicyDecision(
                Decision.DENY,
                f"Discount {discount_percent}% exceeds hard cap {cfg.max_discount_percent}%.",
                "max_discount_percent",
            )

        if discount_percent > cfg.auto_approve_discount_ceiling:
            return PolicyDecision(
                Decision.REQUIRE_APPROVAL,
                f"Discount {discount_percent}% is within bounds but above the auto-approve "
                f"ceiling ({cfg.auto_approve_discount_ceiling}%) — needs merchant confirmation.",
                "auto_approve_discount_ceiling",
            )

        return PolicyDecision(Decision.ALLOW, "Within all bounds — auto-approved.", "auto_allow")

    def record_transaction(self, session_id: str) -> None:
        """Call this only after a transaction actually executes."""
        self._session_tx_counts[session_id] = self._session_tx_counts.get(session_id, 0) + 1
