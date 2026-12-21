"""Unit tests for Vitta Monitor heartbeat watchdog."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from watchdog.check_heartbeat import evaluate_heartbeat


class TestWatchdog(unittest.TestCase):
    def test_fresh_heartbeat_passes(self) -> None:
        status = {"last_heartbeat": {"job": "engine_daily_shadow", "status": "ok", "ts": "2026-12-21T08:00:00Z"}}
        now = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
        res = evaluate_heartbeat(status, max_age_hours=26.0, now_utc=now)
        self.assertTrue(res["healthy"])
        self.assertEqual(res["age_hours"], 4.0)

    def test_stale_heartbeat_triggers_alert(self) -> None:
        status = {"last_heartbeat": {"job": "engine_daily_shadow", "status": "ok", "ts": "2026-12-20T00:00:00Z"}}
        now = datetime(2026, 12, 21, 6, 0, 0, tzinfo=timezone.utc)  # 30h late
        res = evaluate_heartbeat(status, max_age_hours=26.0, now_utc=now)
        self.assertFalse(res["healthy"])
        self.assertEqual(res["reason"], "stale_heartbeat")
        self.assertEqual(res["age_hours"], 30.0)

    def test_missing_heartbeat_triggers_alert(self) -> None:
        res = evaluate_heartbeat({}, max_age_hours=26.0)
        self.assertFalse(res["healthy"])
        self.assertEqual(res["reason"], "missing_heartbeat")


if __name__ == "__main__":
    unittest.main()
