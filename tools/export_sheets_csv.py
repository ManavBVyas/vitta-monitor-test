"""
Export offline CSV snapshots of the Vitta Vault for Sheets / Excel / device backup.
Reads ONLY from vitta-vault-test (strictly read-only).
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

MONITOR_ROOT = Path(__file__).resolve().parent.parent
VAULT_ROOT = Path(r"D:\Projects\vitta-vault-test")
OUT_DIR = MONITOR_ROOT / "sheets" / "csv"


def _read_jsonl(base: Path) -> list[dict]:
    if not base.exists():
        return []
    rows = []
    for fp in sorted(base.rglob("*.jsonl")):
        for ln in fp.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                rows.append(json.loads(ln))
    return rows


def export_csvs(vault_root: Path = VAULT_ROOT, out_dir: Path = OUT_DIR) -> dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    status = json.loads((vault_root / "status.json").read_text(encoding="utf-8"))
    cfg = json.loads((vault_root / "config.json").read_text(encoding="utf-8"))
    reg = json.loads((vault_root / "models" / "registry.json").read_text(encoding="utf-8"))
    ledger = _read_jsonl(vault_root / "ledger")
    journal = _read_jsonl(vault_root / "journal")
    alerts = _read_jsonl(vault_root / "alerts")

    counts = {}

    # 1. dashboard.csv
    latest_pred = {}
    for r in ledger:
        if r["schema"] == "prediction.v1":
            prev = latest_pred.get(r["asset"])
            if not prev or r["ts"] > prev["ts"]:
                latest_pred[r["asset"]] = r
    with (out_dir / "dashboard.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["asset", "market", "as_of_date", "base_close", "signal", "prob_up_final", "vol_forecast", "band_80_low", "band_80_high", "last_updated_utc"])
        for a in cfg["assets"]:
            p = latest_pred[a["symbol"]]["payload"] if a["symbol"] in latest_pred else {}
            w.writerow([a["symbol"], a["market"], p.get("as_of_date", ""), p.get("base_close", ""), p.get("signal", "HOLD"), p.get("prob_up_final", 0.5), p.get("vol_forecast", ""), p.get("band_80_low", ""), p.get("band_80_high", ""), status.get("updated_at", "")])
    counts["dashboard.csv"] = len(cfg["assets"])

    # 2. ledger.csv
    with (out_dir / "ledger.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "schema", "id", "asset", "signal_or_hit", "prob_or_actual_close", "as_of_or_actual_date"])
        for r in reversed(ledger):
            p = r["payload"]
            if r["schema"] == "prediction.v1":
                w.writerow([r["ts"], r["schema"], r["id"], r["asset"], p.get("signal"), p.get("prob_up_final"), p.get("as_of_date")])
            else:
                hit_str = "HIT" if p.get("hit") is True else ("MISS" if p.get("hit") is False else "N/A")
                w.writerow([r["ts"], r["schema"], r["id"], r["asset"], hit_str, p.get("actual_close"), p.get("actual_date")])
    counts["ledger.csv"] = len(ledger)

    # 3. models.csv
    with (out_dir / "models.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["model_id", "champion", "previous_champion", "model_sha256", "decision_id", "promoted_at"])
        for mid, m in reg.get("models", {}).items():
            w.writerow([mid, m.get("champion"), m.get("previous_champion"), m.get("model_sha256"), m.get("decision_id"), m.get("promoted_at")])
    counts["models.csv"] = len(reg.get("models", {}))

    # 4. journal_summary.csv
    c = Counter((r["ts"][:10], r["schema"]) for r in journal)
    with (out_dir / "journal_summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date_utc", "schema", "count"])
        for (d, s), n in sorted(c.items(), reverse=True):
            w.writerow([d, s, n])
    counts["journal_summary.csv"] = len(c)

    # 5. alerts.csv
    with (out_dir / "alerts.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "asset", "trigger", "severity", "price_at_alert"])
        for a in alerts:
            p = a["payload"]
            w.writerow([a["ts"], a["asset"], p.get("trigger"), p.get("severity"), p.get("price_at_alert")])
    counts["alerts.csv"] = len(alerts)

    print("Exported offline Sheets CSVs:", counts)
    return counts


if __name__ == "__main__":
    export_csvs()
