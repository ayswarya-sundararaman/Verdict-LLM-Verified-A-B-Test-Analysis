const TOOL_LABELS = {
  check_sample_ratio_mismatch: "Sample ratio checked",
  run_conversion_test: "Conversion significance tested",
  run_revenue_test: "Revenue significance tested",
  compute_minimum_detectable_effect: "Minimum detectable effect computed",
  segment_by_cohort: "Cohort breakdown computed",
};

async function loadDashboard() {
  const [metricsRes, summaryRes] = await Promise.all([
    fetch("/api/metrics"),
    fetch("/api/summary"),
  ]);
  const metrics = await metricsRes.json();
  const summary = await summaryRes.json();
  render(metrics, summary);
}

function render(metrics, summary) {
  document.getElementById("experiment-name").textContent = metrics.experiment_name;
  document.getElementById("row-count").textContent = metrics.row_count.toLocaleString();

  renderSrmStrip(metrics.metrics.check_sample_ratio_mismatch);
  renderConversion(metrics.metrics.run_conversion_test);
  renderRevenue(metrics.metrics.run_revenue_test);
  renderCohortChart(metrics.metrics.segment_by_cohort);
  renderLedger(metrics.ledger);
  renderSummary(summary);
  renderSeal(summary.guardrail);
  renderRecommendation(summary.narrative);
}

function renderSrmStrip(srm) {
  const led = document.getElementById("srm-led");
  const text = document.getElementById("srm-text");
  if (!srm) { text.textContent = "No sample ratio reading yet."; return; }
  if (srm.srm_detected) {
    led.classList.add("bad");
    text.textContent = `Sample ratio mismatch detected (observed split ${srm.observed_ratio}, p=${srm.p_value}) — treat other readings as provisional.`;
  } else {
    led.classList.add("good");
    text.textContent = `Sample ratio nominal — observed split ${srm.observed_ratio}, expected ${srm.expected_ratio}.`;
  }
}

function pct(x) { return (x * 100).toFixed(2) + "%"; }

function renderConversion(r) {
  if (!r) return;
  document.getElementById("conversion-readout").textContent =
    `${pct(r.control_value)} → ${pct(r.treatment_value)}`;
  const sub = document.getElementById("conversion-sub");
  const sig = r.significant ? "significant" : "not significant";
  sub.textContent = `${r.relative_lift_pct > 0 ? "+" : ""}${r.relative_lift_pct}% relative · p=${r.p_value} · ${sig}`;
  sub.classList.add(r.relative_lift_pct >= 0 ? "pos" : "neg");
  document.getElementById("conversion-compare").innerHTML =
    barCompareHtml(r.control_value, r.treatment_value);
}

function renderRevenue(r) {
  if (!r) return;
  document.getElementById("revenue-readout").textContent =
    `$${r.control_value.toFixed(2)} → $${r.treatment_value.toFixed(2)}`;
  const sub = document.getElementById("revenue-sub");
  const sig = r.significant ? "significant" : "not significant";
  sub.textContent = `${r.relative_lift_pct > 0 ? "+" : ""}${r.relative_lift_pct}% relative · p=${r.p_value} · ${sig}`;
  sub.classList.add(r.relative_lift_pct >= 0 ? "pos" : "neg");
  document.getElementById("revenue-compare").innerHTML =
    barCompareHtml(r.control_value, r.treatment_value);
}

function barCompareHtml(controlVal, treatmentVal) {
  const max = Math.max(controlVal, treatmentVal, 0.0001);
  const cWidth = Math.max(4, (controlVal / max) * 100);
  const tWidth = Math.max(4, (treatmentVal / max) * 100);
  return `
    <div class="gauge-bar-row">
      <span class="gauge-bar-label">control</span>
      <span class="gauge-bar-track"><span class="gauge-bar-fill control" style="width:${cWidth}%"></span></span>
    </div>
    <div class="gauge-bar-row">
      <span class="gauge-bar-label">treatment</span>
      <span class="gauge-bar-track"><span class="gauge-bar-fill treatment" style="width:${tWidth}%"></span></span>
    </div>`;
}

function renderCohortChart(data) {
  const svg = document.getElementById("cohort-chart");
  svg.innerHTML = "";
  if (!data || !data.cohorts || !data.cohorts.length) return;

  const cohorts = data.cohorts;
  const w = 320, h = 160, padTop = 10, padBottom = 24, midY = h / 2;
  const barWidth = Math.min(46, (w - 20) / cohorts.length - 10);
  const maxAbs = Math.max(...cohorts.map((c) => Math.abs(c.relative_lift_pct)), 1);
  const scale = (h / 2 - padTop) / maxAbs;

  cohorts.forEach((c, i) => {
    const x = 20 + i * ((w - 30) / cohorts.length);
    const barH = Math.abs(c.relative_lift_pct) * scale;
    const y = c.relative_lift_pct >= 0 ? midY - barH : midY;
    const color = c.relative_lift_pct >= 0 ? "#55A97A" : "#C0574E";

    svg.insertAdjacentHTML(
      "beforeend",
      `<rect x="${x}" y="${y}" width="${barWidth}" height="${Math.max(barH, 1)}" style="fill:${color}" rx="2"></rect>
       <text x="${x + barWidth / 2}" y="${h - 6}" text-anchor="middle" font-size="10" style="fill:#90A3BA" font-family="IBM Plex Mono, monospace">wk ${c.cohort}</text>
       <text x="${x + barWidth / 2}" y="${c.relative_lift_pct >= 0 ? y - 4 : y + barH + 12}" text-anchor="middle" font-size="10" style="fill:${color}" font-family="IBM Plex Mono, monospace">${c.relative_lift_pct > 0 ? "+" : ""}${c.relative_lift_pct}%</text>`
    );
  });

  svg.insertAdjacentHTML(
    "beforeend",
    `<line x1="10" y1="${midY}" x2="${w - 10}" y2="${midY}" style="stroke:#28405C" stroke-width="1"></line>`
  );
}

function renderLedger(ledger) {
  const list = document.getElementById("ledger-list");
  list.innerHTML = "";
  ledger.forEach((entry) => {
    const li = document.createElement("li");
    li.textContent = TOOL_LABELS[entry.tool] || entry.tool;
    list.appendChild(li);
  });
}

function renderSummary(summary) {
  document.getElementById("narrative-text").textContent = summary.narrative;
  document.getElementById("mode-badge").textContent = summary.mode;

  const g = summary.guardrail;
  const line = document.getElementById("guardrail-line");
  if (g.passed) {
    line.textContent = `Guardrail: PASSED — all ${g.total_numeric_claims} numeric claims trace to a tool result.`;
    line.classList.add("pass");
  } else {
    const parts = [];
    if (g.unverified_claims.length) parts.push(`unverified numbers: ${g.unverified_claims.join(", ")}`);
    g.policy_flags.forEach((f) => parts.push(f));
    line.textContent = `Guardrail: FAILED — ${parts.join("; ")}`;
    line.classList.add("fail");
  }
}

function renderSeal(guardrail) {
  const slot = document.getElementById("seal-slot");
  const pass = guardrail.passed;
  slot.innerHTML = `
    <div class="seal ${pass ? "pass" : "fail"}">
      <div class="seal-inner">
        <span class="big">${pass ? "✓" : "!"}</span>
        ${pass ? "Verified" : "Review"}
      </div>
    </div>`;
}

function renderRecommendation(narrative) {
  const el = document.getElementById("recommendation");
  const valueEl = document.getElementById("rec-value");
  const match = narrative.match(/Recommendation:\s*(.+)/);
  const text = match ? match[1].trim() : "See field notes.";
  valueEl.textContent = text;

  el.classList.remove("ship", "hold", "no-ship");
  const lower = text.toLowerCase();
  if (lower.startsWith("do not ship") || lower.startsWith("not ship")) {
    el.classList.add("no-ship");
  } else if (lower.startsWith("ship")) {
    el.classList.add("ship");
  } else {
    el.classList.add("hold");
  }
}

document.getElementById("refresh-btn").addEventListener("click", async () => {
  const btn = document.getElementById("refresh-btn");
  const status = document.getElementById("footer-status");
  btn.disabled = true;
  status.textContent = "Recomputing…";
  try {
    await fetch("/api/refresh", { method: "POST" });
    await loadDashboard();
    status.textContent = "Updated just now.";
  } catch (e) {
    status.textContent = "Refresh failed — check server logs.";
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("simulate-btn").addEventListener("click", async () => {
  const btn = document.getElementById("simulate-btn");
  const status = document.getElementById("footer-status");
  btn.disabled = true;
  status.textContent = "Simulating 50 new signups…";
  try {
    const res = await fetch("/api/events/simulate?n=50", { method: "POST" });
    const data = await res.json();
    await loadDashboard();
    status.textContent = `Added ${data.inserted} rows — now ${data.row_count} total.`;
  } catch (e) {
    status.textContent = "Simulate failed — check server logs.";
  } finally {
    btn.disabled = false;
  }
});

// Auto-refresh: any open tab picks up new data (from the simulate button,
// a real event POST, or another visitor) without a manual click.
const POLL_INTERVAL_MS = 8000;
setInterval(() => {
  loadDashboard().catch(() => {
    document.getElementById("footer-status").textContent = "Auto-update paused — connection issue.";
  });
  checkChatStatus();
}, POLL_INTERVAL_MS);

loadDashboard();

// ---------- AI assistant (chat) ----------

const CHAT_CONVERSATION_ID =
  (crypto.randomUUID && crypto.randomUUID()) || String(Date.now()) + Math.random();
let CHAT_PROVIDER = null;

const SUGGESTED_QUESTIONS = [
  "Is the lift consistent across all cohorts, or is one driving it?",
  "Is this underpowered, or is the effect likely null?",
  "Is the revenue lift from more conversions or bigger baskets?",
  "Should I ship this or hold for more data?",
];

function chatMessagesEl() { return document.getElementById("chat-messages"); }

function appendChatMessage({ role, text, guardrail, pending, unavailable }) {
  const el = document.createElement("div");
  el.className = `chat-msg ${role}${pending ? " pending" : ""}${unavailable ? " unavailable" : ""}`;
  el.textContent = text;

  if (guardrail) {
    const badge = document.createElement("span");
    badge.className = `chat-msg-guardrail ${guardrail.passed ? "pass" : "fail"}`;
    badge.textContent = guardrail.passed
      ? `verified · ${guardrail.total_numeric_claims} numbers traced`
      : "unverified — numbers in this answer didn't all trace to a tool result";
    el.appendChild(badge);
  }

  chatMessagesEl().appendChild(el);
  chatMessagesEl().scrollTop = chatMessagesEl().scrollHeight;
  return el;
}

async function checkChatStatus() {
  try {
    const res = await fetch("/api/chat/status");
    const data = await res.json();
    CHAT_PROVIDER = data.provider;
    const badge = document.getElementById("chat-mode-badge");
    const input = document.getElementById("chat-input");
    const sendBtn = document.getElementById("chat-send-btn");

    if (!data.available) {
      badge.textContent = data.provider === "ollama" ? "local — not ready"
        : data.provider === "groq" ? "groq — not ready"
        : "demo mode";
      input.placeholder = data.reason || "Live assistant not configured on this deployment — see README.";
      input.disabled = true;
      sendBtn.disabled = true;
    } else {
      badge.textContent = data.provider === "ollama" ? "local · free"
        : data.provider === "groq" ? "groq · free"
        : "live";
      input.disabled = false;
      sendBtn.disabled = false;
    }
  } catch (e) {
    // status check failing shouldn't block the rest of the dashboard
  }
}

function renderSuggestionChips() {
  const container = document.getElementById("chat-suggestions");
  container.innerHTML = "";
  SUGGESTED_QUESTIONS.forEach((q) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chat-suggestion-chip";
    chip.textContent = q;
    chip.addEventListener("click", () => {
      document.getElementById("chat-input").value = q;
      document.getElementById("chat-form").requestSubmit();
    });
    container.appendChild(chip);
  });
}

document.getElementById("chat-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("chat-input");
  const sendBtn = document.getElementById("chat-send-btn");
  const question = input.value.trim();
  if (!question) return;

  appendChatMessage({ role: "user", text: question });
  input.value = "";
  input.disabled = true;
  sendBtn.disabled = true;
  const pendingText = CHAT_PROVIDER === "ollama"
    ? "Thinking… (local models can take a minute or two, especially the first question)"
    : "Thinking…";
  const pendingEl = appendChatMessage({ role: "assistant", text: pendingText, pending: true });

  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 480000); // 8 min ceiling — local models can be slow

    let res;
    try {
      res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ conversation_id: CHAT_CONVERSATION_ID, question }),
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timeoutId);
    }

    if (res.status === 429) {
      const data = await res.json();
      pendingEl.remove();
      appendChatMessage({ role: "assistant", text: data.detail || "Rate limited — try again shortly.", unavailable: true });
      return;
    }

    const data = await res.json();
    pendingEl.remove();
    appendChatMessage({
      role: "assistant",
      text: data.answer,
      guardrail: data.guardrail,
      unavailable: !data.available,
    });
  } catch (err) {
    pendingEl.remove();
    const timedOut = err.name === "AbortError";
    appendChatMessage({
      role: "assistant",
      text: timedOut
        ? "No response after 8 minutes — the local model is likely stuck. Check Activity Monitor for the 'ollama' process, or try restarting it."
        : "Something went wrong reaching the assistant.",
      unavailable: true,
    });
  } finally {
    input.disabled = false;
    sendBtn.disabled = false;
    input.focus();
  }
});

checkChatStatus();
renderSuggestionChips();
