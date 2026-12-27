"""Unit tests for Vitta Monitor watchdog (fresh, stale, missing, cooldown, recovery, 3d escalation)."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from watchdog.check_heartbeat import decide_notification, evaluate_heartbeat


class TestWatchdog(unittest.TestCase):
    def test_fresh_heartbeat_passes(self) -> None:
        status = {"last_heartbeat": {"job": "engine_daily_shadow", "status": "ok", "ts": "2026-12-21T08:00:00Z"}}
        now = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
        res = evaluate_heartbeat(status, max_age_hours=26.0, now_utc=now)
        self.assertTrue(res["healthy"])
        self.assertEqual(res["age_hours"], 4.0)

    def test_stale_heartbeat_triggers_alert(self) -> None:
        status = {"last_heartbeat": {"job": "engine_daily_shadow", "status": "ok", "ts": "2026-12-20T00:00:00Z"}}
        now = datetime(2026, 12, 21, 6, 0, 0, tzinfo=timezone.utc)
        res = evaluate_heartbeat(status, max_age_hours=26.0, now_utc=now)
        self.assertFalse(res["healthy"])
        self.assertEqual(res["reason"], "stale_heartbeat")

    def test_missing_heartbeat_triggers_alert(self) -> None:
        res = evaluate_heartbeat({}, max_age_hours=26.0)
        self.assertFalse(res["healthy"])
        self.assertEqual(res["reason"], "missing_heartbeat")

    def test_cooldown_escalation_and_recovery(self) -> None:
        stale = {"healthy": False, "reason": "stale_heartbeat", "fingerprint": "stale_heartbeat:engine", "message": "STALE"}
        fresh = {"healthy": True, "reason": "ok", "fingerprint": "ok:engine", "age_hours": 1.0}
        t0 = datetime(2026, 12, 21, 0, 0, 0, tzinfo=timezone.utc)

        # First alert fires
        act1, msg1, st = decide_notification(stale, {}, now_utc=t0)
        self.assertEqual(act1, "alert")
        self.assertIsNotNone(msg1)

        # 4h later -> suppressed by 24h cooldown
        act2, msg2, st = decide_notification(stale, st, now_utc=t0 + timedelta(hours=4))
        self.assertEqual(act2, "none")
        self.assertIsNone(msg2)

        # 25h later -> allowed repeat alert
        act3, _, st = decide_notification(stale, st, now_utc=t0 + timedelta(hours=25))
        self.assertEqual(act3, "alert")

        # 73h later -> single 3-day escalation
        act4, msg4, st = decide_notification(stale, st, now_utc=t0 + timedelta(hours=73))
        self.assertEqual(act4, "escalate")
        self.assertIn("ESCALATION", msg4 or "")

        # 77h later -> suppressed again (escalated only once, within 24h cooldown)
        act5, _, st = decide_notification(stale, st, now_utc=t0 + timedelta(hours=77))
        self.assertEqual(act5, "none")

        # Recovery -> sends recovered notice and clears active_alerts
        act6, msg6, st = decide_notification(fresh, st, now_utc=t0 + timedelta(hours=80))
        self.assertEqual(act6, "recovered")
        self.assertIn("RECOVERED", msg6 or "")
        self.assertEqual(st["active_alerts"], {})


if __name__ == "__main__":
    unittest.main()
