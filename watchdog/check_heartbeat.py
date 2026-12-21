"""
Heartbeat watchdog for Vitta Monitor (independent of Engine & Vitta).

Checks Vault status.json `last_heartbeat.ts` against current UTC time.
If age > threshold hours (default 26h) or heartbeat is missing/failed:
  - Sends alert to ntfy.sh (if NTFY_TOPIC env var set) and/or Telegram (if bot token + chat id set)
  - Always prints structured JSON result
  - Exits 1 (triggers GitHub Actions failure notification)

Usage:
  python watchdog/check_heartbeat.py --status public/data/status.json --max-age-hours 26
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import requests


def _parse_utc(ts: str) -> datetime:
    norm = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
    dt = datetime.fromisoformat(norm)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def evaluate_heartbeat(
    status_obj: Dict[str, Any],
    max_age_hours: float = 26.0,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = now_utc or datetime.now(timezone.utc)
    hb = status_obj.get("last_heartbeat")
    if not hb or not hb.get("ts"):
        return {
            "healthy": False,
            "reason": "missing_heartbeat",
            "age_hours": None,
            "max_age_hours": max_age_hours,
            "message": "ALERT: Vitta Vault status.json has no last_heartbeat timestamp!",
        }

    hb_dt = _parse_utc(str(hb["ts"]))
    age_hours = (now - hb_dt).total_seconds() / 3600.0
    job_status = str(hb.get("status", "unknown"))

    if age_hours > max_age_hours:
        return {
            "healthy": False,
            "reason": "stale_heartbeat",
            "age_hours": round(age_hours, 2),
            "max_age_hours": max_age_hours,
            "last_heartbeat_ts": hb["ts"],
            "job": hb.get("job"),
            "message": f"ALERT: Vitta Engine heartbeat is STALE ({age_hours:.1f}h old > {max_age_hours:.0f}h limit). Last job: {hb.get('job')} at {hb['ts']}",
        }

    if job_status not in ("ok", "partial"):
        return {
            "healthy": False,
            "reason": f"job_status_{job_status}",
            "age_hours": round(age_hours, 2),
            "max_age_hours": max_age_hours,
            "last_heartbeat_ts": hb["ts"],
            "job": hb.get("job"),
            "message": f"ALERT: Vitta Engine last job reported status={job_status} ({hb.get('job')} at {hb['ts']})",
        }

    return {
        "healthy": True,
        "reason": "ok",
        "age_hours": round(age_hours, 2),
        "max_age_hours": max_age_hours,
        "last_heartbeat_ts": hb["ts"],
        "job": hb.get("job"),
        "message": f"OK: Heartbeat fresh ({age_hours:.2f}h old <= {max_age_hours:.0f}h limit).",
    }


def dispatch_alerts(message: str) -> Dict[str, str]:
    results: Dict[str, str] = {}
    ntfy_url = os.environ.get("NTFY_TOPIC", "").strip()
    if ntfy_url:
        try:
            r = requests.post(ntfy_url, data=message.encode("utf-8"), headers={"Title": "Vitta Monitor Alert", "Priority": "high"}, timeout=10)
            results["ntfy"] = f"sent:{r.status_code}"
        except Exception as exc:
            results["ntfy"] = f"error:{exc}"
    else:
        results["ntfy"] = "skipped_no_secret"

    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={"chat_id": tg_chat, "text": message},
                timeout=10,
            )
            results["telegram"] = f"sent:{r.status_code}"
        except Exception as exc:
            results["telegram"] = f"error:{exc}"
    else:
        results["telegram"] = "skipped_no_secret"
    return results


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--status", required=True, help="Path to Vault status.json")
    p.add_argument("--max-age-hours", type=float, default=26.0)
    p.add_argument("--no-send", action="store_true")
    args = p.parse_args()

    status_path = Path(args.status)
    if not status_path.exists():
        print(json.dumps({"healthy": False, "reason": "status_file_missing", "path": str(status_path)}, indent=2))
        return 1

    status_obj = json.loads(status_path.read_text(encoding="utf-8-sig"))
    res = evaluate_heartbeat(status_obj, max_age_hours=args.max_age_hours)
    if not res["healthy"] and not args.no_send:
        res["alerts_dispatched"] = dispatch_alerts(res["message"])
    print(json.dumps(res, indent=2))
    return 0 if res["healthy"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
