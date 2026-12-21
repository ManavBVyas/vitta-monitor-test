"""
Read-only snapshot builder for Vitta Monitor.
Reads ONLY files from vitta-vault-test (never imports from Vitta code) and writes:
  - public/data/status.json
  - public/data/monitor_bundle.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

MONITOR_ROOT = Path(__file__).resolve().parent.parent
VAULT_ROOT = Path(r"D:\Projects\vitta-vault-test")
OUT_DIR = MONITOR_ROOT / "public" / "data"


def _read_jsonl_dir(base: Path, limit: int = 300) -> List[Dict[str, Any]]:
    if not base.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for fp in sorted(base.rglob("*.jsonl")):
        for ln in fp.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if ln:
                rows.append(json.loads(ln))
    rows.sort(key=lambda r: r.get("ts", ""), reverse=True)
    return rows[:limit]


def sync(vault_root: Path = VAULT_ROOT, out_dir: Path = OUT_DIR) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    status = json.loads((vault_root / "status.json").read_text(encoding="utf-8"))
    manifest = json.loads((vault_root / "manifest.json").read_text(encoding="utf-8"))
    registry = json.loads((vault_root / "models" / "registry.json").read_text(encoding="utf-8"))
    config = json.loads((vault_root / "config.json").read_text(encoding="utf-8"))

    decisions = []
    dec_dir = vault_root / "models" / "decisions"
    if dec_dir.exists():
        for fp in sorted(dec_dir.glob("*.json"), reverse=True):
            decisions.append(json.loads(fp.read_text(encoding="utf-8")))

    daily_metrics = []
    md = vault_root / "metrics" / "daily"
    if md.exists():
        for fp in sorted(md.glob("*.json"), reverse=True)[:30]:
            daily_metrics.append(json.loads(fp.read_text(encoding="utf-8")))

    journal = _read_jsonl_dir(vault_root / "journal", limit=300)
    ledger = _read_jsonl_dir(vault_root / "ledger", limit=300)
    alerts = _read_jsonl_dir(vault_root / "alerts", limit=100)

    bundle = {
        "status": status,
        "manifest": manifest,
        "registry": registry,
        "config": config,
        "decisions": decisions,
        "daily_metrics": daily_metrics,
        "journal": journal,
        "ledger": ledger,
        "alerts": alerts,
    }
    (out_dir / "status.json").write_bytes((json.dumps(status, indent=2) + "\n").encode("utf-8"))
    (out_dir / "monitor_bundle.json").write_bytes((json.dumps(bundle, indent=2) + "\n").encode("utf-8"))
    print(f"Synced Monitor bundle from {vault_root}: journal={len(journal)}, ledger={len(ledger)}, alerts={len(alerts)}, decisions={len(decisions)}")
    return bundle


if __name__ == "__main__":
    sync()
