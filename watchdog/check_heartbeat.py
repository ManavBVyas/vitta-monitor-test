"""
Heartbeat watchdog for Vitta Monitor with:
  - 24-hour alert cooldown per fingerprint (reason:asset)
  - Recovered notice when health returns after an outage
  - Single escalation notice if an outage persists > 72 hours (3 days)

State is persisted in a small JSON file (`watchdog/state.json`), which is
committed by the GitHub Actions workflow bot (chosen over Actions cache
because cache entries can be evicted after 7 days of inactivity, which would
defeat cooldown/recovery tracking).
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

COOLDOWN_HOURS = 24.0
ESCALATE_AFTER_HOURS = 72.0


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
            "fingerprint": "missing_heartbeat:engine",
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
            "fingerprint": "stale_heartbeat:engine",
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
            "fingerprint": f"job_status_{job_status}:engine",
            "age_hours": round(age_hours, 2),
            "max_age_hours": max_age_hours,
            "last_heartbeat_ts": hb["ts"],
            "job": hb.get("job"),
            "message": f"ALERT: Vitta Engine last job reported status={job_status} ({hb.get('job')} at {hb['ts']})",
        }

    return {
        "healthy": True,
        "reason": "ok",
        "fingerprint": "ok:engine",
        "age_hours": round(age_hours, 2),
        "max_age_hours": max_age_hours,
        "last_heartbeat_ts": hb["ts"],
        "job": hb.get("job"),
        "message": f"OK: Heartbeat fresh ({age_hours:.2f}h old <= {max_age_hours:.0f}h limit).",
    }


def decide_notification(
    eval_res: Dict[str, Any],
    state: Dict[str, Any],
    now_utc: Optional[datetime] = None,
) -> tuple[str, Optional[str], Dict[str, Any]]:
    """
    Determine what notification (if any) to send and return (action, message, updated_state).
    Actions: "none" | "alert" | "escalate" | "recovered"
    """
    now = now_utc or datetime.now(timezone.utc)
    now_iso = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    st = dict(state or {})
    active = dict(st.get("active_alerts", {}))

    if eval_res["healthy"]:
        if active:
            msg = f"RECOVERED: Vitta Engine heartbeat is healthy again ({eval_res.get('age_hours')}h old)."
            st["active_alerts"] = {}
            st["last_recovered_at"] = now_iso
            return "recovered", msg, st
        st["active_alerts"] = {}
        return "none", None, st

    fp = eval_res["fingerprint"]
    rec = dict(active.get(fp, {}))
    if not rec:
        # First detection of this incident
        active[fp] = {
            "first_seen": now_iso,
            "last_sent": now_iso,
            "escalated": False,
            "reason": eval_res["reason"],
        }
        st["active_alerts"] = active
        return "alert", eval_res["message"], st

    first_dt = _parse_utc(rec["first_seen"])
    last_dt = _parse_utc(rec["last_sent"])
    outage_h = (now - first_dt).total_seconds() / 3600.0
    since_last_h = (now - last_dt).total_seconds() / 3600.0

    # Escalate ONCE when outage exceeds 72h (3 days)
    if outage_h >= ESCALATE_AFTER_HOURS and not rec.get("escalated"):
        rec["escalated"] = True
        rec["last_sent"] = now_iso
        active[fp] = rec
        st["active_alerts"] = active
        return "escalate", f"ESCALATION ({outage_h:.1f}h outage > 3d): {eval_res['message']}", st

    # Cooldown: at most 1 repeat alert every 24h
    if since_last_h >= COOLDOWN_HOURS:
        rec["last_sent"] = now_iso
        active[fp] = rec
        st["active_alerts"] = active
        return "alert", eval_res["message"], st

    return "none", None, st


def dispatch_alerts(message: str, title: str = "Vitta Monitor Alert", priority: str = "high") -> Dict[str, str]:
    results: Dict[str, str] = {}
    ntfy_url = os.environ.get("NTFY_TOPIC", "").strip()
    if ntfy_url:
        try:
            r = requests.post(ntfy_url, data=message.encode("utf-8"), headers={"Title": title, "Priority": priority}, timeout=10)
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
            if r.status_code == 200:
                results["telegram"] = "sent:200"
            else:
                try:
                    desc = r.json().get("description", "")
                except Exception:
                    desc = ""
                results["telegram"] = f"sent:{r.status_code}" + (f" ({desc})" if desc else "")
        except Exception as exc:
            results["telegram"] = f"error:{exc}"
    else:
        results["telegram"] = "skipped_no_secret"
    return results


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--status", required=True, help="Path to Vault status.json")
    p.add_argument("--state", default="watchdog/state.json", help="Path to cooldown state JSON")
    p.add_argument("--max-age-hours", type=float, default=26.0)
    p.add_argument("--no-send", action="store_true")
    args = p.parse_args()

    status_path = Path(args.status)
    if not status_path.exists():
        print(json.dumps({"healthy": False, "reason": "status_file_missing", "path": str(status_path)}, indent=2))
        return 1

    state_path = Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8-sig")) if state_path.exists() else {}
    status_obj = json.loads(status_path.read_text(encoding="utf-8-sig"))
    eval_res = evaluate_heartbeat(status_obj, max_age_hours=args.max_age_hours)
    action, notif_msg, new_state = decide_notification(eval_res, state)

    eval_res["notification_action"] = action
    if notif_msg and not args.no_send:
        title = "Vitta Monitor Recovered" if action == "recovered" else ("Vitta Monitor ESCALATION" if action == "escalate" else "Vitta Monitor Alert")
        eval_res["alerts_dispatched"] = dispatch_alerts(notif_msg, title=title)

    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_bytes((json.dumps(new_state, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(eval_res, indent=2))
    return 0 if eval_res["healthy"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
