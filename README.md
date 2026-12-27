# Vitta Monitor (Test Environment)

Independent, read-only health & audit dashboard + heartbeat watchdog for the Vitta Autonomous Platform.
Zero dependency on Vitta site, apps, or Firebase. Reads **only** Vault JSON/JSONL files.

## Pages
1. **Health** — heartbeat age (RED if > 26h late), latest daily metrics.
2. **Champion Models** — registry versions, file hashes, gate decisions & reasons.
3. **Live Ledger** — `N ≥ 100` progress bar (accuracy hidden until 100 resolved rows), provenance note.
4. **Volatility** — 5d vol forecast vs HAR-RV & EWMA (λ=0.94), empirical 80% band coverage.
5. **Drift & Fallback** — fallback state (p=0.50 / HAR when degraded).
6. **Alerts** — fast-lane alerts with outcomes.
7. **Data Integrity** — chain heads, manifest counts, `config_hash`.
8. **Activity** — filterable journal timeline (including `llm_call.v1`).

## Run Locally
```bash
python tools/sync_snapshot.py
python watchdog/check_heartbeat.py --status public/data/status.json
python -m unittest discover -s tests -v
python -m http.server 8090 --directory public
```

## Watchdog Alerts & Token Hygiene
Configure repository secrets in GitHub Actions:
- `NTFY_TOPIC` (rotate to a random 32+ char topic URL — never commit the topic name to git)
- `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` (optional)
- `VAULT_READ_TOKEN` — fine-grained PAT, **read-only Contents** scoped ONLY to `ManavBVyas/vitta-vault-test`.
  - **Current expiry date:** `2027-01-20` (rotate before expiry, max 90 days lifetime).

Watchdog state (`watchdog/state.json`) tracks active alert fingerprints for 24h cooldown, single 3-day (72h) escalation, and recovery notices.
