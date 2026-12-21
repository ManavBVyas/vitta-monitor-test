# Google Sheets Read-Only Viewer Setup

1. Create a new Google Sheet named **Vitta Monitor (Test Vault)**.
2. Open **Extensions → Apps Script**, paste the contents of `Code.gs`, and save.
3. Open **Project Settings → Script Properties** and add:
   - `VAULT_REPO` = `ManavBVyas/vitta-vault-test`
   - `VAULT_READ_TOKEN` = `<fine-grained GitHub token with read-only Contents access to vitta-vault-test>`
   - `STALE_HOURS` = `26`
4. Run **`refreshFromVault`** once to create all 7 tabs (`Dashboard`, `Price and Bands`, `Performance`, `Ledger`, `Alerts`, `Models`, `Journal Summary`), then run **`installHourlyTrigger`** once to refresh hourly.

### Staleness Check
The `Last Updated (UTC)` column on the `Dashboard` tab turns **GREEN** when the Engine heartbeat is fresh (`≤ 26h`) and **RED** when stale (`> 26h`) or missing.
