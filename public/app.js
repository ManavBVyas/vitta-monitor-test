let BUNDLE = null;
let ACTIVE_TAB = 'health';
let ACTIVITY_FILTER = 'ALL';

function hoursSince(iso) {
  if (!iso) return Infinity;
  return (Date.now() - new Date(iso).getTime()) / 3600000;
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function renderHealth() {
  const s = BUNDLE.status;
  const hb = s.last_heartbeat || {};
  const age = hoursSince(hb.ts);
  const stale = age > 26;
  const m = BUNDLE.daily_metrics[0] || {};
  const anc = s.last_anchor || {};
  return `
    <div class="grid">
      <div class="card">
        <h3>Heartbeat Status</h3>
        <div class="kpi"><span class="pill ${stale ? 'err' : 'ok'}">${stale ? 'STALE (>26h)' : 'HEALTHY'}</span></div>
        <div class="sub">${Number.isFinite(age) ? age.toFixed(1) + 'h ago' : 'missing'} · ${esc(hb.job || 'none')}</div>
      </div>
      <div class="card">
        <h3>Last Daily Snapshot</h3>
        <div class="kpi">${m.snapshots_saved ?? '—'} assets</div>
        <div class="sub">${esc(m.date_utc || '—')} · ${m.errors ?? 0} errors · ${m.duration_sec ?? '—'}s</div>
      </div>
      <div class="card">
        <h3>External Anchor</h3>
        <div class="kpi" style="font-size:18px">${esc(anc.method || 'none')}</div>
        <div class="sub mono">${esc(anc.tag || anc.anchor_file || '—')}</div>
      </div>
      <div class="card">
        <h3>Chained Records</h3>
        <div class="kpi">${BUNDLE.manifest.total_chained_records}</div>
        <div class="sub">${BUNDLE.manifest.schema_versions.length} versioned schemas</div>
      </div>
    </div>
    <div class="card">
      <h3>Recent Daily Runs</h3>
      <div class="table-wrap"><table><thead><tr><th>Date (UTC)</th><th>Run ID</th><th>Snapshots</th><th>News</th><th>Preds</th><th>Resolutions</th><th>Errors</th></tr></thead>
      <tbody>${BUNDLE.daily_metrics.map(d => `<tr><td class="mono">${esc(d.date_utc)}</td><td class="mono">${esc(d.run_id)}</td><td>${d.snapshots_saved}</td><td>${d.news_logged}</td><td>${d.predictions_new}</td><td>${d.resolutions_new}</td><td>${d.errors}</td></tr>`).join('')}</tbody></table></div>
    </div>`;
}

function renderModels() {
  const models = BUNDLE.registry.models || {};
  const keys = Object.keys(models);
  const rows = keys.map(k => {
    const m = models[k];
    const st = m.status || 'champion';
    const cls = st === 'champion' ? 'ok' : (st === 'challenger' ? 'warn' : '');
    return `<tr><td><strong>${esc(k)}@${esc(m.champion)}</strong></td><td><span class="pill ${cls}">${esc(st)}</span></td><td class="mono">${esc((m.model_sha256 || '').slice(0, 14))}…</td><td class="mono">${esc(m.previous_champion || 'none')}</td><td class="mono">${esc(m.promoted_at)}</td><td class="mono">${esc(m.decision_id)}</td></tr>`;
  }).join('');
  const decRows = BUNDLE.decisions.map(d => {
    const cls = d.decision === 'PROMOTE' ? 'ok' : 'warn';
    return `<tr><td class="mono">${esc(d.decision_id)}</td><td>${esc(d.candidate)}</td><td><span class="pill ${cls}">${esc(d.decision)}</span></td><td>${esc((d.reasons || []).join('; '))}</td></tr>`;
  }).join('');
  return `
    <div class="card" style="margin-bottom:16px">
      <h3>Champion &amp; Challenger Registry</h3>
      <div class="table-wrap"><table><thead><tr><th>Model</th><th>Status</th><th>SHA-256</th><th>Previous</th><th>Promoted</th><th>Decision ID</th></tr></thead><tbody>${rows || '<tr><td colspan="6">No models registered yet.</td></tr>'}</tbody></table></div>
    </div>
    <div class="card">
      <h3>Gate Decisions</h3>
      <div class="table-wrap"><table><thead><tr><th>Decision ID</th><th>Candidate</th><th>Verdict</th><th>Reasons</th></tr></thead><tbody>${decRows || '<tr><td colspan="4">No decisions logged yet.</td></tr>'}</tbody></table></div>
    </div>`;
}

function renderLedger() {
  const preds = BUNDLE.ledger.filter(r => r.schema === 'prediction.v1');
  const res = BUNDLE.ledger.filter(r => r.schema === 'resolution.v1');
  const hits = res.filter(r => r.payload.hit === true).length;
  const pct = Math.min(100, (res.length / 100) * 100);
  const showAcc = res.length >= 100;
  return `
    <div class="grid">
      <div class="card"><h3>Predictions Logged</h3><div class="kpi">${preds.length}</div><div class="sub">Immutable prediction.v1 records</div></div>
      <div class="card"><h3>Live Accuracy Gate (N ≥ 100)</h3><div class="kpi">${showAcc ? ((hits / res.length) * 100).toFixed(1) + '%' : `${res.length} / 100`}</div><div class="progress"><div style="width:${pct}%"></div></div><div class="sub">${showAcc ? 'Sufficient sample size.' : 'Accuracy hidden until 100 resolved rows.'}</div></div>
    </div>
    <div class="card">
      <h3>Recent Ledger Records</h3>
      <div class="table-wrap"><table><thead><tr><th>Schema</th><th>Asset</th><th>ID</th><th>Key Detail</th></tr></thead>
      <tbody>${BUNDLE.ledger.slice(0, 40).map(r => `<tr><td class="mono">${esc(r.schema)}</td><td class="mono">${esc(r.asset || '—')}</td><td class="mono">${esc(r.id)}</td><td class="mono">${r.schema === 'prediction.v1' ? `p=${r.payload.prob_up_final} sig=${r.payload.signal} as_of=${r.payload.as_of_date}` : `actual=${r.payload.actual_close} hit=${r.payload.hit}`}</td></tr>`).join('')}</tbody></table></div>
    </div>`;
}

function renderVolatility() {
  const d = BUNDLE.decisions[0];
  const m = d ? d.metrics : {};
  const byMkt = m.holdout_band_80_coverage_by_market || {};
  return `
    <div class="grid">
      <div class="card"><h3>5d Vol MAE (Model / HAR / EWMA)</h3><div class="kpi" style="font-size:20px">${m.model_mae ?? '—'} / ${m.har_mae ?? '—'} / ${m.ewma_94_mae ?? '—'}</div><div class="sub">Holdout R²: ${m.model_r2 ?? '—'}</div></div>
      <div class="card"><h3>80% Band Coverage (Overall)</h3><div class="kpi">${m.holdout_band_80_coverage_overall != null ? (m.holdout_band_80_coverage_overall * 100).toFixed(1) + '%' : '—'}</div><div class="sub">Target gate: 75% – 85%</div></div>
      <div class="card"><h3>By Market Coverage</h3><div class="sub mono">${Object.entries(byMkt).map(([k, v]) => `${k}: ${(v * 100).toFixed(1)}%`).join(' · ') || '—'}</div><div class="sub">Target gate: 70% – 90%</div></div>
    </div>`;
}

function renderDrift() {
  const flags = BUNDLE.journal.filter(r => r.schema === 'drift_flag.v1');
  return `<div class="card"><h3>Drift &amp; Fallback Status</h3>${flags.length === 0 ? '<p class="sub">No active drift flags. Default policy: direction HOLD (p=0.50), shadow vol-20d / promoted baseline.</p>' : `<div class="table-wrap"><table><thead><tr><th>Asset</th><th>Metric</th><th>Action</th></tr></thead><tbody>${flags.map(f => `<tr><td>${esc(f.asset)}</td><td>${esc(f.payload.metric)}</td><td>${esc(f.payload.action)}</td></tr>`).join('')}</tbody></table></div>`}</div>`;
}

function renderAlerts() {
  return `<div class="card"><h3>Fast Lane Alerts (${BUNDLE.alerts.length})</h3>${BUNDLE.alerts.length === 0 ? '<p class="sub">No fast-lane alerts yet (Fast Lane starts in Phase 7).</p>' : `<div class="table-wrap"><table><thead><tr><th>Time</th><th>Asset</th><th>Trigger</th><th>Severity</th></tr></thead><tbody>${BUNDLE.alerts.map(a => `<tr><td class="mono">${esc(a.ts)}</td><td>${esc(a.asset)}</td><td>${esc(a.payload.trigger)}</td><td>${esc(a.payload.severity)}</td></tr>`).join('')}</tbody></table></div>`}</div>`;
}

function renderIntegrity() {
  const heads = BUNDLE.manifest.chain_heads || {};
  return `
    <div class="card" style="margin-bottom:16px">
      <h3>Chain Heads (manifest.json)</h3>
      <div class="sub mono" style="margin-bottom:10px">config_hash: ${esc(BUNDLE.manifest.config_hash)}</div>
      <div class="table-wrap"><table><thead><tr><th>Chain</th><th>Head Hash</th></tr></thead>
      <tbody>${Object.entries(heads).map(([k, v]) => `<tr><td class="mono">${esc(k)}</td><td class="mono">${esc(v)}</td></tr>`).join('')}</tbody></table></div>
    </div>`;
}

function renderActivity() {
  const schemas = ['ALL', ...Array.from(new Set(BUNDLE.journal.map(r => r.schema))).sort()];
  const rows = BUNDLE.journal.filter(r => ACTIVITY_FILTER === 'ALL' || r.schema === ACTIVITY_FILTER);
  return `
    <div class="card">
      <div class="filter-bar">
        <label for="act-filter"><strong>Filter schema:</strong></label>
        <select id="act-filter">${schemas.map(s => `<option value="${esc(s)}" ${s === ACTIVITY_FILTER ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select>
        <span class="sub">${rows.length} records</span>
      </div>
      <div class="table-wrap"><table><thead><tr><th>UTC Time</th><th>Schema</th><th>Asset</th><th>ID</th></tr></thead>
      <tbody>${rows.slice(0, 80).map(r => `<tr><td class="mono">${esc(r.ts)}</td><td class="mono">${esc(r.schema)}</td><td class="mono">${esc(r.asset || '—')}</td><td class="mono">${esc(r.id)}</td></tr>`).join('')}</tbody></table></div>
    </div>`;
}

function render() {
  if (!BUNDLE) return;
  const hb = BUNDLE.status.last_heartbeat || {};
  const stale = hoursSince(hb.ts) > 26;
  document.getElementById('health-dot').classList.toggle('err', stale);
  const banner = document.getElementById('stale-banner');
  if (stale) {
    banner.textContent = `HEARTBEAT STALE: Last Engine run was ${hoursSince(hb.ts).toFixed(1)}h ago (>26h threshold).`;
    banner.classList.remove('hidden');
  } else {
    banner.classList.add('hidden');
  }

  const map = { health: renderHealth, models: renderModels, ledger: renderLedger, volatility: renderVolatility, drift: renderDrift, alerts: renderAlerts, integrity: renderIntegrity, activity: renderActivity };
  document.getElementById('content').innerHTML = (map[ACTIVE_TAB] || renderHealth)();

  const sel = document.getElementById('act-filter');
  if (sel) sel.addEventListener('change', e => { ACTIVITY_FILTER = e.target.value; render(); });
}

document.getElementById('tabs').addEventListener('click', e => {
  const btn = e.target.closest('button[data-tab]');
  if (!btn) return;
  ACTIVE_TAB = btn.dataset.tab;
  document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('active', b === btn));
  render();
});

fetch('data/monitor_bundle.json')
  .then(r => r.json())
  .then(data => { BUNDLE = data; render(); })
  .catch(err => { document.getElementById('content').innerHTML = `<div class="card">Failed to load Vault snapshot: ${esc(err)}</div>`; });
