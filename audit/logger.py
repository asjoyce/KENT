"""
Audit logging layer.

Every agent action that touches money, pricing, or the catalog must be
logged through here — not just "what happened" but "why". Each entry
captures: which agent acted, what it was given, what it decided, what
API call it made (if any), and the outcome.

Log format: JSON Lines (one JSON object per line) written to logs/audit.jsonl.
JSONL is used deliberately — it's append-only, crash-safe, and trivial to
tail/stream/render in a demo without parsing a whole file.
"""

import json
import os
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional


class ActionStatus(str, Enum):
    PROPOSED = "proposed"      # agent decided on an action, not yet executed
    GATED = "gated"            # blocked pending approval / confirmation
    APPROVED = "approved"      # gate cleared
    REJECTED = "rejected"      # policy or human rejected it
    EXECUTED = "executed"      # API call made, succeeded
    FAILED = "failed"          # API call made, failed
    RECOVERED = "recovered"    # failure was handled gracefully


class AuditLogger:
    def __init__(self, log_path: str = "logs/audit.jsonl"):
        self.log_path = log_path
        os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)

    def log(
        self,
        *,
        agent: str,
        action: str,
        reasoning: str,
        status: ActionStatus,
        inputs: Optional[dict[str, Any]] = None,
        api_call: Optional[dict[str, Any]] = None,
        result: Optional[dict[str, Any]] = None,
        session_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Write one audit entry and return it.

        agent: which agent/layer acted (e.g. "checkout_agent", "upsell_agent")
        action: short label for the action (e.g. "propose_upsell", "charge_payment")
        reasoning: human-readable explanation of *why* this action was chosen
        status: lifecycle stage of the action, see ActionStatus
        inputs: what the agent was given / read to make this decision
        api_call: the actual outbound call, if any (endpoint, method, params — no secrets)
        result: the outcome (response summary, error, etc.)
        correlation_id: pass the same id across proposed -> gated -> executed
                         entries for one logical action, so the trail can be
                         reconstructed and rendered as a single story.
        """
        entry = {
            "id": str(uuid.uuid4()),
            "correlation_id": correlation_id or str(uuid.uuid4()),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "agent": agent,
            "action": action,
            "reasoning": reasoning,
            "status": status.value if isinstance(status, ActionStatus) else status,
            "inputs": inputs or {},
            "api_call": api_call,
            "result": result,
            "session_id": session_id,
        }
        with open(self.log_path, "a") as f:
            f.write(json.dumps(entry) + "\n")
        return entry

    def trail_for(self, correlation_id: str) -> list[dict[str, Any]]:
        """Reconstruct the full story of one logical action, in order."""
        if not os.path.exists(self.log_path):
            return []
        entries = []
        with open(self.log_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                entry = json.loads(line)
                if entry.get("correlation_id") == correlation_id:
                    entries.append(entry)
        return sorted(entries, key=lambda e: e["timestamp"])

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """Most recent N entries, newest last — useful for a live demo view."""
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path) as f:
            lines = [line.strip() for line in f if line.strip()]
        return [json.loads(line) for line in lines[-limit:]]

    def all_entries(self) -> list[dict[str, Any]]:
        """Every entry ever logged, oldest first — used for analysis (e.g. sales history)."""
        if not os.path.exists(self.log_path):
            return []
        entries = []
        with open(self.log_path) as f:
            for line in f:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
        return sorted(entries, key=lambda e: e["timestamp"])
