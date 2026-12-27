/**
 * Vitta Monitor — Read-Only Google Sheets Viewer (Google Apps Script)
 *
 * Setup:
 *   1. Project Settings -> Script Properties:
 *      - VAULT_REPO       = "ManavBVyas/vitta-vault-test"
 *      - VAULT_READ_TOKEN = "<fine-grained read-only GitHub token>" (if Vault is private)
 *      - STALE_HOURS      = "26" (optional)
 *   2. Run `refreshFromVault()` once to populate all 7 tabs.
 *   3. Run `installHourlyTrigger()` once to refresh automatically every hour.
 *
 * This script NEVER writes back to the Vault.
 */

function getConfig_() {
  const props = PropertiesService.getScriptProperties();
  return {
    repo: props.getProperty('VAULT_REPO') || 'ManavBVyas/vitta-vault-test',
    token: props.getProperty('VAULT_READ_TOKEN') || '',
    staleHours: Number(props.getProperty('STALE_HOURS') || '26'),
  };
}

function fetchVaultText_(path) {
  const cfg = getConfig_();
  const url = `https://raw.githubusercontent.com/${cfg.repo}/main/${path}`;
  const headers = cfg.token ? { Authorization: `Bearer ${cfg.token}` } : {};
  const res = UrlFetchApp.fetch(url, { headers, muteHttpExceptions: true });
  if (res.getResponseCode() !== 200) {
    throw new Error(`HTTP ${res.getResponseCode()} fetching ${path}`);
  }
  return res.getContentText();
}

function fetchVaultJson_(path) {
  return JSON.parse(fetchVaultText_(path));
}

function parseJsonl_(text) {
  return text
    .split('\n')
    .map(l => l.trim())
    .filter(Boolean)
    .map(l => JSON.parse(l));
}

function ensureSheet_(ss, name) {
  return ss.getSheetByName(name) || ss.insertSheet(name);
}

const TAB_GREEN = '#16a34a';  // healthy / high / OK
const TAB_YELLOW = '#eab308'; // steady / neutral / pending
const TAB_RED = '#dc2626';    // stale / low / alert / error

function setTabColor_(sheet, color) {
  sheet.setTabColor(color);
}

function writeTable_(sheet, rows) {
  sheet.clearContents();
  if (!rows.length) return;
  const cols = rows[0].length;
  sheet.getRange(1, 1, rows.length, cols).setValues(rows);
  sheet.getRange(1, 1, 1, cols).setFontWeight('bold');
  sheet.autoResizeColumns(1, Math.min(cols, 12));
}

function refreshFromVault() {
  const cfg = getConfig_();
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const status = fetchVaultJson_('status.json');
  const manifest = fetchVaultJson_('manifest.json');
  const registry = fetchVaultJson_('models/registry.json');
  const vaultCfg = fetchVaultJson_('config.json');

  // Latest UTC ledger & journal files from manifest
  const fileKeys = Object.keys(manifest.files || {}).sort();
  const ledgerKey = fileKeys.filter(k => k.startsWith('ledger/') && k.endsWith('.jsonl')).pop();
  const journalKey = fileKeys.filter(k => k.startsWith('journal/') && k.endsWith('.jsonl')).pop();
  const alertKey = fileKeys.filter(k => k.startsWith('alerts/') && k.endsWith('.jsonl')).pop();

  const ledger = ledgerKey ? parseJsonl_(fetchVaultText_(ledgerKey)) : [];
  const journal = journalKey ? parseJsonl_(fetchVaultText_(journalKey)) : [];
  const alerts = alertKey ? parseJsonl_(fetchVaultText_(alertKey)) : [];

  // Latest heartbeat & staleness check
  const hbTs = status.last_heartbeat && status.last_heartbeat.ts ? new Date(status.last_heartbeat.ts) : null;
  const ageHours = hbTs ? (Date.now() - hbTs.getTime()) / 3600000 : Infinity;
  const isStale = ageHours > cfg.staleHours;

  // Latest prediction per asset
  const latestPred = {};
  ledger.filter(r => r.schema === 'prediction.v1').forEach(r => {
    if (!latestPred[r.asset] || r.ts > latestPred[r.asset].ts) latestPred[r.asset] = r;
  });

  // 1. Dashboard tab (with staleness cell that turns RED when >26h old)
  const dash = ensureSheet_(ss, 'Dashboard');
  const dashRows = [
    ['Asset', 'Market', 'As Of Date', 'Base Close', 'Signal', 'Prob (Final)', '5d Vol Forecast', 'Band 80 Low', 'Band 80 High', 'Health', 'Last Updated (UTC)'],
  ];
  (vaultCfg.assets || []).forEach(a => {
    const p = latestPred[a.symbol] ? latestPred[a.symbol].payload : {};
    dashRows.push([
      a.symbol, a.market, p.as_of_date || '', p.base_close ?? '', p.signal || 'HOLD',
      p.prob_up_final ?? 0.5, p.vol_forecast ?? '', p.band_80_low ?? '', p.band_80_high ?? '',
      isStale ? 'STALE' : 'OK', status.updated_at || '',
    ]);
  });
  writeTable_(dash, dashRows);
  const statusCell = dash.getRange(2, 11, Math.max(1, dashRows.length - 1), 1);
  statusCell.setBackground(isStale ? '#fee2e2' : '#e6f4f1');
  statusCell.setFontColor(isStale ? '#b91c1c' : '#00685f');
  const sigRange = dash.getRange(2, 5, Math.max(1, dashRows.length - 1), 1);
  dash.setConditionalFormatRules([
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('BUY').setBackground('#d1fae5').setFontColor('#065f46').setRanges([sigRange]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('SELL').setBackground('#fee2e2').setFontColor('#991b1b').setRanges([sigRange]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('HOLD').setBackground('#fef9c3').setFontColor('#854d0e').setRanges([sigRange]).build(),
  ]);
  setTabColor_(dash, isStale ? TAB_RED : TAB_GREEN);

  // 2. Price and Bands tab
  const pb = ensureSheet_(ss, 'Price and Bands');
  const pbRows = [['Asset', 'As Of Date', 'Base Close', 'Band 80 Low', 'Band 80 High', '5d Vol']];
  Object.values(latestPred).forEach(r => {
    const p = r.payload;
    pbRows.push([r.asset, p.as_of_date, p.base_close, p.band_80_low, p.band_80_high, p.vol_forecast]);
  });
  writeTable_(pb, pbRows);
  setTabColor_(pb, Object.keys(latestPred).length > 0 ? TAB_GREEN : TAB_RED);

  // 3. Performance tab
  const perf = ensureSheet_(ss, 'Performance');
  const resRows = ledger.filter(r => r.schema === 'resolution.v1');
  const hits = resRows.filter(r => r.payload.hit === true).length;
  writeTable_(perf, [
    ['Metric', 'Value', 'Note'],
    ['Total Chained Records', manifest.total_chained_records || 0, 'From manifest.json'],
    ['Resolved Predictions', resRows.length, 'Live accuracy hidden until N >= 100'],
    ['Live Hit Rate (1d)', resRows.length >= 100 ? (hits / resRows.length) : 'HIDDEN (N < 100)', 'Minimum sample gate'],
    ['Heartbeat Age (hours)', Number.isFinite(ageHours) ? Number(ageHours.toFixed(2)) : 'MISSING', isStale ? 'STALE (>26h)' : 'HEALTHY'],
  ]);
  setTabColor_(perf, isStale ? TAB_RED : (resRows.length >= 100 ? TAB_GREEN : TAB_YELLOW));

  // 4. Ledger tab with conditional formatting (HIT green / MISS red)
  const led = ensureSheet_(ss, 'Ledger');
  const ledRows = [['UTC Time', 'Schema', 'ID', 'Asset', 'Signal / Hit', 'Prob / Actual Close', 'As Of / Actual Date']];
  ledger.slice().reverse().slice(0, 200).forEach(r => {
    const p = r.payload;
    if (r.schema === 'prediction.v1') {
      ledRows.push([r.ts, r.schema, r.id, r.asset, p.signal, p.prob_up_final, p.as_of_date]);
    } else {
      ledRows.push([r.ts, r.schema, r.id, r.asset, p.hit === true ? 'HIT' : (p.hit === false ? 'MISS' : 'N/A'), p.actual_close, p.actual_date]);
    }
  });
  writeTable_(led, ledRows);
  const hitRange = led.getRange(2, 5, Math.max(1, ledRows.length - 1), 1);
  led.setConditionalFormatRules([
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('HIT').setBackground('#d1fae5').setFontColor('#065f46').setRanges([hitRange]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('MISS').setBackground('#fee2e2').setFontColor('#991b1b').setRanges([hitRange]).build(),
  ]);
  const hitRate = resRows.length > 0 ? hits / resRows.length : null;
  setTabColor_(led, hitRate === null ? TAB_YELLOW : (hitRate >= 0.55 ? TAB_GREEN : (hitRate < 0.45 ? TAB_RED : TAB_YELLOW)));

  // 5. Alerts tab
  const al = ensureSheet_(ss, 'Alerts');
  const alRows = [['UTC Time', 'Asset', 'Trigger', 'Severity', 'Price At Alert']];
  alerts.slice().reverse().slice(0, 100).forEach(a => {
    alRows.push([a.ts, a.asset, a.payload.trigger, a.payload.severity, a.payload.price_at_alert]);
  });
  writeTable_(al, alRows);
  const hasHighAlert = alerts.some(a => /high|critical|severe/i.test(String(a.payload.severity || '')));
  setTabColor_(al, alerts.length === 0 ? TAB_GREEN : (hasHighAlert ? TAB_RED : TAB_YELLOW));

  // 6. Models tab
  const mod = ensureSheet_(ss, 'Models');
  const modRows = [['Model ID', 'Status', 'Champion', 'Previous', 'SHA-256 (prefix)', 'Decision ID', 'Promoted At']];
  const modelEntries = Object.entries(registry.models || {});
  modelEntries.forEach(([id, m]) => {
    modRows.push([id, m.status || 'champion', m.champion, m.previous_champion || 'none', (m.model_sha256 || '').slice(0, 16), m.decision_id, m.promoted_at]);
  });
  writeTable_(mod, modRows);
  const hasChampion = modelEntries.some(([, m]) => (m.status || 'champion') === 'champion');
  setTabColor_(mod, hasChampion ? TAB_GREEN : TAB_RED);

  // 7. Journal Summary tab
  const jsum = ensureSheet_(ss, 'Journal Summary');
  const counts = {};
  journal.forEach(r => {
    const key = `${(r.ts || '').slice(0, 10)}|${r.schema}`;
    counts[key] = (counts[key] || 0) + 1;
  });
  const jRows = [['UTC Date', 'Schema', 'Count']];
  Object.keys(counts).sort().reverse().forEach(k => {
    const [d, s] = k.split('|');
    jRows.push([d, s, counts[k]]);
  });
  writeTable_(jsum, jRows);
  const hasErr = journal.some(r => r.schema === 'error.v1');
  const hasCorr = journal.some(r => r.schema === 'correction.v1');
  setTabColor_(jsum, hasErr ? TAB_RED : (hasCorr ? TAB_YELLOW : TAB_GREEN));
}

function installHourlyTrigger() {
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === 'refreshFromVault')
    .forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('refreshFromVault').timeBased().everyHours(1).create();
}
