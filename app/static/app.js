"use strict";

const DEFAULT_TASK =
  "Analyze the financial reports and transcripts for the last three quarters and provide a qualitative " +
  "forecast for the upcoming quarter. Your forecast must identify key financial trends (e.g., revenue growth, " +
  "margin pressure), summarize management's stated outlook, and highlight any significant risks or " +
  "opportunities mentioned.";

const SERIES = { blue: "#257de0", orange: "#f47230" };
const STAGES = {
  syncing_documents: "Syncing documents from screener.in",
  indexing_transcripts: "Indexing transcripts",
  agent_reasoning: "Agent reasoning",
  validating: "Validating output (guardrails)",
};
const TOOL_LABEL = {
  financial_data_extractor: "FinancialDataExtractorTool",
  qualitative_analysis: "QualitativeAnalysisTool",
  market_data: "MarketDataTool",
};

const $ = (sel, root = document) => root.querySelector(sel);
const charts = [];

// ------------------------------------------------------------------ helpers
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmt(n, digits = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return "–";
  return Number(n).toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
function signed(n, suffix = "%", digits = 1) {
  if (n === null || n === undefined) return "–";
  const s = Number(n).toFixed(digits);
  return (n > 0 ? "+" : "") + s + suffix;
}
async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const text = await res.text();
  let body;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  if (!res.ok) {
    const detail = body && (body.error || body.detail) ? (body.error || JSON.stringify(body.detail)) : res.statusText;
    const err = new Error(detail);
    err.body = body;
    err.status = res.status;
    throw err;
  }
  return body;
}
function badge(text, tone) {
  return `<span class="badge ${tone}">${esc(text)}</span>`;
}
function directionTone(d) {
  return { improving: "good", deteriorating: "bad", mixed: "warn", stable: "neutral" }[d] || "neutral";
}
function list(el, items, render = (x) => esc(x)) {
  el.innerHTML = items && items.length ? items.map((x) => `<li>${render(x)}</li>`).join("") : `<li class="muted">None reported</li>`;
}

// ------------------------------------------------------------------ tabs
function showTab(name) {
  document.querySelectorAll(".tab[data-tab]").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  if (name === "documents") loadDocuments();
  if (name === "history") loadHistory();
}

// ------------------------------------------------------------------ health
async function loadHealth() {
  const set = (id, tone, text) => {
    const el = $(id);
    el.className = `pill ${tone}`;
    el.innerHTML = `<span class="dot"></span>${esc(text)}`;
  };
  try {
    const h = await api("/health");
    set("#pill-db", h.database.ok ? "ok" : "bad", h.database.ok ? "MySQL connected" : "MySQL unreachable");
    set("#pill-llm", "ok", `${h.llm.provider}:${h.llm.model}`);
  } catch {
    set("#pill-db", "bad", "API unreachable");
  }
  try {
    const docs = await api("/api/v1/documents");
    const parsed = docs.filter((d) => d.status === "parsed");
    const quarters = new Set(parsed.map((d) => d.period_label));
    set("#pill-docs", parsed.length ? "ok" : "warn", parsed.length ? `${parsed.length} docs · ${quarters.size} quarters` : "No documents yet");
  } catch {
    set("#pill-docs", "warn", "Documents unknown");
  }
}

// ------------------------------------------------------------------ run + trace
let timerHandle = null;

function renderTrace(events, status) {
  const running = status === "running";
  const items = [];
  const open = {};
  for (const e of events) {
    if (e.type === "stage") {
      items.forEach((i) => { if (i.kind === "stage") i.state = "done"; });
      const label = STAGES[e.stage] || e.stage;
      items.push({ kind: "stage", state: "running", title: e.attempt > 1 ? `${label} (retry ${e.attempt})` : label, meta: `t+${e.t}s` });
    } else if (e.type === "tool_start") {
      const item = { kind: "tool", state: "running", title: TOOL_LABEL[e.tool] || e.tool, meta: JSON.stringify(e.args) };
      open[e.tool] = item;
      items.push(item);
    } else if (e.type === "tool_end") {
      const item = open[e.tool];
      if (item) {
        item.state = e.error ? "failed" : "done";
        item.meta = `${JSON.stringify(e.args)} · ${e.duration_ms} ms · ${fmt(e.output_chars)} chars${e.error ? " · " + e.error : ""}`;
        delete open[e.tool];
      }
    }
  }
  if (!running) items.forEach((i) => { if (i.state === "running") i.state = status === "failed" ? "failed" : "done"; });
  $("#trace-list").innerHTML = items
    .map((i) => `<li class="${i.state}"><b>${esc(i.title)}</b><span class="meta">${esc(i.meta)}</span></li>`)
    .join("");
}

async function runForecast() {
  const btn = $("#run-btn");
  btn.disabled = true;
  btn.textContent = "Running…";
  $("#error-card").hidden = true;
  $("#trace").hidden = false;
  $("#trace-list").innerHTML = "";
  const started = Date.now();
  clearInterval(timerHandle);
  timerHandle = setInterval(() => { $("#timer").textContent = ((Date.now() - started) / 1000).toFixed(1) + "s"; }, 100);

  const payload = {
    task: $("#task").value.trim(),
    quarters: Number($("#quarters").value),
    include_market_data: $("#market").checked,
    refresh_documents: $("#refresh").checked,
  };
  try {
    const job = await api("/api/v1/forecast/jobs", { method: "POST", body: JSON.stringify(payload) });
    let state;
    do {
      await new Promise((r) => setTimeout(r, 1000));
      state = await api(`/api/v1/forecast/jobs/${job.request_id}`);
      renderTrace(state.events, state.status);
    } while (state.status === "running");

    if (state.status === "success") renderReport(state.result);
    else showError(state.result?.error || "Forecast failed", job.request_id);
  } catch (err) {
    showError(err.message);
  } finally {
    clearInterval(timerHandle);
    btn.disabled = false;
    btn.textContent = "Run forecast";
    loadHealth();
  }
}

function showError(message, requestId) {
  $("#report").hidden = true;
  $("#empty-state").hidden = true;
  const card = $("#error-card");
  card.hidden = false;
  card.textContent = `The forecast failed.\n\n${message}${requestId ? `\n\nRequest ${requestId} was logged to MySQL with status "failed".` : ""}`;
}

// ------------------------------------------------------------------ report
function renderReport(resp) {
  const r = resp.report;
  const meta = resp.metadata || {};
  const root = $("#report");
  root.innerHTML = "";
  root.appendChild($("#report-template").content.cloneNode(true));
  const f = (name) => root.querySelector(`[data-f="${name}"]`);
  $("#empty-state").hidden = true;
  root.hidden = false;

  const fc = r.forecast;
  f("eyebrow").textContent = `${r.company} · ${r.ticker} · quarters analysed: ${r.quarters_analyzed.join(", ")}`;
  f("title").textContent = `${fc.horizon} outlook`;
  f("summary").textContent = fc.summary;
  f("badges").innerHTML = [
    badge(`Revenue: ${fc.expected_revenue_direction}`, directionTone(fc.expected_revenue_direction)),
    badge(`Margin: ${fc.expected_margin_direction}`, directionTone(fc.expected_margin_direction)),
    badge(`Confidence: ${fc.confidence}`, { high: "good", medium: "neutral", low: "warn" }[fc.confidence]),
    badge(`Sentiment: ${r.management_outlook.sentiment.replace(/_/g, " ")}`, "neutral"),
  ].join("");

  // KPIs from deterministic snapshot
  const snap = r.financial_snapshot || [];
  const latest = snap[snap.length - 1] || {};
  const trend = (r.computed_trends || [])[(r.computed_trends || []).length - 1] || {};
  const delta = (v, suffix, label) => v === null || v === undefined ? `<span class="muted">${label}: n/a</span>`
    : `<span class="${v >= 0 ? "up" : "down"}">${signed(v, suffix, suffix === " bps" ? 0 : 1)}</span> ${label}`;
  const kpis = [
    ["Revenue (₹ cr)", fmt(latest.revenue_cr), delta(trend.revenue_qoq_pct, "%", "QoQ") + " · " + delta(trend.revenue_yoy_pct, "%", "YoY")],
    ["Operating margin", latest.operating_margin_pct != null ? fmt(latest.operating_margin_pct, 1) + "%" : "–", delta(trend.operating_margin_change_bps, " bps", "QoQ")],
    ["Net profit (₹ cr)", fmt(latest.net_profit_cr), delta(trend.net_profit_yoy_pct, "%", "YoY")],
    ["Net margin", latest.net_margin_pct != null ? fmt(latest.net_margin_pct, 1) + "%" : "–", delta(trend.net_margin_change_bps, " bps", "QoQ")],
    ["Deal TCV", latest.tcv_usd_bn != null ? `$${fmt(latest.tcv_usd_bn, 1)} bn` : "–", `<span class="muted">${esc(latest.label || "")}</span>`],
  ];
  f("kpis").innerHTML = kpis.map(([l, v, d]) => `<div class="kpi"><div class="k-label">${l}</div><div class="k-value">${v}</div><div class="k-delta">${d}</div></div>`).join("");

  drawCharts(snap, f("rev-chart"), f("margin-chart"));

  f("horizon").textContent = fc.horizon;
  f("rev-outlook").textContent = fc.revenue_outlook;
  f("margin-outlook").textContent = fc.margin_outlook;
  list(f("assumptions"), fc.key_assumptions);
  list(f("watch"), fc.watch_items);

  f("trends-table").querySelector("tbody").innerHTML = r.financial_trends.map((t) => `
    <tr><td><b>${esc(t.metric.replace(/_/g, " "))}</b></td>
    <td>${badge(t.direction, directionTone(t.direction))}</td>
    <td class="num">${t.latest_value != null ? fmt(t.latest_value, t.latest_value % 1 ? 1 : 0) + " " + esc(t.unit || "") : "–"}</td>
    <td>${esc(t.commentary)}</td></tr>`).join("");

  const mo = r.management_outlook;
  const pos = ((mo.sentiment_score + 1) / 2) * 100;
  f("sentiment").innerHTML = `<div class="meter" role="img" aria-label="Sentiment ${mo.sentiment_score}"><div class="needle" style="left:${pos}%"></div></div>
    <span><b>${esc(mo.sentiment.replace(/_/g, " "))}</b> <span class="muted">(${signed(mo.sentiment_score, "", 2)})</span></span>`;
  f("mgmt-summary").textContent = mo.summary;
  f("themes").innerHTML = (mo.recurring_themes || []).map((t) => `<span class="chip">${esc(t)}</span>`).join("") || `<span class="muted">None</span>`;
  list(f("fls"), mo.key_forward_looking_statements);

  const signal = (tones) => (s) => `${badge(s.impact + " impact", tones[s.impact])}
    <div>${esc(s.description)}</div>
    <div>${(s.citations || []).map((c) => `<span class="cite">${esc(c.quarter ? c.quarter + " · " : "")}${esc(c.source)}</span>`).join("")}</div>`;
  list(f("risks"), r.risks, signal({ high: "bad", medium: "warn", low: "neutral" }));
  list(f("opps"), r.opportunities, signal({ high: "good", medium: "good", low: "neutral" }));

  renderSnapshot(f("snapshot"), snap);
  renderMarket(f("market"), r.market_context);

  const events = r.guardrail_events || [];
  f("guardrails").innerHTML = `<div class="kv">
      <div>Model</div><div class="mono">${esc(meta.model || "–")}</div>
      <div>Latency</div><div>${meta.latency_ms ? (meta.latency_ms / 1000).toFixed(1) + " s" : "–"}</div>
      <div>Attempts</div><div>${esc(meta.attempts ?? "–")}</div>
      <div>Tool calls</div><div>${(meta.tool_calls || []).map((t) => esc(TOOL_LABEL[t.tool] || t.tool)).join(" → ") || "–"}</div>
      <div>Request ID</div><div class="mono">${esc(resp.request_id)}</div></div>
    <div class="label">Guardrail events</div>
    <ul class="events">${events.length ? events.map((e) => `<li>${esc(e)}</li>`).join("") : "<li>No corrections needed</li>"}</ul>`;

  list(f("sources"), r.data_sources, (s) => `<b>${esc(s.label)}</b> ${esc(s.doc_type)}: ${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.url)}</a>` : esc((s.local_path || "local").split(/[\\/]/).slice(-3).join("/"))}`);
  f("notes").textContent = r.analyst_notes ? `Analyst notes: ${r.analyst_notes}` : "";

  const json = JSON.stringify(resp, null, 2);
  f("json").textContent = json;
  f("copy").addEventListener("click", async () => {
    await navigator.clipboard.writeText(json);
    f("copy").textContent = "Copied";
    setTimeout(() => (f("copy").textContent = "Copy JSON"), 1500);
  });
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function renderSnapshot(table, snap) {
  if (!snap.length) { table.innerHTML = `<tr><td class="muted">No financial data</td></tr>`; return; }
  const rows = [
    ["Revenue (₹ cr)", "revenue_cr", 0], ["Operating profit (₹ cr)", "operating_profit_cr", 0],
    ["Operating margin %", "operating_margin_pct", 2], ["Net profit (₹ cr)", "net_profit_cr", 0],
    ["Net margin %", "net_margin_pct", 2], ["EPS (₹)", "eps", 2], ["Revenue (USD mn)", "revenue_usd_mn", 0],
    ["CC growth YoY %", "cc_growth_yoy_pct", 1], ["Headcount", "headcount", 0], ["Attrition %", "attrition_pct", 1],
    ["Deal TCV (USD bn)", "tcv_usd_bn", 1],
  ];
  const head = `<thead><tr><th>Metric</th>${snap.map((q) => `<th class="num">${esc(q.label)}</th>`).join("")}<th>Method (latest)</th></tr></thead>`;
  const last = snap[snap.length - 1];
  const body = rows.map(([label, key, d]) => `<tr><td>${label}</td>${snap.map((q) => `<td class="num">${fmt(q[key], d)}</td>`).join("")}
    <td class="mono">${esc((last.extraction_method || {})[key] || "")}</td></tr>`).join("");
  const warnings = snap.flatMap((q) => (q.warnings || []).map((w) => `${q.label}: ${w}`));
  table.innerHTML = head + `<tbody>${body}</tbody>` +
    (warnings.length ? `<tfoot><tr><td colspan="${snap.length + 2}" class="muted small">${warnings.map(esc).join("<br>")}</td></tr></tfoot>` : "");
}

function renderMarket(el, m) {
  if (!m) { el.innerHTML = `<p class="muted">Market data not requested.</p>`; return; }
  if (m.available === false) { el.innerHTML = `<p class="muted">Unavailable: ${esc(m.error)}</p>`; return; }
  el.innerHTML = `<div class="kv">
    <div>Price</div><div><b>${m.currency === "INR" ? "₹" : esc(m.currency || "")}${fmt(m.price, 2)}</b> <span class="${m.day_change_pct >= 0 ? "up" : "down"}">${signed(m.day_change_pct)}</span></div>
    <div>1-month return</div><div>${signed(m.return_1m_pct)}</div>
    <div>3-month return</div><div>${signed(m.return_3m_pct)}</div>
    <div>52-week range</div><div>${fmt(m.fifty_two_week_low, 0)} – ${fmt(m.fifty_two_week_high, 0)}</div>
    <div>As of</div><div class="muted">${esc(m.as_of ? new Date(m.as_of).toLocaleString() : "–")} · ${esc(m.source)}</div></div>`;
}

function drawCharts(snap, revCanvas, marginCanvas) {
  charts.splice(0).forEach((c) => c.destroy());
  if (typeof Chart === "undefined" || !snap.length) return;
  const labels = snap.map((q) => q.label);
  const common = {
    responsive: true, maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    plugins: { tooltip: { backgroundColor: "#101828", padding: 10, cornerRadius: 6 } },
    scales: {
      x: { grid: { display: false }, ticks: { color: "#667085" }, border: { color: "#e4e7ec" } },
      y: { grid: { color: "#f2f4f7" }, ticks: { color: "#667085" }, border: { display: false } },
    },
  };
  charts.push(new Chart(revCanvas, {
    type: "bar",
    data: { labels, datasets: [{ label: "Revenue (₹ cr)", data: snap.map((q) => q.revenue_cr), backgroundColor: SERIES.blue,
      borderRadius: { topLeft: 4, topRight: 4 }, borderSkipped: "bottom", maxBarThickness: 56 }] },
    options: { ...common, plugins: { ...common.plugins, legend: { display: false },
      tooltip: { ...common.plugins.tooltip, callbacks: { label: (c) => ` ₹${fmt(c.parsed.y)} cr` } } },
      scales: { ...common.scales, y: { ...common.scales.y, beginAtZero: true, ticks: { ...common.scales.y.ticks, callback: (v) => fmt(v) } } } },
  }));
  const line = (label, key, color) => ({ label, data: snap.map((q) => q[key]), borderColor: color, backgroundColor: color,
    borderWidth: 2, pointRadius: 4, pointHoverRadius: 6, pointBorderColor: "#fff", pointBorderWidth: 2, tension: 0, spanGaps: true });
  charts.push(new Chart(marginCanvas, {
    type: "line",
    data: { labels, datasets: [line("Operating margin", "operating_margin_pct", SERIES.blue), line("Net margin", "net_margin_pct", SERIES.orange)] },
    options: { ...common, plugins: { ...common.plugins, legend: { position: "top", align: "end", labels: { usePointStyle: true, boxWidth: 8, color: "#475467" } },
      tooltip: { ...common.plugins.tooltip, callbacks: { label: (c) => ` ${c.dataset.label}: ${fmt(c.parsed.y, 2)}%` } } },
      scales: { ...common.scales, y: { ...common.scales.y, ticks: { ...common.scales.y.ticks, callback: (v) => v + "%" } } } },
  }));
}

// ------------------------------------------------------------------ documents
async function loadDocuments() {
  const tbody = $("#docs-table tbody");
  try {
    const docs = await api("/api/v1/documents");
    tbody.innerHTML = docs.length ? docs.map((d) => `<tr>
      <td><b>${esc(d.period_label)}</b></td><td>${esc(d.doc_type)}</td>
      <td><span class="status ${esc(d.status)}">${esc(d.status)}</span></td><td>${esc(d.pages ?? "–")}</td>
      <td class="mono">${d.url ? `<a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(new URL(d.url).hostname)}</a>` : esc((d.local_path || "").split(/[\\/]/).slice(-3).join("/"))}</td>
      <td class="small muted">${esc(d.note || "")}</td></tr>`).join("")
      : `<tr><td colspan="6" class="muted">No documents yet. Click "Sync documents".</td></tr>`;
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6" class="muted">${esc(err.message)}</td></tr>`;
  }
}

async function syncDocuments() {
  const btn = $("#sync-btn");
  btn.disabled = true; btn.textContent = "Syncing…";
  try {
    await api("/api/v1/documents/sync?quarters=3", { method: "POST" });
  } catch (err) {
    alertInline(err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Sync documents";
    loadDocuments(); loadHealth();
  }
}

async function showFinancials() {
  const pre = $("#fin-json");
  pre.hidden = false;
  pre.textContent = "Extracting…";
  try {
    pre.textContent = JSON.stringify(await api("/api/v1/documents/financials?quarters=3"), null, 2);
  } catch (err) {
    pre.textContent = err.message;
  }
}

function alertInline(message) {
  const pre = $("#fin-json");
  pre.hidden = false;
  pre.textContent = message;
}

// ------------------------------------------------------------------ history
async function loadHistory() {
  const tbody = $("#history-table tbody");
  try {
    const rows = await api("/api/v1/requests?limit=50");
    tbody.innerHTML = rows.length ? rows.map((r) => `<tr class="${r.status === "success" ? "clickable" : ""}" data-id="${esc(r.request_id)}">
      <td>${esc(new Date(r.created_at + "Z").toLocaleString())}</td>
      <td><span class="status ${esc(r.status)}">${esc(r.status)}</span></td>
      <td class="mono">${esc(r.model || "–")}</td><td>${r.latency_ms ? (r.latency_ms / 1000).toFixed(1) + " s" : "–"}</td>
      <td>${esc(r.task.slice(0, 90))}${r.task.length > 90 ? "…" : ""}${r.error ? `<div class="small" style="color:var(--bad)">${esc(r.error.slice(0, 160))}</div>` : ""}</td>
      <td class="mono">${esc(r.request_id.slice(0, 8))}</td></tr>`).join("")
      : `<tr><td colspan="6" class="muted">No requests logged yet.</td></tr>`;
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="6" class="muted">${esc(err.message)}</td></tr>`;
  }
}

async function openHistoryRow(id) {
  const row = await api(`/api/v1/requests/${id}`);
  if (row.response) {
    showTab("forecast");
    $("#error-card").hidden = true;
    renderReport(row.response);
  }
}

// ------------------------------------------------------------------ init
document.addEventListener("DOMContentLoaded", () => {
  $("#task").value = DEFAULT_TASK;
  document.querySelectorAll(".tab[data-tab]").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
  document.querySelectorAll("[data-goto]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); showTab(a.dataset.goto); }));
  $("#run-btn").addEventListener("click", runForecast);
  $("#sync-btn").addEventListener("click", syncDocuments);
  $("#fin-btn").addEventListener("click", showFinancials);
  $("#history-refresh").addEventListener("click", loadHistory);
  $("#history-table tbody").addEventListener("click", (e) => {
    const tr = e.target.closest("tr.clickable");
    if (tr) openHistoryRow(tr.dataset.id);
  });
  loadHealth();
});
