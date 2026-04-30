const state = {
  services: {},
  sessions: [],
  logs: [],
  lastError: "暂无",
  pendingActions: new Set(),
  runtime: null,
  metrics: null,
};

const MAX_LOGS = 250;
const MAX_SESSIONS = 20;

const overallStatusEl = document.getElementById("overall-status");
const clockEl = document.getElementById("clock");
const lastErrorEl = document.getElementById("last-error");
const serviceGridEl = document.getElementById("service-grid");
const sessionListEl = document.getElementById("session-list");
const logListEl = document.getElementById("log-list");
const logFilterEl = document.getElementById("log-filter");
const actionHintEl = document.getElementById("action-hint");
const serviceTemplate = document.getElementById("service-card-template");
const cpuUsageEl = document.getElementById("cpu-usage");
const cpuMetaEl = document.getElementById("cpu-meta");
const cpuBarEl = document.getElementById("cpu-bar");
const memoryUsageEl = document.getElementById("memory-usage");
const memoryMetaEl = document.getElementById("memory-meta");
const memoryBarEl = document.getElementById("memory-bar");

function updateClock() {
  const now = new Date();
  clockEl.textContent = now.toLocaleTimeString("zh-CN", { hour12: false });
}

function setHint(text) {
  actionHintEl.textContent = text;
}

function setLastError(text) {
  state.lastError = text || "暂无";
  lastErrorEl.textContent = state.lastError;
}

function formatTime(value) {
  if (!value) {
    return "-";
  }
  try {
    return new Date(value).toLocaleTimeString("zh-CN", { hour12: false });
  } catch {
    return value;
  }
}

function formatUptime(seconds) {
  const total = Number(seconds || 0);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;

  if (hours > 0) {
    return `${hours}h ${minutes}m ${secs}s`;
  }
  if (minutes > 0) {
    return `${minutes}m ${secs}s`;
  }
  return `${secs}s`;
}

function statusText(status) {
  const mapping = {
    stopped: "已停止",
    starting: "启动中",
    running: "运行中",
    stopping: "停止中",
    error: "异常",
  };
  return mapping[status] || status || "未知";
}

function overallText(snapshot) {
  const statuses = Object.values(snapshot).map((item) => item.status);
  if (statuses.some((status) => status === "error")) {
    return "异常";
  }
  if (statuses.some((status) => ["running", "starting", "stopping"].includes(status))) {
    return "运行中";
  }
  return "已停止";
}

function formatPercent(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "--";
  }
  return `${Number(value).toFixed(1)}%`;
}

function setResourceCard(usageEl, metaEl, barEl, metric, availableText) {
  if (!metric || !metric.available) {
    usageEl.textContent = "--";
    metaEl.textContent = metric?.message || availableText;
    barEl.style.width = "0%";
    return;
  }

  const usage = Number(metric.usage_percent || 0);
  usageEl.textContent = formatPercent(usage);
  barEl.style.width = `${Math.max(0, Math.min(usage, 100))}%`;
}

function renderResources() {
  const metrics = state.metrics;
  setResourceCard(cpuUsageEl, cpuMetaEl, cpuBarEl, metrics?.cpu, "CPU 采样不可用");
  setResourceCard(memoryUsageEl, memoryMetaEl, memoryBarEl, metrics?.memory, "内存采样不可用");

  if (metrics?.cpu?.available) {
    cpuMetaEl.textContent = `总占用 ${formatPercent(metrics.cpu.usage_percent)}`;
  }

  if (metrics?.memory?.available) {
    memoryMetaEl.textContent =
      `已用 ${metrics.memory.used_mb} MB / 总计 ${metrics.memory.total_mb} MB，可用 ${metrics.memory.available_mb} MB`;
  }
}

function renderServices() {
  serviceGridEl.innerHTML = "";
  const services = Object.values(state.services);

  if (services.length === 0) {
    serviceGridEl.innerHTML = `<div class="empty-state">服务状态加载中</div>`;
    return;
  }

  for (const service of services) {
    const node = serviceTemplate.content.firstElementChild.cloneNode(true);
    node.dataset.status = service.status;
    node.querySelector(".service-title").textContent = service.name || service.key;
    node.querySelector(".service-status").textContent = statusText(service.status);
    node.querySelector(".service-pid").textContent = service.pid ?? "-";
    node.querySelector(".service-uptime").textContent = formatUptime(service.uptime_seconds);
    node.querySelector(".service-log-at").textContent = formatTime(service.last_log_at);
    node.querySelector(".service-exit-code").textContent = service.exit_code ?? "-";
    node.querySelector(".service-error").textContent = service.last_error || "暂无异常";

    node.querySelector(".service-start").addEventListener("click", () => invokeServiceAction(service.key, "start"));
    node.querySelector(".service-restart").addEventListener("click", () => invokeServiceAction(service.key, "restart"));
    node.querySelector(".service-stop").addEventListener("click", () => invokeServiceAction(service.key, "stop"));
    node.querySelector(".service-start").dataset.pendingKey = `${service.key}-start`;
    node.querySelector(".service-restart").dataset.pendingKey = `${service.key}-restart`;
    node.querySelector(".service-stop").dataset.pendingKey = `${service.key}-stop`;

    serviceGridEl.appendChild(node);
  }

  syncPendingButtons();
}

function currentSession() {
  return state.sessions[0] || null;
}

function createSession(seedText = "") {
  const session = {
    id: `session-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
    createdAt: new Date().toISOString(),
    asr: seedText,
    llmInput: "",
    llmOutput: "",
    ttsText: "",
    status: "processing",
  };
  state.sessions.unshift(session);
  state.sessions = state.sessions.slice(0, MAX_SESSIONS);
  return session;
}

function ensureSession(event) {
  if (event.type === "asr_text") {
    return createSession(event.text || "");
  }

  const existing = currentSession();
  if (existing) {
    return existing;
  }

  return createSession("");
}

function applyConversationEvent(event) {
  if (!["asr_text", "llm_input", "llm_output", "tts_text", "tts_done"].includes(event.type)) {
    return;
  }

  const session = ensureSession(event);
  if (event.type === "asr_text") {
    session.asr = event.text || session.asr;
  }
  if (event.type === "llm_input") {
    session.llmInput = event.text || session.llmInput;
  }
  if (event.type === "llm_output") {
    session.llmOutput = event.text || session.llmOutput;
  }
  if (event.type === "tts_text") {
    session.ttsText = event.text || session.ttsText;
  }
  if (event.type === "tts_done") {
    session.status = "done";
  }
}

function renderSessions() {
  sessionListEl.innerHTML = "";

  if (state.sessions.length === 0) {
    sessionListEl.innerHTML = `<div class="empty-state">等待大模型收到输入并返回输出</div>`;
    return;
  }

  for (const session of state.sessions) {
    const article = document.createElement("article");
    article.className = "dialog-card";
    article.innerHTML = `
      <div class="dialog-header">
        <div>
          <p class="session-title">${session.status === "done" ? "对话已完成" : "对话进行中"}</p>
        </div>
        <span class="session-time">${formatTime(session.createdAt)}</span>
      </div>
      ${renderDialogBubble("模型收到", session.llmInput || "等待输入...", "user")}
      ${renderDialogBubble("模型输出", session.llmOutput || "等待输出...", "assistant")}
    `;
    sessionListEl.appendChild(article);
  }
}

function renderDialogBubble(label, text, role) {
  return `
    <div class="dialog-bubble ${role}">
      <span class="dialog-role">${label}</span>
      <div class="dialog-text">${text}</div>
    </div>
  `;
}

function pushLog(item) {
  state.logs.unshift(item);
  state.logs = state.logs.slice(0, MAX_LOGS);
}

function renderLogs() {
  logListEl.innerHTML = "";
  const filter = logFilterEl.value;
  const filtered = state.logs.filter((item) => filter === "all" || item.service === filter);

  if (filtered.length === 0) {
    logListEl.innerHTML = `<div class="empty-state">暂无符合条件的日志</div>`;
    return;
  }

  for (const item of filtered) {
    const block = document.createElement("article");
    block.className = "log-item";
    block.innerHTML = `
      <div class="log-meta">
        <span>${(item.service || "system").toUpperCase()} · ${item.stream || "event"}</span>
        <span>${formatTime(item.timestamp)}</span>
      </div>
      <div class="log-text">${escapeHtml(item.text || item.raw || "")}</div>
    `;
    logListEl.appendChild(block);
  }
}

function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function renderDashboard() {
  renderResources();
  renderServices();
  renderSessions();
  renderLogs();
  overallStatusEl.textContent = overallText(state.services);
  lastErrorEl.textContent = state.lastError;
}

function updateServiceSnapshot(snapshot) {
  state.services[snapshot.key] = snapshot;
  if (snapshot.last_error) {
    setLastError(snapshot.last_error);
  }
  renderDashboard();
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    throw new Error(`请求失败: ${response.status}`);
  }
  return response.json();
}

async function loadStatus() {
  const payload = await requestJson("/api/status");
  state.services = payload.services || {};
  state.metrics = payload.metrics || null;
  overallStatusEl.textContent = overallText(state.services);
  renderDashboard();
}

async function loadMeta() {
  const payload = await requestJson("/api/meta");
  state.runtime = payload.runtime || null;
}

async function invokeGlobalAction(action) {
  const mapping = {
    "start-all": "/api/start/all",
    "stop-all": "/api/stop/all",
    "restart-all": "/api/restart/all",
    "exit-front": "/api/exit",
  };
  if (action === "refresh-status") {
    setHint("正在刷新状态...");
    await loadStatus();
    setHint("状态已刷新");
    return;
  }

  if (action === "leave-fullscreen") {
    const exited = await tryLeaveFullscreen();
    if (exited) {
      setHint("已请求退出全屏，现在可以尝试手动关闭窗口");
    } else {
      setHint("当前大概率是 Chromium kiosk 全屏，网页无法直接退出浏览器级全屏，请使用“退出界面”或外部方式关闭");
    }
    return;
  }

  if (action === "open-kiosk-help") {
    const url = state.runtime?.url || "http://127.0.0.1:8090";
    setHint(`板端浏览器可全屏打开 ${url} ，或运行 ./launch_kiosk.sh`);
    return;
  }

  const url = mapping[action];
  if (!url) {
    return;
  }

  try {
    state.pendingActions.add(action);
    syncPendingButtons();
    if (action === "start-all") {
      setHint("正在后台分步启动模块...");
    } else if (action === "exit-front") {
      setHint("正在停止全部模块并退出界面...");
    } else {
      setHint("命令已发送，等待服务状态更新...");
    }

    await requestJson(url, { method: "POST" });

    if (action === "exit-front") {
      setHint("模块已停止，正在尝试关闭页面...");
      setTimeout(() => {
        window.open("", "_self");
        window.close();
        setHint("如果页面未自动关闭，请手动关闭当前窗口");
      }, 300);
    }
  } catch (error) {
    setLastError(error.message);
  } finally {
    if (action !== "start-all" && action !== "exit-front") {
      state.pendingActions.delete(action);
    }
    syncPendingButtons();
  }
}

async function tryLeaveFullscreen() {
  try {
    if (document.fullscreenElement && document.exitFullscreen) {
      await document.exitFullscreen();
      return true;
    }

    const webkitDoc = document;
    if (webkitDoc.webkitFullscreenElement && webkitDoc.webkitExitFullscreen) {
      webkitDoc.webkitExitFullscreen();
      return true;
    }

    if (webkitDoc.webkitIsFullScreen && webkitDoc.webkitCancelFullScreen) {
      webkitDoc.webkitCancelFullScreen();
      return true;
    }

    return false;
  } catch (error) {
    console.error("leave fullscreen failed", error);
    return false;
  }
}

async function invokeServiceAction(service, action) {
  const key = `${service}-${action}`;
  try {
    state.pendingActions.add(key);
    syncPendingButtons();
    setHint(`正在执行 ${service} ${action} ...`);
    await requestJson(`/api/services/${service}/${action}`, { method: "POST" });
  } catch (error) {
    setLastError(error.message);
  } finally {
    state.pendingActions.delete(key);
    syncPendingButtons();
  }
}

function syncPendingButtons() {
  document.querySelectorAll("[data-action]").forEach((button) => {
    button.disabled = state.pendingActions.has(button.dataset.action);
  });

  document.querySelectorAll("[data-pending-key]").forEach((button) => {
    button.disabled = state.pendingActions.has(button.dataset.pendingKey);
  });
}

function bindActions() {
  document.querySelectorAll("[data-action]").forEach((button) => {
    button.addEventListener("click", () => invokeGlobalAction(button.dataset.action));
  });

  logFilterEl.addEventListener("change", renderLogs);
  document.getElementById("clear-log-btn").addEventListener("click", () => {
    state.logs = [];
    renderLogs();
  });
}

function handleEvent(event) {
  const payload = JSON.parse(event.data);

  if (payload.type === "service_status" && payload.snapshot) {
    updateServiceSnapshot(payload.snapshot);
    return;
  }

  if (payload.type === "bulk_start_progress") {
    setHint(payload.message || "正在后台分步启动模块...");
    renderDashboard();
    return;
  }

  if (payload.type === "bulk_start_complete") {
    state.pendingActions.delete("start-all");
    syncPendingButtons();
    setHint(payload.message || "模块启动流程已结束");
    if (!payload.ready) {
      setLastError(payload.message || "全部启动未完成");
    }
    renderDashboard();
    return;
  }

  if (payload.type === "frontend_exit") {
    state.pendingActions.delete("exit-front");
    syncPendingButtons();
    setHint(payload.message || "界面退出流程已结束");
    renderDashboard();
    return;
  }

  if (payload.type === "system_metrics" && payload.metrics) {
    state.metrics = payload.metrics;
    renderDashboard();
    return;
  }

  if (payload.type === "error") {
    setLastError(payload.text || "模块运行异常");
  }

  if (payload.type === "raw_log") {
    pushLog(payload);
  }

  if (payload.type === "system_log") {
    pushLog({ ...payload, stream: "system" });
  }

  applyConversationEvent(payload);
  renderDashboard();
}

function connectEvents() {
  const source = new EventSource("/api/events");
  source.onopen = () => setHint("事件流已连接");
  source.onerror = () => setHint("事件流断开，浏览器会自动重连");

  [
    "service_status",
    "bulk_start_progress",
    "bulk_start_complete",
    "frontend_exit",
    "system_metrics",
    "raw_log",
    "system_log",
    "asr_text",
    "llm_input",
    "llm_output",
    "tts_text",
    "tts_done",
    "error",
  ].forEach((eventName) => {
    source.addEventListener(eventName, handleEvent);
  });
}

async function init() {
  bindActions();
  updateClock();
  setInterval(updateClock, 1000);
  try {
    await loadMeta();
  } catch (error) {
    setHint("元数据接口未响应，继续加载基础状态");
  }

  await loadStatus();
  connectEvents();
}

init().catch((error) => {
  setLastError(error.message);
  setHint("初始化失败，请检查后端服务是否启动");
});
