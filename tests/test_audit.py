import sys
import os
import json
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from audit import AuditLogger, ActionStatus


def test_log_writes_jsonl_entry():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "audit.jsonl")
        logger = AuditLogger(log_path=path)
        entry = logger.log(
            agent="test_agent",
            action="do_thing",
            reasoning="because testing",
            status=ActionStatus.EXECUTED,
        )
        assert os.path.exists(path)
        with open(path) as f:
            line = f.readline()
        loaded = json.loads(line)
        assert loaded["id"] == entry["id"]
        assert loaded["agent"] == "test_agent"
        assert loaded["status"] == "executed"


def test_trail_for_reconstructs_correlated_entries():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "audit.jsonl")
        logger = AuditLogger(log_path=path)
        cid = "corr-123"
        logger.log(agent="a", action="propose", reasoning="r1", status=ActionStatus.PROPOSED, correlation_id=cid)
        logger.log(agent="b", action="approve", reasoning="r2", status=ActionStatus.APPROVED, correlation_id=cid)
        logger.log(agent="c", action="unrelated", reasoning="r3", status=ActionStatus.EXECUTED, correlation_id="other")

        trail = logger.trail_for(cid)
        assert len(trail) == 2
        assert trail[0]["action"] == "propose"
        assert trail[1]["action"] == "approve"


def test_recent_returns_limited_entries_in_order():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "audit.jsonl")
        logger = AuditLogger(log_path=path)
        for i in range(10):
            logger.log(agent="a", action=f"action_{i}", reasoning="r", status=ActionStatus.EXECUTED)

        recent = logger.recent(limit=3)
        assert len(recent) == 3
        assert recent[-1]["action"] == "action_9"


def test_all_entries_returns_everything_in_order():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "audit.jsonl")
        logger = AuditLogger(log_path=path)
        for i in range(5):
            logger.log(agent="a", action=f"action_{i}", reasoning="r", status=ActionStatus.EXECUTED)

        entries = logger.all_entries()
        assert len(entries) == 5
        assert entries[0]["action"] == "action_0"
        assert entries[-1]["action"] == "action_4"
