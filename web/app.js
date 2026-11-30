"use strict";

/* Cross-DB Benchmark dashboard. Vanilla JS, no build step, no CDN. */

const DB_LABELS = {
  sqlserver: "SQL Server",
  postgresql: "PostgreSQL",
  mongodb: "MongoDB",
  redis: "Redis"
};

const DB_ORDER = ["sqlserver", "postgresql", "mongodb", "redis"];
const BASE_QUERY_ORDER = ["Simple SELECT", "JOIN Query", "Aggregation Query"];
const CRUD_ORDER = ["INSERT Operation", "SELECT Operation", "UPDATE Operation", "DELETE Operation"];

const state = {
  status: null,
  results: null,
  files: [],
  job: null,
  preview: false,
  busy: false,
  pollTimer: null,
  activeTab: "queries"
};

const ui = {
  connBadge: document.getElementById("conn-badge"),
  connBadgeText: document.getElementById("conn-badge-text"),
  reconnectBtn: document.getElementById("reconnect-btn"),
  engineCount: document.getElementById("engine-count"),
  workloadCount: document.getElementById("workload-count"),
  lastRun: document.getElementById("last-run"),
  leaderName: document.getElementById("leader-name"),
  connCount: document.getElementById("conn-count"),
  dbList: document.getElementById("db-list"),
  connNote: document.getElementById("conn-note"),
  datasetSize: document.getElementById("dataset-size"),
  iterations: document.getElementById("iterations"),
  workloadList: document.getElementById("workload-list"),
  runBtn: document.getElementById("run-btn"),
  seedBtn: document.getElementById("seed-btn"),
  reportBtn: document.getElementById("report-btn"),
  jobState: document.getElementById("job-state"),
  jobElapsed: document.getElementById("job-elapsed"),
  jobMessage: document.getElementById("job-message"),
  jobLog: document.getElementById("job-log"),
  resultsMeta: document.getElementById("results-meta"),
  clearBtn: document.getElementById("clear-btn"),
  tabQueries: document.getElementById("tab-queries"),
  tabCrud: document.getElementById("tab-crud"),
  resultsEmpty: document.getElementById("results-empty"),
  resultsBody: document.getElementById("results-body"),
  queryPanel: document.getElementById("query-panel"),
  crudPanel: document.getElementById("crud-panel"),
  filesList: document.getElementById("files-list"),
  reportDir: document.getElementById("report-dir"),
  toast: document.getElementById("toast"),
  footerNote: document.getElementById("footer-note")
};

let toastTimer = null;

/* -- boot ---------------------------------------------------------- */

boot();

async function boot() {
  bindEvents();
  syncButtons();
  try {
    await refreshAll();
  } catch (err) {
    enterPreview(err);
    return;
  }
  if (state.job && state.job.status === "running") startPolling();
}

async function refreshAll() {
  const [status, results, artifacts] = await Promise.all([
    api("/api/status"),
    api("/api/results"),
    api("/api/artifacts")
  ]);
  state.status = status;
  state.results = results || { queries: {}, crud: {} };
  state.files = (artifacts && artifacts.files) || [];
  state.job = status.job || state.job;
  renderAll();
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options
  });
  let data = null;
  try {
    data = await response.json();
  } catch (err) {
    data = null;
  }
  if (!response.ok) {
    throw new Error((data && data.error) || "Request failed (" + response.status + ")");
  }
  return data;
}

function bindEvents() {
  ui.runBtn.addEventListener("click", onRun);
  ui.seedBtn.addEventListener("click", onSeed);
  ui.reportBtn.addEventListener("click", () => startJob("/api/report", {}));
  ui.clearBtn.addEventListener("click", onClear);
  ui.reconnectBtn.addEventListener("click", onReconnect);
  ui.tabQueries.addEventListener("click", () => selectTab("queries"));
  ui.tabCrud.addEventListener("click", () => selectTab("crud"));
  ui.workloadList.addEventListener("change", () => {
    renderReadouts();
    syncButtons();
  });
  ui.filesList.addEventListener("click", (event) => {
    const link = event.target.closest("a.file-row");
    if (!link) return;
    if (state.preview || link.dataset.preview) {
      event.preventDefault();
      toast("Preview mode — start the dashboard to open generated files.", "warn");
    }
  });
  document.addEventListener("keydown", onShortcut);
}

function onShortcut(event) {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
  const tag = document.activeElement && document.activeElement.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  const map = { s: "select", j: "join", a: "aggregate", i: "index", c: "crud" };
  const operation = map[event.key.toLowerCase()];
  if (!operation) return;
  const box = document.querySelector('input[name="workload"][value="' + operation + '"]');
  if (!box) return;
  box.checked = !box.checked;
  renderReadouts();
  syncButtons();
}

function selectedOperations() {
  return Array.from(document.querySelectorAll('input[name="workload"]:checked')).map((box) => box.value);
}

function onRun() {
  if (state.preview) return previewToast();
  const operations = selectedOperations();
  if (!operations.length) {
    toast("Select at least one workload first.", "warn");
    return;
  }
  const iterations = clampInt(ui.iterations.value, 1, 50, 5);
  ui.iterations.value = iterations;
  startJob("/api/run", { operations: operations, iterations: iterations });
}

function onSeed() {
  if (state.preview) return previewToast();
  const datasetSize = clampInt(ui.datasetSize.value, 1, 200000, 1000);
  ui.datasetSize.value = datasetSize;
  startJob("/api/init", { dataset_size: datasetSize });
}

async function onClear() {
  if (state.preview) return previewToast();
  try {
    await api("/api/reset", { method: "POST" });
    state.results = { queries: {}, crud: {} };
    renderResults();
    renderReadouts();
    syncButtons();
    toast("Results cleared.", "ok");
  } catch (err) {
    toast(err.message, "error");
  }
}

async function onReconnect() {
  if (state.preview) return previewToast();
  state.busy = true;
  syncButtons();
  try {
    await api("/api/reconnect", { method: "POST" });
    await refreshAll();
    toast("Connections refreshed.", "ok");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    state.busy = false;
    syncButtons();
  }
}

async function startJob(path, body) {
  if (state.preview) return previewToast();
  try {
    const data = await api(path, { method: "POST", body: JSON.stringify(body || {}) });
    if (data && data.job) state.job = data.job;
    renderJob();
    renderReadouts();
    syncButtons();
    startPolling();
  } catch (err) {
    toast(err.message, "error");
  }
}

function startPolling() {
  if (state.pollTimer) clearTimeout(state.pollTimer);
  state.pollTimer = setTimeout(pollJob, 350);
}

async function pollJob() {
  state.pollTimer = null;
  let job;
  try {
    job = await api("/api/job");
  } catch (err) {
    state.pollTimer = setTimeout(pollJob, 2000);
    return;
  }
  state.job = job;
  renderJob();
  renderReadouts();
  syncButtons();
  if (job.status === "running") {
    state.pollTimer = setTimeout(pollJob, 900);
    return;
  }
  try {
    await refreshAll();
  } catch (err) {
    toast("Could not refresh results: " + err.message, "error");
  }
  if (job.status === "error") {
    toast(job.error || "Job failed.", "error");
  } else {
    toast(job.message || "Job finished.", "ok");
  }
}

/* -- rendering ----------------------------------------------------- */

function renderAll() {
  renderStatus();
  renderJob();
  renderReadouts();
  renderResults();
  renderFiles();
  renderReportDir();
  syncButtons();
}

function renderStatus() {
  const status = state.status || { databases: [], connected: 0 };
  const databases = status.databases || [];
  ui.dbList.innerHTML = databases.map(renderDatabase).join("") ||
    '<p class="placeholder">No database adapters configured.</p>';
  const online = databases.filter((db) => db.connected).length;
  const total = databases.length || 4;
  ui.engineCount.textContent = online + " / " + total;
  ui.connCount.textContent = online + "/" + total;

  ui.connBadge.className = "status-badge";
  if (state.preview) {
    ui.connBadge.classList.add("is-preview");
    ui.connBadgeText.textContent = "PREVIEW";
  } else if (online === 0) {
    ui.connBadge.classList.add("is-off");
    ui.connBadgeText.textContent = "OFFLINE";
  } else if (online === total) {
    ui.connBadge.classList.add("is-on");
    ui.connBadgeText.textContent = "ALL ONLINE";
  } else {
    ui.connBadge.classList.add("is-warn");
    ui.connBadgeText.textContent = "PARTIAL";
  }

  if (state.preview) {
    ui.connNote.textContent = "Sample data. Start the server for live connections.";
  } else if (online === 0) {
    ui.connNote.textContent = "No engines reachable. Start a database, then reconnect.";
  } else if (online < total) {
    ui.connNote.textContent = "Partial setup — only reachable engines are benchmarked.";
  } else {
    ui.connNote.textContent = "All engines reachable. Ready to seed or run.";
  }
}

function renderDatabase(db) {
  const label = DB_LABELS[db.name] || db.name;
  const detail = db.connected ? "reachable · configured port" : (db.error || "unreachable");
  return '<div class="db-row ' + (db.connected ? "is-on" : "is-off") + '" title="' + escapeAttr(db.error || label) + '">' +
    '<span class="led" aria-hidden="true"></span>' +
    '<div class="db-info"><span class="db-name">' + escapeHtml(label) + '</span>' +
    '<span class="db-detail">' + escapeHtml(shorten(detail, 48)) + '</span></div>' +
    '<span class="db-state">' + (db.connected ? "ONLINE" : "OFFLINE") + '</span>' +
    '</div>';
}

function renderJob() {
  const job = state.job || { status: "idle", message: "Ready.", elapsed: null, log: [] };
  const labels = { idle: "IDLE", running: "RUNNING", done: "DONE", error: "ERROR" };
  ui.jobState.className = "state-chip";
  if (job.status === "running") ui.jobState.classList.add("is-running");
  if (job.status === "done") ui.jobState.classList.add("is-done");
  if (job.status === "error") ui.jobState.classList.add("is-error");
  ui.jobState.textContent = labels[job.status] || "IDLE";
  ui.jobElapsed.textContent = job.elapsed != null ? formatDuration(job.elapsed) : "";
  ui.jobMessage.textContent = job.message || "Ready.";

  const lines = job.log || [];
  const nearBottom = ui.jobLog.scrollHeight - ui.jobLog.scrollTop - ui.jobLog.clientHeight < 40;
  if (!lines.length) {
    ui.jobLog.innerHTML = '<span class="log-muted">Waiting for activity…</span>';
  } else {
    ui.jobLog.innerHTML = lines.map((line) => {
      const safe = escapeHtml(line).replace(/\[(INFO|WARNING|ERROR|DEBUG)\]/g, (match, level) =>
        '<span class="log-' + level.toLowerCase() + '">[' + level + ']</span>');
      return '<span class="log-line">' + safe + '</span>';
    }).join("\n");
  }
  if (nearBottom) ui.jobLog.scrollTop = ui.jobLog.scrollHeight;
}

function renderReadouts() {
  const status = state.status || {};
  const databases = status.databases || [];
  const online = databases.filter((db) => db.connected).length;
  ui.engineCount.textContent = online + " / " + (databases.length || 4);
  ui.workloadCount.textContent = String(selectedOperations().length);

  const job = state.job;
  if (job && job.elapsed != null) {
    ui.lastRun.textContent = job.status === "running" ? formatDuration(job.elapsed) + "…" : formatDuration(job.elapsed);
  } else {
    ui.lastRun.textContent = "—";
  }
  ui.leaderName.textContent = computeLeader();
}

function computeLeader() {
  const queries = (state.results && state.results.queries) || {};
  const totals = {};
  Object.keys(queries).forEach((name) => {
    const stats = queries[name] || {};
    Object.keys(stats).forEach((db) => {
      const metric = stats[db];
      if (!metric || !Number.isFinite(metric.avg)) return;
      if (!totals[db]) totals[db] = { sum: 0, count: 0 };
      totals[db].sum += metric.avg;
      totals[db].count += 1;
    });
  });
  const ranked = Object.keys(totals)
    .map((db) => [db, totals[db].sum / totals[db].count])
    .sort((a, b) => a[1] - b[1]);
  return ranked.length ? (DB_LABELS[ranked[0][0]] || ranked[0][0]) : "—";
}

function renderResults() {
  const results = state.results || { queries: {}, crud: {} };
  const queries = results.queries || {};
  const crud = results.crud || {};
  const queryNames = Object.keys(queries).filter((name) => hasAnyStats(queries[name]));
  const crudNames = Object.keys(crud).filter(isCrudResult).filter((name) => hasAnyStats(crud[name]));
  const hasData = queryNames.length > 0 || crudNames.length > 0;

  ui.resultsEmpty.classList.toggle("hidden", hasData);
  ui.resultsBody.classList.toggle("hidden", !hasData);
  const workloadCount = queryNames.length + crudNames.length;
  ui.resultsMeta.textContent = hasData
    ? workloadCount + " workload" + (workloadCount === 1 ? "" : "s") + " · mean of iterations"
    : "";

  if (!hasData) return;
  renderQueryPanel(queries);
  renderCrudPanel(crud);
  selectTab(state.activeTab);
}

function renderQueryPanel(queries) {
  const groups = buildQueryGroups(queries);
  ui.queryPanel.innerHTML = groups.length
    ? groups.map((group) => group.type === "index" ? renderIndexGroup(group) : renderQueryCard(group.name, group.stats)).join("")
    : '<div class="empty-board"><p class="empty-sub">No query timings in this run. Check the CRUD suite tab.</p></div>';
}

function buildQueryGroups(queries) {
  const names = Object.keys(queries)
    .filter((name) => hasAnyStats(queries[name]))
    .sort((a, b) => queryRank(a) - queryRank(b) || a.localeCompare(b));
  const used = new Set();
  const groups = [];
  names.forEach((name) => {
    if (used.has(name)) return;
    if (name.endsWith(" (With Indexes)")) {
      const base = name.slice(0, -" (With Indexes)".length);
      const without = base + " (Without Indexes)";
      if (queries[without]) {
        groups.push({ type: "index", name: base, indexed: queries[name], plain: queries[without] });
        used.add(name);
        used.add(without);
        return;
      }
    }
    if (name.endsWith(" (Without Indexes)") && queries[name.replace(" (Without Indexes)", " (With Indexes)")]) {
      return;
    }
    groups.push({ type: "query", name: name, stats: queries[name] });
    used.add(name);
  });
  return groups;
}

function queryRank(name) {
  const base = name.replace(" (With Indexes)", "").replace(" (Without Indexes)", "");
  const index = BASE_QUERY_ORDER.indexOf(base);
  return index === -1 ? 90 : index;
}

function renderQueryCard(name, stats) {
  const entries = orderedStats(stats);
  if (!entries.length) return "";
  const max = Math.max.apply(null, entries.map((entry) => entry[1].avg));
  const leader = entries.reduce((best, entry) => entry[1].avg < best[1].avg ? entry : best, entries[0]);
  const lanes = entries.map((entry, index) => {
    const db = entry[0];
    const metric = entry[1];
    const width = max > 0 ? Math.max(2, (metric.avg / max) * 100) : 0;
    const delta = db === leader[0] ? "leader" : "+" + Math.round(((metric.avg - leader[1].avg) / leader[1].avg) * 100) + "%";
    return '<div class="lane' + (db === leader[0] ? " is-leader" : "") + '">' +
      '<span class="lane-index">' + String(index + 1).padStart(2, "0") + '</span>' +
      '<span class="lane-name">' + escapeHtml(DB_LABELS[db] || db) + '</span>' +
      '<div class="lane-track" title="' + escapeAttr(formatTime(metric.avg)) + '"><span class="lane-fill" style="--w:' + width.toFixed(1) + '%"></span></div>' +
      '<span class="lane-time">' + formatTime(metric.avg) + '</span>' +
      '<span class="lane-delta">' + delta + '</span>' +
      '</div>';
  }).join("");

  return '<article class="query">' +
    '<div class="query-head"><h3 class="query-title">' + escapeHtml(name) + '</h3>' +
    '<span class="query-meta">mean · lower is better</span></div>' +
    '<div class="lanes">' + lanes + '</div>' +
    renderStatsDetails(stats) +
    '</article>';
}

function renderIndexGroup(group) {
  const databases = Array.from(new Set(orderedStats(group.indexed).map((entry) => entry[0])
    .concat(orderedStats(group.plain).map((entry) => entry[0]))));
  const ordered = DB_ORDER.filter((db) => databases.indexOf(db) !== -1)
    .concat(databases.filter((db) => DB_ORDER.indexOf(db) === -1));
  const values = [];
  ordered.forEach((db) => {
    if (group.indexed[db]) values.push(group.indexed[db].avg);
    if (group.plain[db]) values.push(group.plain[db].avg);
  });
  const max = values.length ? Math.max.apply(null, values) : 0;

  const rows = ordered.map((db) => {
    const indexed = group.indexed[db];
    const plain = group.plain[db];
    if (!indexed && !plain) return "";
    const indexedWidth = max > 0 && indexed ? Math.max(2, (indexed.avg / max) * 100) : 0;
    const plainWidth = max > 0 && plain ? Math.max(2, (plain.avg / max) * 100) : 0;
    const impact = impactLabel(indexed && indexed.avg, plain && plain.avg);
    return '<div class="impact-row">' +
      '<span class="lane-name">' + escapeHtml(DB_LABELS[db] || db) + '</span>' +
      '<div class="impact-bars">' +
        '<span class="impact-bar is-indexed" title="With indexes: ' + (indexed ? formatTime(indexed.avg) : "not measured") + '"><i style="--w:' + indexedWidth.toFixed(1) + '%"></i></span>' +
        '<span class="impact-bar" title="Without indexes: ' + (plain ? formatTime(plain.avg) : "not measured") + '"><i style="--w:' + plainWidth.toFixed(1) + '%"></i></span>' +
      '</div>' +
      '<span class="impact-delta ' + impact.cls + '" title="' + escapeAttr(impact.title) + '">' + impact.text + '</span>' +
      '</div>';
  }).join("");

  const title = group.name === "Indexing Impact"
    ? "Indexing impact"
    : "Indexing impact: " + group.name;
  return '<article class="query">' +
    '<div class="query-head"><h3 class="query-title">' + escapeHtml(title) + '</h3>' +
    '<span class="query-meta">Δ vs unindexed</span></div>' +
    '<div class="impact">' +
      '<div class="impact-legend"><span class="legend-indexed">With indexes</span><span>Without indexes</span></div>' +
      rows +
    '</div>' +
    renderImpactDetails(group) +
    '</article>';
}

function impactLabel(indexedAvg, plainAvg) {
  if (!Number.isFinite(indexedAvg) || !Number.isFinite(plainAvg) || plainAvg <= 0) {
    return { text: "—", cls: "is-flat", title: "Not measured" };
  }
  const pct = ((plainAvg - indexedAvg) / plainAvg) * 100;
  const text = (pct >= 0 ? "−" : "+") + Math.abs(pct).toFixed(0) + "%";
  const cls = Math.abs(pct) < 1 ? "is-flat" : pct > 0 ? "" : "is-slower";
  const title = pct >= 0
    ? pct.toFixed(0) + "% faster with indexes"
    : Math.abs(pct).toFixed(0) + "% slower with indexes";
  return { text: text, cls: cls, title: title };
}

function renderStatsDetails(stats) {
  const rows = orderedStats(stats).map((entry) =>
    '<tr><td>' + escapeHtml(DB_LABELS[entry[0]] || entry[0]) + '</td>' +
    '<td>' + formatTime(entry[1].min) + '</td>' +
    '<td>' + formatTime(entry[1].median) + '</td>' +
    '<td>' + formatTime(entry[1].max) + '</td>' +
    '<td>' + formatTime(entry[1].stdev) + '</td></tr>'
  ).join("");
  return '<details class="split"><summary>Split times</summary>' +
    '<table><thead><tr><th>Engine</th><th>Min</th><th>Median</th><th>Max</th><th>σ</th></tr></thead>' +
    '<tbody>' + rows + '</tbody></table></details>';
}

function renderImpactDetails(group) {
  const databases = Array.from(new Set(Object.keys(group.indexed).concat(Object.keys(group.plain))));
  const ordered = DB_ORDER.filter((db) => databases.indexOf(db) !== -1)
    .concat(databases.filter((db) => DB_ORDER.indexOf(db) === -1));
  const rows = ordered.map((db) => {
    const indexed = group.indexed[db];
    const plain = group.plain[db];
    const impact = impactLabel(indexed && indexed.avg, plain && plain.avg);
    return '<tr><td>' + escapeHtml(DB_LABELS[db] || db) + '</td>' +
      '<td>' + (indexed ? formatTime(indexed.avg) : "—") + '</td>' +
      '<td>' + (plain ? formatTime(plain.avg) : "—") + '</td>' +
      '<td>' + impact.text + '</td></tr>';
  }).join("");
  return '<details class="split"><summary>Indexed vs unindexed</summary>' +
    '<table><thead><tr><th>Engine</th><th>Indexed</th><th>Unindexed</th><th>Δ</th></tr></thead>' +
    '<tbody>' + rows + '</tbody></table></details>';
}

function renderCrudPanel(crud) {
  const names = Object.keys(crud).filter(isCrudResult).filter((name) => hasAnyStats(crud[name]));
  names.sort((a, b) => crudRank(a) - crudRank(b) || a.localeCompare(b));
  ui.crudPanel.innerHTML = names.length
    ? names.map((name) => renderQueryCard(name, crud[name])).join("")
    : '<div class="empty-board"><p class="empty-sub">No CRUD timings in this run. Enable the CRUD suite and run again.</p></div>';
}

function isCrudResult(name) {
  if (name.indexOf("Indexes)") !== -1) return false;
  return /(?:^|\s)Operation$/.test(name) || name.indexOf("Parallel ") === 0;
}

function crudRank(name) {
  const index = CRUD_ORDER.indexOf(name);
  if (index !== -1) return index;
  return name.indexOf("Parallel ") === 0 ? 10 : 20;
}

function orderedStats(stats) {
  if (!stats) return [];
  const names = DB_ORDER.filter((db) => stats[db]).concat(
    Object.keys(stats).filter((db) => DB_ORDER.indexOf(db) === -1)
  );
  return names.filter((db) => stats[db] && Number.isFinite(stats[db].avg)).map((db) => [db, stats[db]]);
}

function hasAnyStats(stats) {
  if (!stats) return false;
  return Object.keys(stats).some((db) => stats[db] && Number.isFinite(stats[db].avg));
}

function renderFiles() {
  if (!state.files.length) {
    ui.filesList.innerHTML = '<p class="placeholder">Run <strong>Generate reports</strong> to collect CSVs, PNG charts, and a text summary here.</p>';
    return;
  }
  const order = { txt: 0, csv: 1, png: 2 };
  const files = state.files.slice().sort((a, b) => {
    const rankA = Object.prototype.hasOwnProperty.call(order, a.ext) ? order[a.ext] : 9;
    const rankB = Object.prototype.hasOwnProperty.call(order, b.ext) ? order[b.ext] : 9;
    return rankA - rankB || b.modified - a.modified;
  });
  ui.filesList.innerHTML = files.map((file) => {
    const kind = file.ext === "png" ? "chart" : file.ext === "csv" ? "csv" : file.ext === "txt" ? "report" : (file.ext || "file");
    const href = state.preview ? "#" : "/reports/" + file.path.split("/").map(encodeURIComponent).join("/");
    const preview = state.preview ? ' data-preview="1"' : ' target="_blank" rel="noopener"';
    return '<a class="file-row" href="' + href + '"' + preview + '>' +
      '<span class="file-type">' + escapeHtml(kind) + '</span>' +
      '<span class="file-name" title="' + escapeAttr(file.path) + '">' + escapeHtml(file.path) + '</span>' +
      '<span class="file-size">' + formatBytes(file.size) + '</span>' +
      '<span class="file-open">OPEN</span></a>';
  }).join("");
}

function renderReportDir() {
  const dir = state.status && state.status.report_dir ? state.status.report_dir : "";
  ui.reportDir.textContent = dir;
  ui.reportDir.title = dir;
}

function selectTab(tab) {
  state.activeTab = tab === "crud" ? "crud" : "queries";
  const queries = state.activeTab === "queries";
  ui.tabQueries.classList.toggle("is-active", queries);
  ui.tabCrud.classList.toggle("is-active", !queries);
  ui.tabQueries.setAttribute("aria-selected", String(queries));
  ui.tabCrud.setAttribute("aria-selected", String(!queries));
  ui.queryPanel.classList.toggle("hidden", !queries);
  ui.crudPanel.classList.toggle("hidden", queries);
}

function syncButtons() {
  const running = Boolean(state.job && state.job.status === "running");
  const online = Boolean(state.status && state.status.connected > 0);
  const hasResults = Boolean(state.results && (
    Object.keys(state.results.queries || {}).length > 0 || Object.keys(state.results.crud || {}).length > 0
  ));
  const blocked = state.preview || state.busy;

  ui.runBtn.disabled = blocked || running || !online;
  ui.seedBtn.disabled = blocked || running || !online;
  ui.reportBtn.disabled = blocked || running || !hasResults;
  ui.reconnectBtn.disabled = blocked || running;
  ui.clearBtn.disabled = blocked || running || !hasResults;
  ui.runBtn.textContent = running ? "Running…" : "Run benchmarks";
}

/* -- preview ------------------------------------------------------- */

function enterPreview(error) {
  state.preview = true;
  state.status = demoStatus();
  state.results = demoResults();
  state.files = demoFiles();
  state.job = state.status.job;

  const banner = document.createElement("div");
  banner.className = "preview-banner";
  banner.innerHTML = "<strong>Preview mode.</strong> The dashboard API is not reachable, so the numbers below are sample data. " +
    'Start it with <code>python main.py --serve</code> to benchmark real databases.';
  const layout = document.querySelector(".layout");
  layout.parentNode.insertBefore(banner, layout);
  ui.footerNote.textContent = "Preview mode — sample data.";
  renderAll();
  if (error) {
    console.warn("Dashboard API unavailable:", error);
  }
}

function demoStatus() {
  return {
    databases: DB_ORDER.map((name) => ({ name: name, connected: true, error: "" })),
    connected: 4,
    result_count: 5,
    report_dir: "benchmark_reports",
    defaults: { dataset_size: 1000, iterations: 5 },
    job: {
      status: "done",
      action: "benchmark",
      error: null,
      started_at: null,
      finished_at: null,
      elapsed: 42.3,
      message: "Finished 5 iteration(s) of: Simple SELECT, JOIN Query, Aggregation Query, indexing impact, CRUD suite.",
      log: [
        "09:41:02 [INFO] Connected to sqlserver",
        "09:41:02 [INFO] Connected to postgresql",
        "09:41:02 [INFO] Connected to mongodb",
        "09:41:02 [INFO] Connected to redis",
        "09:41:03 [INFO] Benchmarking: Simple SELECT",
        "09:41:04 [INFO] Iteration 1/5",
        "09:41:05 [INFO] Benchmarking: JOIN Query",
        "09:41:12 [INFO] Benchmarking: Aggregation Query",
        "09:41:18 [INFO] Benchmarking: Indexing Impact",
        "09:41:27 [INFO] Benchmarking CRUD operations with 5 iterations...",
        "09:41:58 [INFO] Benchmarking parallel operations with 5 iterations...",
        "09:42:11 [INFO] Database initialization complete.",
        "09:42:14 [INFO] Generated comprehensive text report at benchmark_reports/benchmark_report_20250101_094214.txt"
      ]
    }
  };
}

function demoResults() {
  return {
    queries: {
      "Simple SELECT": demoSeries({ postgresql: 0.0062, sqlserver: 0.0094, mongodb: 0.0118, redis: 0.0173 }),
      "JOIN Query": demoSeries({ postgresql: 0.0214, sqlserver: 0.0268, mongodb: 0.0389, redis: 0.0842 }),
      "Aggregation Query": demoSeries({ postgresql: 0.0143, sqlserver: 0.0161, mongodb: 0.0235, redis: 0.0092 }),
      "Indexing Impact (With Indexes)": demoSeries({ postgresql: 0.0071, sqlserver: 0.0102, mongodb: 0.0131, redis: 0.0181 }),
      "Indexing Impact (Without Indexes)": demoSeries({ postgresql: 0.0129, sqlserver: 0.0163, mongodb: 0.0178, redis: 0.0184 })
    },
    crud: {
      "INSERT Operation": demoSeries({ postgresql: 0.0042, sqlserver: 0.0061, mongodb: 0.0038, redis: 0.0021 }),
      "SELECT Operation": demoSeries({ postgresql: 0.0063, sqlserver: 0.0091, mongodb: 0.0119, redis: 0.0171 }),
      "UPDATE Operation": demoSeries({ postgresql: 0.0048, sqlserver: 0.0073, mongodb: 0.0062, redis: 0.0029 }),
      "DELETE Operation": demoSeries({ postgresql: 0.0044, sqlserver: 0.0069, mongodb: 0.0058, redis: 0.0026 }),
      "Parallel SELECT": demoSeries({ postgresql: 0.0138, sqlserver: 0.0191, mongodb: 0.0244, redis: 0.0311 }),
      "Parallel INSERT": demoSeries({ postgresql: 0.0091, sqlserver: 0.0127, mongodb: 0.0071, redis: 0.0044 })
    }
  };
}

function demoSeries(values) {
  const out = {};
  Object.keys(values).forEach((db) => {
    const avg = values[db];
    out[db] = {
      avg: avg,
      min: avg * 0.86,
      max: avg * 1.19,
      median: avg * 0.97,
      stdev: avg * 0.065
    };
  });
  return out;
}

function demoFiles() {
  const now = Date.now() / 1000;
  return [
    { path: "benchmark_report_20250101_094214.txt", size: 6240, modified: now, ext: "txt" },
    { path: "csv_data/simple_select_20250101_094214.csv", size: 1180, modified: now - 2, ext: "csv" },
    { path: "csv_data/crud_operations_20250101_094214.csv", size: 2210, modified: now - 3, ext: "csv" },
    { path: "graphs/overall_performance_20250101_094214.png", size: 96400, modified: now - 4, ext: "png" },
    { path: "graphs/index_impact_indexing_impact_20250101_094214.png", size: 78900, modified: now - 5, ext: "png" }
  ];
}

function previewToast() {
  toast("Preview mode — run python main.py --serve for live benchmarks.", "warn");
}

/* -- helpers ------------------------------------------------------- */

function clampInt(value, min, max, fallback) {
  const parsed = parseInt(value, 10);
  if (!Number.isFinite(parsed)) return fallback;
  return Math.min(max, Math.max(min, parsed));
}

function formatTime(seconds) {
  if (!Number.isFinite(seconds)) return "—";
  const ms = seconds * 1000;
  if (ms >= 1000) return seconds.toFixed(2) + " s";
  if (ms >= 10) return ms.toFixed(1) + " ms";
  if (ms >= 0.1) return ms.toFixed(2) + " ms";
  return (ms * 1000).toFixed(0) + " µs";
}

function formatDuration(seconds) {
  if (!Number.isFinite(seconds)) return "—";
  if (seconds < 60) return seconds.toFixed(1) + "s";
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  return minutes + "m " + String(rest).padStart(2, "0") + "s";
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) return "—";
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / (1024 * 1024)).toFixed(1) + " MB";
}

function shorten(text, limit) {
  const value = String(text || "");
  return value.length > limit ? value.slice(0, limit - 1) + "…" : value;
}

function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  }[character]));
}

function escapeAttr(value) {
  return escapeHtml(value);
}

function toast(message, kind) {
  const type = kind || "warn";
  ui.toast.textContent = message || "Done.";
  ui.toast.className = "toast is-visible is-" + type;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    ui.toast.className = "toast";
  }, 4500);
}
