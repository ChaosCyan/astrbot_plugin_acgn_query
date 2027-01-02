/* 我是冻鳗糕手 · 控制台
 * AstrBot Plugin View Bridge：概览 / 全量配置编辑 / 用户登录信息管理
 * 文档：https://docs.astrbot.app/dev/star/guides/plugin-views/plugin-page.html
 */
const bridge = window.AstrBotPluginView;
const $ = (id) => document.getElementById(id);

const TAB_META = {
  overview: {
    title: "总览",
    sub: "数据源、扩展功能与运行状态一目了然。",
  },
  config: {
    title: "配置",
    sub: "插件全部配置项都在这里，保存后立即热生效。",
  },
  subscriptions: {
    title: "订阅",
    sub: "为每个会话单独开启 / 关闭每日新番推送并设置推送时间。",
  },
  accounts: {
    title: "用户账号",
    sub: "管理已登录用户的 Bangumi 账号与实时收藏；令牌始终不显示。",
  },
};

const state = {
  status: null,
  config: null,
  accounts: null,
  subscriptions: null,
  checkResult: null,
  activeTab: "overview",
  configDirty: false,
  configSaving: false,
  accountsBusy: false,
  accountsLoading: false,
  subscriptionsBusy: false,
  subscriptionsLoading: false,
  refreshing: false,
  subscriptionDrafts: new Map(),
  initialised: false,
};

let accountsRequestSeq = 0;
let subscriptionsRequestSeq = 0;
let accountsPending = null;
let subscriptionsPending = null;
let accountFormAutoHide = null;
let subscriptionFormAutoHide = null;

/* ------------------------------------------------------------ 基础工具 */
function el(tag, className = "", text = undefined) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function errorText(err) {
  if (!err) return "未知错误";
  return err.message ? String(err.message) : String(err);
}

function showBanner(text, isError = false) {
  const banner = $("banner");
  banner.textContent = text;
  banner.className = "banner" + (isError ? " error" : "");
}

function hideBanner() {
  const banner = $("banner");
  if (!banner) return;
  banner.className = "banner hidden";
  banner.textContent = "";
}

function toast(text, type = "ok") {
  const root = $("toast-root");
  if (!root) return;
  const node = el("div", "toast" + (type === "error" ? " error" : ""));
  node.textContent = (type === "error" ? "⚠️ " : "✓ ") + text;
  root.append(node);
  window.setTimeout(() => {
    node.classList.add("out");
    window.setTimeout(() => node.remove(), 260);
  }, 3200);
}

function setRows(dl, rows) {
  if (!dl) return;
  dl.replaceChildren();
  for (const [label, value] of rows) {
    dl.append(
      el("dt", "", label),
      el("dd", "", value === undefined || value === null || value === "" ? "—" : String(value))
    );
  }
}

function pad2(value) {
  return String(value).padStart(2, "0");
}

function formatTime(seconds) {
  const ts = Number(seconds);
  if (!Number.isFinite(ts) || ts <= 0) return "—";
  const date = new Date(ts * 1000);
  if (Number.isNaN(date.getTime())) return "—";
  return (
    date.getFullYear() +
    "-" +
    pad2(date.getMonth() + 1) +
    "-" +
    pad2(date.getDate()) +
    " " +
    pad2(date.getHours()) +
    ":" +
    pad2(date.getMinutes())
  );
}

function shorten(text, limit) {
  const value = String(text || "");
  if (value.length <= limit) return value;
  return value.slice(0, Math.max(0, limit - 1)) + "…";
}

function setButtonBusy(button, busy, busyLabel) {
  if (!button) return;
  if (!button.dataset.idleLabel) button.dataset.idleLabel = button.textContent;
  button.disabled = Boolean(busy);
  button.textContent = busy ? busyLabel : button.dataset.idleLabel;
  button.setAttribute("aria-busy", busy ? "true" : "false");
}

function updateAccountsControls() {
  const busy = state.accountsLoading || state.accountsBusy;
  setButtonBusy($("accounts-refresh"), busy, "刷新中…");
  const toggle = $("account-form-toggle");
  if (toggle) toggle.disabled = Boolean(state.accountsBusy);
}

function updateSubscriptionsControls() {
  const busy = state.subscriptionsLoading || state.subscriptionsBusy;
  setButtonBusy($("subscriptions-refresh"), busy, "刷新中…");
  const toggle = $("subscription-form-toggle");
  if (toggle) toggle.disabled = Boolean(state.subscriptionsBusy);
}

function hasSubscriptionDrafts() {
  return Boolean(state.subscriptionDrafts && state.subscriptionDrafts.size);
}

function clearSubscriptionDrafts() {
  if (!state.subscriptionDrafts || !state.subscriptionDrafts.size) return;
  state.subscriptionDrafts.clear();
  if (state.subscriptions) renderSubscriptions(state.subscriptions);
}

function setConfigInputsDisabled(disabled) {
  const form = $("config-form");
  if (!form) return;
  form.querySelectorAll("input, select, textarea, button").forEach((node) => {
    if (disabled) {
      if (node.dataset.wasDisabled === undefined) {
        node.dataset.wasDisabled = node.disabled ? "1" : "0";
      }
      node.disabled = true;
    } else if (node.dataset.wasDisabled !== undefined) {
      node.disabled = node.dataset.wasDisabled === "1";
      delete node.dataset.wasDisabled;
    }
  });
  form.classList.toggle("is-saving", Boolean(disabled));
  form.setAttribute("aria-busy", disabled ? "true" : "false");
}

async function copyToClipboard(text) {
  const value = String(text || "").trim();
  if (!value) return false;
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(value);
      return true;
    }
  } catch (_err) {
    /* 剪贴板 API 不可用或被 sandbox 拒绝时，退回 textarea + execCommand。 */
  }
  const previousFocus = document.activeElement;
  let area = null;
  try {
    area = document.createElement("textarea");
    area.value = value;
    area.setAttribute("readonly", "");
    area.setAttribute("aria-hidden", "true");
    area.style.position = "fixed";
    area.style.left = "-9999px";
    area.style.top = "0";
    document.body.appendChild(area);
    area.focus();
    area.select();
    area.setSelectionRange(0, value.length);
    const copied = document.execCommand("copy");
    area.remove();
    area = null;
    if (previousFocus && typeof previousFocus.focus === "function") {
      try {
        previousFocus.focus();
      } catch (_err) {
        /* 原焦点元素可能已被重渲染移除 */
      }
    }
    return Boolean(copied);
  } catch (_err) {
    if (area) area.remove();
    return false;
  }
}

async function handleCopyClick(event) {
  if (!event.target || typeof event.target.closest !== "function") return;
  const button = event.target.closest("button[data-copy-target], button[data-copy]");
  if (!button) return;
  event.preventDefault();
  event.stopPropagation();
  const target = button.dataset.copyTarget ? $(button.dataset.copyTarget) : null;
  const text = (target ? target.textContent : button.dataset.copy || "").trim();
  if (!text) return;
  const ok = await copyToClipboard(text);
  if (ok) {
    toast("已复制：" + shorten(text, 72));
  } else {
    showBanner("复制失败，请手动选中地址后复制", true);
    toast("复制失败，请手动选中地址复制", "error");
  }
}

/* ------------------------------------------------------------ 导航 / 标签页 */
function switchTab(tab) {
  if (!TAB_META[tab]) return;
  state.activeTab = tab;
  document.querySelectorAll(".nav-item").forEach((button) => {
    const active = button.dataset.tab === tab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-current", active ? "page" : "false");
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === "tab-" + tab);
  });
  $("page-title").textContent = TAB_META[tab].title;
  $("page-sub").textContent = TAB_META[tab].sub;
  if (tab === "config" && !state.config) loadConfig();
  if (tab === "subscriptions" && !state.subscriptions) loadSubscriptions();
  if (tab === "accounts" && !state.accounts) loadAccounts();
  if (typeof updateConfigDirtyFlag === "function") updateConfigDirtyFlag();
  try {
    const reduceMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
  } catch (err) {
    window.scrollTo(0, 0);
  }
}

function updateBackToTop() {
  const button = $("back-to-top");
  if (!button) return;
  button.classList.toggle("hidden", window.scrollY < 520);
}

function scrollToTop() {
  const reduceMotion =
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  try {
    window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
  } catch (err) {
    window.scrollTo(0, 0);
  }
}

function bindNavigation() {
  document.querySelectorAll(".nav-item").forEach((button) => {
    button.addEventListener("click", () => switchTab(button.dataset.tab));
  });
  document.querySelectorAll("[data-goto-tab]").forEach((button) => {
    button.addEventListener("click", () => switchTab(button.dataset.gotoTab));
  });
}

/* ------------------------------------------------------------ 总览渲染 */
function renderSources() {
  if (!state.status) return;
  const box = $("sources");
  box.replaceChildren();
  for (const src of state.status.sources || []) {
    const row = el("div", "source");

    const dot = el("span", "dot " + (src.enabled ? "ok" : "off"));
    dot.title = src.enabled ? "已启用" : "已关闭";

    const main = el("div", "source-main");

    const name = el("div", "source-name", src.name);
    const detail = el("div", "source-detail", src.enabled ? src.detail : "已关闭");
    main.append(name, detail);

    const capabilities = Array.isArray(src.capabilities) ? src.capabilities : [];
    if (capabilities.length) {
      const caps = el("div", "source-caps");
      const shown = capabilities.slice(0, 5);
      for (const cap of shown) caps.append(el("span", "cap-chip", cap));
      if (capabilities.length > shown.length) {
        caps.append(el("span", "cap-chip", "+" + (capabilities.length - shown.length)));
      }
      main.append(caps);
    }

    const probe = state.checkResult && state.checkResult[src.id];
    if (probe) {
      const result = el(
        "div",
        "source-result " + (probe.ok ? "ok" : "bad"),
        (probe.ok ? "✓ " : "✗ ") + probe.message + " · " + probe.ms + " ms"
      );
      main.append(result);
    }

    row.append(dot, main);
    box.append(row);
  }
}

function renderStatus(data) {
  state.status = data;
  $("plugin-name").textContent = data.display_name || "我是冻鳗糕手";
  $("version").textContent = "v" + (data.version || "?");
  const astrbot = $("astrbot-version");
  if (data.astrbot_version) {
    astrbot.textContent = "AstrBot " + data.astrbot_version;
    astrbot.hidden = false;
  } else {
    astrbot.hidden = true;
  }

  const sources = data.sources || [];
  const sourcesOn = sources.filter((src) => src.enabled).length;
  $("stat-sources").textContent = sourcesOn + " / " + sources.length;
  $("stat-sources-sub").textContent = sourcesOn === sources.length ? "全部启用" : "部分已关闭";

  const features = data.features || {};
  const shelf = features.shelf || {};
  const subs = features.subscriptions || {};
  const quiz = features.quiz || {};
  const accountsCount = Number(shelf.accounts || 0);
  const entriesCount = Number(shelf.entries || 0);

  $("stat-accounts").textContent = String(accountsCount);
  $("stat-accounts-sub").textContent = shelf.enabled ? "Bangumi 令牌" : "书架已关闭";
  $("stat-shelf").textContent = String(entriesCount);
  $("stat-shelf-sub").textContent = "条个人收藏";
  $("stat-subs").textContent = String(Number(subs.count || 0));
  $("stat-subs-sub").textContent = "默认 " + (subs.default_time || "08:30");
  $("stat-sessions").textContent = String(data.sessions ?? 0);
  $("stat-sessions-sub").textContent = "候选 / 已选会话";
  const tools = data.tools || [];
  $("stat-tools").textContent = String(tools.length);
  $("stat-tools-sub").textContent = "已注册工具";
  const heroStatus = $("hero-status");
  if (heroStatus) {
    heroStatus.textContent =
      sourcesOn === sources.length
        ? sources.length + " 个数据源已启用"
        : sourcesOn + " / " + sources.length + " 个数据源已启用";
    const pill = heroStatus.closest(".hero-status");
    if (pill) pill.classList.toggle("is-warn", sourcesOn === 0);
  }

  renderSources();

  const network = data.network || {};
  const render = data.render || {};
  setRows($("config"), [
    ["总开关", data.enabled ? "启用" : "关闭"],
    ["代理", network.proxy || "直连"],
    ["请求超时", network.timeout + " 秒"],
    ["缓存", network.cache_ttl ? network.cache_ttl + " 秒" : "已关闭"],
    ["最大并发", network.max_concurrent],
    ["输出形式", render.mode],
    ["卡片画质", render.quality],
    ["卡片配图", render.show_cover ? "显示" : "不显示"],
  ]);

  setRows($("session"), [
    ["活跃会话", data.sessions],
    ["候选上限", data.option_limit + " 条"],
    ["候选缩略图", data.cover_limit + " 张"],
    ["选择状态保留", data.session_ttl + " 秒"],
  ]);

  const switchSources = data.sources || [];
  const extensionsOn = switchSources.filter(
    (src) => (src.id === "anilist" || src.id === "trace_moe") && src.enabled
  ).length;
  setRows($("features"), [
    [
      "Bangumi 个人书架",
      shelf.enabled
        ? accountsCount + " 位用户已登录 · " + entriesCount + " 条收藏"
        : "已关闭",
    ],
    [
      "每日新番推送（仅日漫）",
      subs.enabled
        ? Number(subs.count || 0) + " 个会话 · 默认 " + (subs.default_time || "08:30")
        : "已关闭",
    ],
    ["猜番 / 随机盲盒", quiz.enabled ? "可用" : "已关闭"],
    ["AniList / trace.moe", extensionsOn + " / 2 已启用"],
  ]);

  const toolsBox = $("tools");
  toolsBox.replaceChildren();
  for (const name of tools) {
    toolsBox.append(el("span", "chip", name));
  }
  $("tool-count").textContent = "（" + tools.length + " 个已注册）";

  const links = data.links || {};
  const linkTargets = {
    moegirl: "link-moegirl",
    bangumi: "link-bangumi",
    anilist: "link-anilist",
    trace_moe: "link-trace",
  };
  for (const [key, id] of Object.entries(linkTargets)) {
    const node = $(id);
    if (node && links[key]) node.textContent = String(links[key]);
  }
}

async function loadStatus() {
  try {
    const data = await bridge.apiGet("status");
    // 任何一次状态重载都意味着数据源配置可能已变化，旧连通性结果不再可信。
    state.checkResult = null;
    renderStatus(data);
    return true;
  } catch (err) {
    showBanner("加载状态失败：" + errorText(err), true);
    return false;
  }
}

/* ------------------------------------------------------------ 配置表单 */
function findField(path) {
  if (!state.config) return null;
  for (const group of state.config.groups || []) {
    for (const field of group.fields || []) {
      if (field.path === path) return field;
    }
  }
  return null;
}

function updateConfigDirtyFlag() {
  const pill = $("config-dirty");
  if (pill) pill.classList.toggle("hidden", !state.configDirty);
  const sticky = $("config-sticky");
  if (sticky) sticky.classList.toggle("hidden", !(state.configDirty && state.activeTab === "config"));
}

function markConfigDirty() {
  if (!state.config || state.configSaving) return;
  state.configDirty = true;
  updateConfigDirtyFlag();
}

function makeSwitchControl(field) {
  const row = el("div", "switch-row");
  const stateText = el("span", "switch-state", field.value ? "已启用" : "已关闭");
  const label = el("label", "switch");
  const input = el("input");
  input.type = "checkbox";
  input.checked = Boolean(field.value);
  input.dataset.role = "value";
  input.setAttribute("aria-label", field.description || field.path);
  const track = el("span", "switch-track");
  label.append(input, track);
  input.addEventListener("change", () => {
    stateText.textContent = input.checked ? "已启用" : "已关闭";
  });
  row.append(label, stateText);
  return row;
}

function makeIntControl(field) {
  const slider = field.slider || null;
  if (!slider) {
    const input = el("input");
    input.type = "number";
    input.dataset.role = "value";
    input.setAttribute("aria-label", field.description || field.path);
    input.value = field.value === undefined || field.value === null ? "" : String(field.value);
    if (field.default !== undefined) input.placeholder = String(field.default);
    return input;
  }
  const row = el("div", "range-row");
  const range = el("input");
  range.type = "range";
  range.min = String(slider.min ?? 0);
  range.max = String(slider.max ?? 100);
  range.step = String(slider.step ?? 1);
  range.value = String(field.value ?? field.default ?? slider.min ?? 0);
  range.setAttribute("aria-label", field.description || field.path);
  const number = el("input", "num-input");
  number.type = "number";
  number.min = range.min;
  number.max = range.max;
  number.step = range.step;
  number.dataset.role = "value";
  number.setAttribute("aria-label", (field.description || field.path) + "（数值）");
  number.value = range.value;
  range.addEventListener("input", () => {
    number.value = range.value;
  });
  number.addEventListener("input", () => {
    if (number.value !== "" && Number.isFinite(Number(number.value))) {
      range.value = number.value;
    }
  });
  row.append(range, number);
  return row;
}

function makeSelectControl(field) {
  const wrap = el("div", "select-control");
  const select = el("select");
  select.dataset.role = "value";
  select.setAttribute("aria-label", field.description || field.path);
  const options = Array.isArray(field.options) ? field.options : [];
  const labels = Array.isArray(field.labels) ? field.labels : [];
  const subtitles = Array.isArray(field.subtitles) ? field.subtitles : [];
  options.forEach((option, index) => {
    const opt = el("option", "", labels[index] || option);
    opt.value = String(option);
    select.append(opt);
  });
  select.value = String(field.value ?? "");
  const sub = el("p", "select-sub", subtitles[options.indexOf(select.value)] || "");
  select.addEventListener("change", () => {
    const idx = options.indexOf(select.value);
    sub.textContent = subtitles[idx] || "";
  });
  wrap.append(select);
  if (subtitles.length) wrap.append(sub);
  return wrap;
}

function makeSecretControl(field) {
  const wrap = el("div", "secret-control");
  const row = el("div", "secret-row");
  const input = el("input");
  input.type = "password";
  input.dataset.role = "value";
  input.autocomplete = "new-password";
  input.placeholder = field.has_value ? "已保存，留空保持不变" : "未设置；粘贴新的个人令牌";
  input.setAttribute("aria-label", field.description || field.path);
  const pill = el("span", "secret-pill " + (field.has_value ? "set" : "unset"), field.has_value ? "已配置" : "未设置");
  row.append(input, pill);

  const clearLabel = el("label", "secret-clear");
  const clearBox = el("input");
  clearBox.type = "checkbox";
  clearBox.dataset.role = "clear";
  clearLabel.append(clearBox, document.createTextNode("清除已保存值"));
  clearLabel.classList.toggle("hidden", !field.has_value);
  clearBox.addEventListener("change", () => {
    input.disabled = clearBox.checked;
    if (clearBox.checked) input.value = "";
    pill.textContent = clearBox.checked ? "保存后清除" : field.has_value ? "已配置" : "未设置";
    pill.className = "secret-pill " + (clearBox.checked ? "unset" : field.has_value ? "set" : "unset");
    markConfigDirty();
  });

  wrap.append(row, clearLabel);
  return wrap;
}

function makeTextControl(field) {
  const input = el("input");
  input.type = "text";
  input.dataset.role = "value";
  input.value = field.value === undefined || field.value === null ? "" : String(field.value);
  if (field.default !== undefined && field.default !== null && field.default !== "") {
    input.placeholder = String(field.default);
  }
  input.setAttribute("aria-label", field.description || field.path);
  return input;
}

function buildField(field) {
  const isWide = [
    "network.proxy",
    "network.user_agent",
    "network.bangumi_fallback_api_base",
    "network.moegirl_fallback_api_base",
    "bangumi.access_token",
    "subscriptions.default_time",
  ].includes(field.path);
  const wrap = el("div", "field" + (isWide ? " wide" : ""));
  wrap.dataset.path = field.path;

  const top = el("div", "field-top");
  top.append(
    el("label", "field-label", field.description || field.path),
    el("span", "field-path", field.path)
  );
  wrap.append(top);

  if (field.secret) {
    wrap.append(makeSecretControl(field));
  } else if (field.type === "bool") {
    wrap.append(makeSwitchControl(field));
  } else if (field.type === "int") {
    wrap.append(makeIntControl(field));
  } else if (Array.isArray(field.options) && field.options.length) {
    wrap.append(makeSelectControl(field));
  } else {
    wrap.append(makeTextControl(field));
  }

  if (field.hint) wrap.append(el("p", "field-hint", field.hint));
  return wrap;
}

function applyConfigFilter() {
  const form = $("config-form");
  const input = $("config-filter");
  if (!form || !input) return;
  const query = input.value.trim().toLowerCase();
  let shown = 0;
  let total = 0;
  const hiddenGroups = new Set();
  form.querySelectorAll(".group-card").forEach((group) => {
    let groupShown = 0;
    group.querySelectorAll(".field").forEach((field) => {
      total += 1;
      const haystack = (field.dataset.path + " " + field.textContent).toLowerCase();
      const match = !query || haystack.includes(query);
      field.classList.toggle("hidden", !match);
      if (match) groupShown += 1;
    });
    group.classList.toggle("hidden", groupShown === 0);
    if (groupShown === 0) hiddenGroups.add(group.dataset.group);
    shown += groupShown;
  });
  document.querySelectorAll("#config-group-nav [data-group-jump]").forEach((chip) => {
    const searchHidden = hiddenGroups.has(chip.dataset.groupJump);
    chip.classList.toggle("hidden", searchHidden);
    if (searchHidden) chip.classList.remove("is-active");
  });
  const count = $("config-filter-count");
  if (count) {
    count.textContent = query ? "匹配 " + shown + " / " + total + " 项" : "全部 " + total + " 项";
  }
  const clear = $("config-filter-clear");
  if (clear) clear.classList.toggle("hidden", input.value.length === 0);
  const empty = $("config-filter-empty");
  if (empty) empty.classList.toggle("hidden", !(query && shown === 0));
}

function clearConfigFilter(focus = false) {
  const input = $("config-filter");
  if (!input) return;
  input.value = "";
  applyConfigFilter();
  if (focus) input.focus();
}

function renderConfig(data) {
  state.config = data;
  const form = $("config-form");
  form.replaceChildren();
  const groups = data.groups || [];
  let count = 0;
  const groupNav = $("config-group-nav");
  if (groupNav) {
    groupNav.replaceChildren();
    for (const group of groups) {
      const chip = el("button", "group-chip", group.title || group.key);
      chip.type = "button";
      chip.dataset.groupJump = group.key;
      chip.title = "跳到「" + (group.title || group.key) + "」";
      groupNav.append(chip);
    }
  }

  for (const group of groups) {
    const card = el("section", "group-card");
    card.dataset.group = group.key;

    const head = el("div", "group-head");
    head.append(el("span", "group-icon", group.icon || "⚙️"));
    const title = el("div", "group-title");
    title.append(el("h4", "", group.title || group.key));
    const groupHint = group.hint || group.description || "";
    if (groupHint) title.append(el("p", "", groupHint));
    head.append(title, el("span", "group-count", (group.fields || []).length + " 项"));
    card.append(head);

    const grid = el("div", "fields-grid");
    const groupFields = group.fields || [];
    for (const field of groupFields) {
      const node = buildField(field);
      if (groupFields.length === 1) node.classList.add("wide");
      grid.append(node);
      count += 1;
    }
    card.append(grid);
    form.append(card);
  }

  $("config-count").textContent = String(data.field_count ?? count);
  $("config-loading").classList.add("hidden");
  state.configDirty = false;
  updateConfigDirtyFlag();
  $("config-reset").disabled = Boolean(state.configSaving);
  $("config-save").disabled = Boolean(state.configSaving);
  setConfigInputsDisabled(Boolean(state.configSaving));
  applyConfigFilter();
}

async function loadConfig(quiet = false) {
  try {
    const data = await bridge.apiGet("config");
    renderConfig(data);
    return true;
  } catch (err) {
    const loading = $("config-loading");
    if (loading) {
      loading.textContent = "读取配置失败：" + errorText(err);
      loading.classList.remove("hidden");
    }
    if (!quiet) showBanner("加载配置失败：" + errorText(err), true);
    return false;
  }
}

function collectConfigPayload() {
  const values = {};
  const clear = [];
  const wraps = document.querySelectorAll("#config-form .field[data-path]");
  wraps.forEach((wrap) => {
    const path = wrap.dataset.path;
    const field = findField(path);
    if (!field) return;
    if (field.secret) {
      const input = wrap.querySelector('[data-role="value"]');
      const clearBox = wrap.querySelector('[data-role="clear"]');
      if (clearBox && clearBox.checked) {
        clear.push(path);
      } else if (input && input.value.trim() !== "") {
        values[path] = input.value.trim();
      }
      return;
    }
    if (field.type === "bool") {
      const input = wrap.querySelector('[data-role="value"]');
      values[path] = Boolean(input && input.checked);
      return;
    }
    const input = wrap.querySelector('[data-role="value"]');
    if (!input) return;
    if (field.type === "int") {
      const raw = input.value.trim();
      if (raw === "" || !Number.isFinite(Number(raw))) {
        throw new Error("「" + (field.description || path) + "」必须填写数字");
      }
      values[path] = Number(raw);
    } else {
      values[path] = input.value;
    }
  });
  return { values, clear };
}

async function saveConfig() {
  if (state.configSaving) return;
  const button = $("config-save");
  let payload;
  try {
    payload = collectConfigPayload();
  } catch (err) {
    showBanner("保存配置失败：" + errorText(err), true);
    toast(errorText(err), "error");
    return;
  }
  state.configSaving = true;
  button.disabled = true;
  const stickyButton = $("config-sticky-save");
  if (stickyButton) stickyButton.disabled = true;
  const resetButton = $("config-reset");
  if (resetButton) resetButton.disabled = true;
  const stickyResetButton = $("config-sticky-reset");
  if (stickyResetButton) stickyResetButton.disabled = true;
  setConfigInputsDisabled(true);
  const original = button.textContent;
  button.textContent = "保存中…";
  try {
    const res = await bridge.apiPost("config", payload);
    state.configDirty = false;
    state.checkResult = null;
    updateConfigDirtyFlag();
    showBanner((res && res.message) || "配置已保存并生效");
    toast((res && res.message) || "配置已保存并生效");
    await Promise.all([loadStatus(), loadConfig(true)]);
    // 账号 / 订阅的远端刷新不阻塞配置保存完成；编号机制会丢弃旧响应。
    loadAccounts(true, { force: true }).catch(() => {});
    loadSubscriptions(true, { force: true }).catch(() => {});
  } catch (err) {
    showBanner("保存配置失败：" + errorText(err), true);
    toast("保存配置失败：" + errorText(err), "error");
  } finally {
    state.configSaving = false;
    setConfigInputsDisabled(false);
    button.disabled = false;
    button.textContent = original;
    if (stickyButton) stickyButton.disabled = false;
    if (resetButton) resetButton.disabled = false;
    if (stickyResetButton) stickyResetButton.disabled = false;
  }
}

function resetConfig() {
  if (!state.config) return;
  renderConfig(state.config);
  hideBanner();
  toast("已重置未保存的修改");
}

/* ------------------------------------------------------------ 确认弹窗 */
let confirmResolver = null;
let confirmLastFocus = null;

function confirmDialog({
  title = "确认操作",
  message = "",
  confirmLabel = "确认",
  cancelLabel = "取消",
  icon = "⚠️",
} = {}) {
  return new Promise((resolve) => {
    const modal = $("confirm-modal");
    if (!modal) {
      // 真实 iframe 未允许 allow-modals，window.confirm 会被浏览器忽略；
      // 这里只能提示刷新页面，避免把“取消”误当“确认”。
      toast("页面资源版本不一致，请刷新页面后重试", "error");
      resolve(false);
      return;
    }
    if (confirmResolver) confirmResolver(false);
    confirmLastFocus = document.activeElement;
    confirmResolver = resolve;
    $("confirm-title").textContent = title;
    $("confirm-message").textContent = message;
    $("confirm-icon").textContent = icon;
    $("confirm-ok").textContent = confirmLabel;
    $("confirm-cancel").textContent = cancelLabel;
    modal.classList.remove("hidden");
    document.body.classList.add("modal-open");
    const shell = document.querySelector(".shell");
    if (shell) shell.inert = true;
    window.setTimeout(() => $("confirm-cancel").focus(), 20);
  });
}

function settleConfirm(value) {
  const modal = $("confirm-modal");
  if (!modal || modal.classList.contains("hidden")) return;
  modal.classList.add("hidden");
  document.body.classList.remove("modal-open");
  const shell = document.querySelector(".shell");
  if (shell) shell.inert = false;
  const resolve = confirmResolver;
  confirmResolver = null;
  const previous = confirmLastFocus;
  confirmLastFocus = null;
  if (previous && typeof previous.focus === "function") {
    try {
      previous.focus();
    } catch (_err) {
      /* 元素可能已被重渲染移除 */
    }
  }
  if (resolve) resolve(Boolean(value));
}

function bindConfirmModal() {
  $("confirm-ok").addEventListener("click", () => settleConfirm(true));
  $("confirm-cancel").addEventListener("click", () => settleConfirm(false));
  $("confirm-modal").addEventListener("click", (event) => {
    if (event.target === $("confirm-modal")) settleConfirm(false);
  });
  document.addEventListener("keydown", (event) => {
    const modal = $("confirm-modal");
    if (!modal || modal.classList.contains("hidden")) return;
    if (event.key === "Escape") {
      event.preventDefault();
      settleConfirm(false);
      return;
    }
    if (event.key !== "Tab") return;
    const focusable = Array.from(
      modal.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      )
    ).filter((node) => node.offsetParent !== null || node === document.activeElement);
    if (!focusable.length) {
      event.preventDefault();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    const active = document.activeElement;
    if (!modal.contains(active)) {
      event.preventDefault();
      first.focus();
      return;
    }
    if (event.shiftKey) {
      if (active === first) {
        event.preventDefault();
        last.focus();
      }
    } else if (active === last) {
      event.preventDefault();
      first.focus();
    }
  });
}

/* ------------------------------------------------------------ 用户账号 */
function accountInitial(account) {
  const source = account.nickname || account.username || "?";
  return String(source).trim().slice(0, 1).toUpperCase() || "?";
}

function accountActionButton(label, action, account, extraClass = "") {
  const button = el("button", "btn small " + extraClass, label);
  button.type = "button";
  button.dataset.accountAction = action;
  button.dataset.userKey = account.user_key;
  button.disabled = state.accountsBusy;
  return button;
}

function renderAccounts(data) {
  state.accounts = data;
  const rows = data.accounts || [];
  $("accounts-total").textContent = String(data.total ?? rows.length);
  $("accounts-shelf").textContent = String(data.shelf_total ?? 0);
  const liveCounts = data.live !== false;
  const rowFailures = rows.filter((row) => row.sync_error).length;
  const declaredFailures = Number.isFinite(Number(data.failed_count))
    ? Number(data.failed_count)
    : 0;
  const failedCount = Math.max(rowFailures, declaredFailures);
  if (failedCount > 0) {
    $("accounts-mode").textContent = failedCount >= rows.length ? "缓存" : "部分失败";
  } else if (!liveCounts) {
    $("accounts-mode").textContent = "缓存";
  } else {
    $("accounts-mode").textContent = "Bangumi 实时";
  }

  const list = $("accounts-list");
  const empty = $("accounts-empty");
  list.replaceChildren();
  $("accounts-loading").classList.add("hidden");
  empty.classList.toggle("hidden", rows.length > 0);

  for (const account of rows) {
    const card = el("article", "account-card");
    card.dataset.userKey = account.user_key;

    const top = el("div", "account-top");
    top.append(el("div", "account-avatar", accountInitial(account)));
    const nameWrap = el("div", "account-name-wrap");
    nameWrap.append(
      el("div", "account-name", account.nickname || account.username || "未命名用户"),
      el(
        "div",
        "account-handle",
        "@" + (account.username || "—") + " · UID " + (account.user_id ?? "—")
      )
    );
    top.append(nameWrap, el("span", "account-pill", account.platform || "—"));
    card.append(top);

    const meta = el("div", "account-meta");
    const metaRows = [
      ["用户标识", account.user_key, ""],
      ["登录时间", formatTime(account.logged_in_at), ""],
      ["上次完整拉取", formatTime(account.last_sync_at), ""],
      [
        "收藏条目",
        Number(account.shelf_total || 0) +
          " 条 · " +
          (account.sync_error
            ? "拉取失败（显示缓存）"
            : liveCounts
              ? "总数已从 Bangumi 实时获取"
              : "本地缓存快照"),
        account.sync_error ? "warn" : "",
      ],
    ];
    if (account.sync_error) metaRows.push(["拉取错误", account.sync_error, "warn"]);
    for (const [label, value, cls] of metaRows) {
      const item = el("div", "account-meta-item");
      item.append(el("span", "", label), el("strong", cls, value));
      meta.append(item);
    }
    card.append(meta);

    const actions = el("div", "account-actions");
    actions.append(
      accountActionButton("刷新收藏", "sync", account),
      accountActionButton("退出登录", "logout", account, "danger"),
      accountActionButton("清除缓存", "clear_shelf", account, "danger")
    );
    card.append(actions);
    list.append(card);
  }
}

async function loadAccounts(quiet = false, options = {}) {
  const force = Boolean(options && options.force);
  if (accountsPending && !force) return accountsPending;
  const seq = ++accountsRequestSeq;
  state.accountsLoading = true;
  updateAccountsControls();
  const loading = $("accounts-loading");
  if (loading) {
    loading.textContent = "正在读取用户登录信息…";
    loading.classList.toggle("hidden", Boolean(state.accounts));
  }
  const request = (async () => {
    try {
      const data = await bridge.apiGet("accounts");
      if (seq !== accountsRequestSeq) return null;
      renderAccounts(data);
      return true;
    } catch (err) {
      if (seq !== accountsRequestSeq) return null;
      if (loading) {
        loading.textContent = "读取用户登录信息失败：" + errorText(err);
        loading.classList.remove("hidden");
      }
      if (!quiet) showBanner("加载用户账号失败：" + errorText(err), true);
      return false;
    } finally {
      if (seq === accountsRequestSeq) {
        state.accountsLoading = false;
        accountsPending = null;
        updateAccountsControls();
      }
    }
  })();
  accountsPending = request;
  return request;
}

function clearAccountFormAutoHide() {
  if (accountFormAutoHide) {
    window.clearTimeout(accountFormAutoHide);
    accountFormAutoHide = null;
  }
}

function setAccountFormVisible(visible) {
  clearAccountFormAutoHide();
  const wrap = $("account-form-wrap");
  wrap.classList.toggle("hidden", !visible);
  if (visible) {
    $("account-form-msg").textContent = "";
    $("account-form-msg").className = "inline-msg";
    window.setTimeout(() => $("account-user-key").focus(), 30);
  } else {
    // 令牌只在本次提交中使用，关闭表单时也必须从 DOM 清掉。
    $("account-token").value = "";
  }
}

async function submitAccountBind(event) {
  event.preventDefault();
  if (state.accountsBusy) return;
  const userKey = $("account-user-key").value.trim();
  const token = $("account-token").value.trim();
  const msg = $("account-form-msg");
  if (!userKey || !token) {
    msg.textContent = "请填写用户标识与个人令牌";
    msg.className = "inline-msg error";
    return;
  }
  state.accountsBusy = true;
  updateAccountsControls();
  const button = $("account-bind");
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "校验并拉取中…";
  msg.textContent = "正在通过 Bangumi 校验令牌并拉取收藏…";
  msg.className = "inline-msg";
  try {
    const res = await bridge.apiPost("accounts/action", {
      action: "bind",
      user_key: userKey,
      token,
    });
    $("account-token").value = "";
    $("account-user-key").value = "";
    msg.textContent = (res && res.message) || "绑定成功";
    msg.className = "inline-msg ok";
    showBanner((res && res.message) || "绑定成功");
    toast((res && res.message) || "绑定成功");
    await Promise.all([loadAccounts(true, { force: true }), loadStatus()]);
    clearAccountFormAutoHide();
    accountFormAutoHide = window.setTimeout(() => {
      accountFormAutoHide = null;
      setAccountFormVisible(false);
    }, 900);
  } catch (err) {
    // 不保留令牌输入，避免它停留在页面 DOM 中
    $("account-token").value = "";
    msg.textContent = "绑定失败：" + errorText(err);
    msg.className = "inline-msg error";
    showBanner("绑定失败：" + errorText(err), true);
    toast("绑定失败", "error");
  } finally {
    state.accountsBusy = false;
    updateAccountsControls();
    button.disabled = false;
    button.textContent = original;
    if (state.accounts) renderAccounts(state.accounts);
  }
}

async function handleAccountAction(action, userKey) {
  if (state.accountsBusy) return;
  if (action === "logout") {
    const ok = await confirmDialog({
      title: "退出 Bangumi 登录",
      message:
        "确定让该用户退出 Bangumi 登录吗？\n\n将删除登录令牌并清除本地收藏缓存；Bangumi 网站上的收藏不受影响。重新登录后会重新从 Bangumi 拉取。",
      confirmLabel: "退出登录",
      icon: "🚪",
    });
    if (!ok) return;
  } else if (action === "clear_shelf") {
    const ok = await confirmDialog({
      title: "清除本地收藏缓存",
      message:
        "确定清除该用户的本地收藏缓存吗？\n\n此操作不会删除 Bangumi 网站上的收藏；下次打开账号页、使用 /冻鳗 书架 或 /冻鳗 我的 时会重新从 Bangumi 拉取。",
      confirmLabel: "清除缓存",
      icon: "🧹",
    });
    if (!ok) return;
  }

  state.accountsBusy = true;
  updateAccountsControls();
  renderAccounts(state.accounts || { accounts: [], total: 0, shelf_total: 0, dirty_total: 0 });
  try {
    const res = await bridge.apiPost("accounts/action", { action, user_key: userKey });
    const message = (res && res.message) || "操作完成";
    showBanner(message);
    toast(message);
    await Promise.all([loadAccounts(true, { force: true }), loadStatus()]);
  } catch (err) {
    showBanner("操作失败：" + errorText(err), true);
    toast("操作失败：" + errorText(err), "error");
    await loadAccounts(true, { force: true });
  } finally {
    state.accountsBusy = false;
    updateAccountsControls();
    renderAccounts(state.accounts || { accounts: [], total: 0, shelf_total: 0, dirty_total: 0 });
  }
}

function bindAccountsEvents() {
  $("accounts-refresh").addEventListener("click", async () => {
    if (state.accountsLoading || state.accountsBusy) return;
    const [accountsOk, statusOk] = await Promise.all([loadAccounts(false), loadStatus()]);
    if (accountsOk && statusOk) toast("用户信息已刷新");
    else if (accountsOk === false || statusOk === false)
      toast("账号刷新失败，请查看错误提示", "error");
  });
  $("account-form-toggle").addEventListener("click", () => {
    setAccountFormVisible($("account-form-wrap").classList.contains("hidden"));
  });
  $("account-form-close").addEventListener("click", () => setAccountFormVisible(false));
  document.querySelectorAll("[data-open-bind]").forEach((button) => {
    button.addEventListener("click", () => setAccountFormVisible(true));
  });
  $("account-form").addEventListener("submit", submitAccountBind);
  $("accounts-list").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-account-action]");
    if (!button) return;
    handleAccountAction(button.dataset.accountAction, button.dataset.userKey);
  });
}

/* ------------------------------------------------------------ 逐会话订阅 */
function buildSubscriptionCard(item) {
  const baseEnabled = Boolean(item.enabled);
  const baseTime = item.time || "08:30";
  const draft = state.subscriptionDrafts.get(item.scope);
  const enabled = draft ? Boolean(draft.enabled) : baseEnabled;
  const timeValue = draft && draft.time !== undefined ? draft.time : baseTime;
  const card = el("article", "subscription-card" + (enabled ? "" : " is-off"));
  card.dataset.scope = item.scope;

  const top = el("div", "subscription-top");
  const icon = item.session_type === "group" ? "👥" : item.session_type === "private" ? "💬" : "📬";
  top.append(el("div", "sub-icon", icon));
  const title = el("div", "subscription-title");
  title.append(
    el("div", "subscription-name", item.session_label || item.session || item.scope),
    el("div", "subscription-session", item.session || item.scope)
  );
  const status = el(
    "span",
    "subscription-status " + (enabled ? "on" : "off"),
    enabled ? "已开启" : "已关闭"
  );
  const switchLabel = el("label", "switch");
  switchLabel.title = "开启 / 关闭本会话推送";
  const toggle = el("input");
  toggle.type = "checkbox";
  toggle.checked = enabled;
  toggle.dataset.role = "enabled";
  toggle.setAttribute("aria-label", "开启本会话推送");
  const track = el("span", "switch-track");
  switchLabel.append(toggle, track);
  top.append(title, status, switchLabel);
  card.append(top);

  const body = el("div", "subscription-body");
  const timeLabel = el("label", "subscription-time");
  const timeInput = el("input");
  timeInput.type = "time";
  timeInput.value = timeValue;
  timeInput.dataset.role = "time";
  timeInput.setAttribute("aria-label", "推送时间");
  timeLabel.append(document.createTextNode("推送时间"), timeInput);

  const meta = el("div", "subscription-meta");
  meta.append(
    document.createTextNode("上次推送："),
    el("b", "", item.last_date || "尚未推送"),
    document.createTextNode(" ｜ 关联用户："),
    el("b", "", item.owner || "—"),
    document.createTextNode(" ｜ 更新："),
    el("b", "", formatTime(item.updated_at))
  );

  const actions = el("div", "subscription-actions");
  const dirtyMark = el("span", "dirty-pill sub-dirty hidden", "● 未保存");
  dirtyMark.dataset.role = "dirty";
  const saveButton = el("button", "btn small primary", "保存");
  saveButton.type = "button";
  saveButton.dataset.subAction = "save";
  saveButton.dataset.scope = item.scope;
  saveButton.disabled = state.subscriptionsBusy;
  const removeButton = el("button", "btn small danger", "移除");
  removeButton.type = "button";
  removeButton.dataset.subAction = "delete";
  removeButton.dataset.scope = item.scope;
  removeButton.disabled = state.subscriptionsBusy;
  actions.append(dirtyMark, saveButton, removeButton);

  body.append(timeLabel, meta, actions);
  card.append(body);

  const syncDraftUi = () => {
    const hasDraft = state.subscriptionDrafts.has(item.scope);
    dirtyMark.classList.toggle("hidden", !hasDraft);
    card.classList.toggle("has-draft", hasDraft);
  };
  const syncDraft = () => {
    const currentTime = timeInput.value;
    const currentEnabled = Boolean(toggle.checked);
    if (currentTime !== baseTime || currentEnabled !== baseEnabled) {
      state.subscriptionDrafts.set(item.scope, {
        time: currentTime,
        enabled: currentEnabled,
      });
    } else {
      state.subscriptionDrafts.delete(item.scope);
    }
    syncDraftUi();
  };
  toggle.addEventListener("change", () => {
    const on = toggle.checked;
    status.textContent = on ? "已开启" : "已关闭";
    status.className = "subscription-status " + (on ? "on" : "off");
    card.classList.toggle("is-off", !on);
    syncDraft();
  });
  timeInput.addEventListener("input", syncDraft);
  timeInput.addEventListener("change", syncDraft);
  syncDraftUi();
  return card;
}

function renderSubscriptions(data) {
  state.subscriptions = data;
  const rows = data.subscriptions || [];
  if (state.subscriptionDrafts && state.subscriptionDrafts.size) {
    const scopes = new Set(rows.map((row) => row.scope));
    for (const key of Array.from(state.subscriptionDrafts.keys())) {
      if (!scopes.has(key)) {
        state.subscriptionDrafts.delete(key);
        continue;
      }
      const row = rows.find((item) => item.scope === key);
      const draft = state.subscriptionDrafts.get(key);
      if (
        row &&
        draft &&
        draft.time === (row.time || "08:30") &&
        Boolean(draft.enabled) === Boolean(row.enabled)
      ) {
        // 服务器数据已经与草稿一致，不再视为“未保存”。
        state.subscriptionDrafts.delete(key);
      }
    }
  }
  const enabledCount = data.enabled ?? rows.filter((row) => row.enabled).length;
  $("subs-enabled").textContent = String(enabledCount);
  $("subs-disabled").textContent = String(data.disabled ?? rows.length - enabledCount);
  $("subs-total").textContent = String(data.total ?? rows.length);
  $("subs-default-time").textContent = data.default_time || "08:30";

  const warning = $("subscriptions-global-warning");
  if (data.global_enabled === false) {
    warning.textContent =
      "全局每日新番推送开关已关闭（配置 → 订阅与每日简报 → enable）。逐会话配置会保存，但不会推送，直到全局开启。";
    warning.className = "banner warn";
  } else {
    warning.textContent = "";
    warning.className = "banner hidden";
  }

  const list = $("subscriptions-list");
  list.replaceChildren();
  $("subscriptions-loading").classList.add("hidden");
  $("subscriptions-empty").classList.toggle("hidden", rows.length > 0);
  for (const item of rows) list.append(buildSubscriptionCard(item));
  updateSubscriptionsControls();
}

async function loadSubscriptions(quiet = false, options = {}) {
  const force = Boolean(options && options.force);
  if (subscriptionsPending && !force) return subscriptionsPending;
  const seq = ++subscriptionsRequestSeq;
  state.subscriptionsLoading = true;
  updateSubscriptionsControls();
  const loading = $("subscriptions-loading");
  if (loading) {
    loading.textContent = "正在读取订阅配置…";
    loading.classList.toggle("hidden", Boolean(state.subscriptions));
  }
  const request = (async () => {
    try {
      const data = await bridge.apiGet("subscriptions");
      if (seq !== subscriptionsRequestSeq) return null;
      renderSubscriptions(data);
      return true;
    } catch (err) {
      if (seq !== subscriptionsRequestSeq) return null;
      if (loading) {
        loading.textContent = "读取订阅配置失败：" + errorText(err);
        loading.classList.remove("hidden");
      }
      if (!quiet) showBanner("加载订阅配置失败：" + errorText(err), true);
      return false;
    } finally {
      if (seq === subscriptionsRequestSeq) {
        state.subscriptionsLoading = false;
        subscriptionsPending = null;
        updateSubscriptionsControls();
      }
    }
  })();
  subscriptionsPending = request;
  return request;
}

function clearSubscriptionFormAutoHide() {
  if (subscriptionFormAutoHide) {
    window.clearTimeout(subscriptionFormAutoHide);
    subscriptionFormAutoHide = null;
  }
}

function setSubscriptionFormVisible(visible) {
  clearSubscriptionFormAutoHide();
  const wrap = $("subscription-form-wrap");
  wrap.classList.toggle("hidden", !visible);
  if (visible) {
    const msg = $("subscription-form-msg");
    msg.textContent = "";
    msg.className = "inline-msg";
    if ($("subscription-time").value === "08:30" && state.subscriptions?.default_time) {
      $("subscription-time").value = state.subscriptions.default_time;
    }
    window.setTimeout(() => $("subscription-session").focus(), 30);
  }
}

async function submitSubscriptionCreate(event) {
  event.preventDefault();
  if (state.subscriptionsBusy) return;
  const session = $("subscription-session").value.trim();
  const time = $("subscription-time").value;
  const scope = $("subscription-scope").value.trim();
  const enabled = $("subscription-enabled").checked;
  const msg = $("subscription-form-msg");
  if (!session || !time) {
    msg.textContent = "请填写会话标识与推送时间";
    msg.className = "inline-msg error";
    return;
  }
  state.subscriptionsBusy = true;
  updateSubscriptionsControls();
  const button = $("subscription-create");
  const original = button.textContent;
  button.disabled = true;
  button.textContent = "保存中…";
  msg.textContent = "正在保存会话订阅…";
  msg.className = "inline-msg";
  try {
    const res = await bridge.apiPost("subscriptions/action", {
      action: "save",
      session,
      scope,
      time,
      enabled,
    });
    const message = (res && res.message) || "已新增会话订阅";
    $("subscription-session").value = "";
    $("subscription-scope").value = "";
    msg.textContent = message;
    msg.className = "inline-msg ok";
    showBanner(message);
    toast(message);
    await Promise.all([loadSubscriptions(true, { force: true }), loadStatus()]);
    clearSubscriptionFormAutoHide();
    subscriptionFormAutoHide = window.setTimeout(() => {
      subscriptionFormAutoHide = null;
      setSubscriptionFormVisible(false);
    }, 850);
  } catch (err) {
    msg.textContent = "新增订阅失败：" + errorText(err);
    msg.className = "inline-msg error";
    showBanner("新增订阅失败：" + errorText(err), true);
    toast("新增订阅失败", "error");
  } finally {
    state.subscriptionsBusy = false;
    updateSubscriptionsControls();
    button.disabled = false;
    button.textContent = original;
    if (state.subscriptions) renderSubscriptions(state.subscriptions);
  }
}

async function handleSubscriptionAction(action, scope, values = {}) {
  if (state.subscriptionsBusy) return;
  if (action === "delete") {
    const ok = await confirmDialog({
      title: "移除会话订阅",
      message:
        "确定移除该会话的订阅记录吗？\n\n移除后将丢失该会话的推送时间设置；只想暂停请关闭开关后点「保存」。",
      confirmLabel: "移除",
      icon: "🗑️",
    });
    if (!ok) return;
  }
  if (action === "save" && !values.time) {
    showBanner("推送时间格式应为 HH:MM", true);
    return;
  }
  state.subscriptionsBusy = true;
  updateSubscriptionsControls();
  if (state.subscriptions) {
    renderSubscriptions(state.subscriptions);
    const busyButton = Array.from(
      document.querySelectorAll("#subscriptions-list [data-sub-action]")
    ).find((node) => node.dataset.subAction === action && node.dataset.scope === scope);
    if (busyButton) busyButton.textContent = action === "delete" ? "移除中…" : "保存中…";
  }
  try {
    const body =
      action === "delete"
        ? { action: "delete", scope }
        : { action: "save", scope, enabled: Boolean(values.enabled), time: values.time };
    const res = await bridge.apiPost("subscriptions/action", body);
    state.subscriptionDrafts.delete(scope);
    const message = (res && res.message) || "操作完成";
    showBanner(message);
    toast(message);
    await Promise.all([loadSubscriptions(true, { force: true }), loadStatus()]);
  } catch (err) {
    showBanner("订阅操作失败：" + errorText(err), true);
    toast("订阅操作失败：" + errorText(err), "error");
    await loadSubscriptions(true, { force: true });
  } finally {
    state.subscriptionsBusy = false;
    updateSubscriptionsControls();
    if (state.subscriptions) renderSubscriptions(state.subscriptions);
  }
}

function bindSubscriptionEvents() {
  $("subscriptions-refresh").addEventListener("click", async () => {
    if (state.subscriptionsLoading || state.subscriptionsBusy) return;
    if (hasSubscriptionDrafts()) {
      const ok = await confirmDialog({
        title: "放弃未保存的订阅修改？",
        message:
          "刷新会重新读取服务器上的订阅配置，当前尚未保存的开关 / 时间修改将丢失。",
        confirmLabel: "放弃并刷新",
        icon: "♻️",
      });
      if (!ok) return;
      clearSubscriptionDrafts();
    }
    const [subsOk, statusOk] = await Promise.all([loadSubscriptions(false), loadStatus()]);
    if (subsOk && statusOk) toast("订阅配置已刷新");
    else if (subsOk === false || statusOk === false)
      toast("订阅刷新失败，请查看错误提示", "error");
  });
  $("subscription-form-toggle").addEventListener("click", () => {
    setSubscriptionFormVisible($("subscription-form-wrap").classList.contains("hidden"));
  });
  $("subscription-form-close").addEventListener("click", () => setSubscriptionFormVisible(false));
  document.querySelectorAll("[data-open-sub-form]").forEach((button) => {
    button.addEventListener("click", () => setSubscriptionFormVisible(true));
  });
  $("subscription-form").addEventListener("submit", submitSubscriptionCreate);
  $("subscriptions-list").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-sub-action]");
    const card = button ? button.closest(".subscription-card") : null;
    if (!button || !card) return;
    const action = button.dataset.subAction;
    const values = {
      enabled: Boolean(card.querySelector('[data-role="enabled"]')?.checked),
      time: card.querySelector('[data-role="time"]')?.value || "",
    };
    handleSubscriptionAction(action, card.dataset.scope, values);
  });
}

/* ------------------------------------------------------------ 连通性 */
async function runCheck() {
  const button = $("check");
  if (!button || button.disabled) return;
  const label = button.querySelector(".btn-label") || button;
  const original = label.textContent;
  button.disabled = true;
  label.textContent = "测试中…";
  try {
    const res = await bridge.apiPost("check", {});
    state.checkResult = (res && res.results) || {};
    renderSources();
    const okCount = Object.values(state.checkResult).filter((item) => item.ok).length;
    showBanner("连通性检测完成：成功 " + okCount + " 个数据源");
  } catch (err) {
    showBanner("连通性检测失败：" + errorText(err), true);
  } finally {
    button.disabled = false;
    label.textContent = original;
  }
}

/* ------------------------------------------------------------ 刷新 / 启动 */
function unsavedRefreshParts() {
  const parts = [];
  if (state.configDirty) parts.push("配置修改");
  if (hasSubscriptionDrafts()) parts.push("订阅修改");
  return parts;
}

async function refreshAll(showMessage = false) {
  if (state.refreshing) return false;
  state.refreshing = true;
  setButtonBusy($("refresh"), true, "刷新中…");
  try {
    const unsaved = unsavedRefreshParts();
    if (unsaved.length) {
      const ok = await confirmDialog({
        title: "放弃未保存的修改？",
        message:
          "刷新会重新读取服务器数据，以下未保存修改将丢失：" + unsaved.join("、") + "。",
        confirmLabel: "放弃并刷新",
        icon: "♻️",
      });
      if (!ok) return false;
      if (hasSubscriptionDrafts()) clearSubscriptionDrafts();
    }
    state.checkResult = null;
    hideBanner();
    const ok = await loadStatus();
    if (!ok) return false;
    const results = await Promise.allSettled([
      loadConfig(true),
      loadAccounts(true),
      loadSubscriptions(true),
    ]);
    const failed = results.filter(
      (item) => item.status === "rejected" || item.value === false
    ).length;
    if (failed) {
      showBanner("部分数据刷新失败，请查看对应页面的错误提示", true);
      if (showMessage) toast("刷新未全部成功", "error");
      return false;
    }
    if (showMessage) toast("已刷新状态、配置与用户信息");
    return true;
  } finally {
    state.refreshing = false;
    setButtonBusy($("refresh"), false, "刷新中…");
  }
}

function bindGlobalEvents() {
  bindNavigation();
  bindConfirmModal();
  bindAccountsEvents();
  bindSubscriptionEvents();
  $("refresh").addEventListener("click", () => refreshAll(true));
  $("check").addEventListener("click", runCheck);
  $("config-save").addEventListener("click", saveConfig);
  $("config-reset").addEventListener("click", resetConfig);
  $("config-sticky-save").addEventListener("click", saveConfig);
  $("config-sticky-reset").addEventListener("click", resetConfig);

  const filter = $("config-filter");
  if (filter) {
    filter.addEventListener("input", applyConfigFilter);
    filter.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        clearConfigFilter(true);
      }
    });
  }
  const filterClear = $("config-filter-clear");
  if (filterClear) filterClear.addEventListener("click", () => clearConfigFilter(true));
  const filterReset = $("config-filter-reset");
  if (filterReset) {
    filterReset.addEventListener("click", () => clearConfigFilter(true));
  }
  const groupNav = $("config-group-nav");
  if (groupNav) {
    groupNav.addEventListener("click", (event) => {
      const chip = event.target.closest("button[data-group-jump]");
      if (!chip) return;
      const filterInput = $("config-filter");
      if (filterInput && filterInput.value) {
        filterInput.value = "";
        applyConfigFilter();
      }
      const card = Array.from(document.querySelectorAll("#config-form .group-card")).find(
        (item) => item.dataset.group === chip.dataset.groupJump
      );
      if (!card) return;
      groupNav.querySelectorAll(".group-chip").forEach((button) => {
        button.classList.toggle("is-active", button === chip);
      });
      card.classList.remove("is-target");
      void card.offsetWidth;
      card.classList.add("is-target");
      window.setTimeout(() => card.classList.remove("is-target"), 1700);
      const reduceMotion =
        typeof window.matchMedia === "function" &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      card.scrollIntoView({ block: "start", behavior: reduceMotion ? "auto" : "smooth" });
    });
  }
  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
    if (state.activeTab !== "config" || document.body.classList.contains("modal-open")) return;
    const target = event.target;
    if (
      target &&
      typeof target.closest === "function" &&
      target.closest("input, textarea, select, [contenteditable='true']")
    ) {
      return;
    }
    if (!filter) return;
    event.preventDefault();
    filter.focus();
  });

  const backToTop = $("back-to-top");
  if (backToTop) backToTop.addEventListener("click", scrollToTop);
  window.addEventListener("scroll", updateBackToTop, { passive: true });
  updateBackToTop();

  const form = $("config-form");
  form.addEventListener("input", markConfigDirty);
  form.addEventListener("change", markConfigDirty);
  document.addEventListener("click", handleCopyClick);
  window.addEventListener("beforeunload", (event) => {
    if (!state.configDirty && !hasSubscriptionDrafts()) return;
    event.preventDefault();
    event.returnValue = "";
  });
}

async function init() {
  if (!bridge) {
    showBanner("未检测到 AstrBotPluginView：请从 AstrBot Dashboard 的插件页面打开本控制台。", true);
    return;
  }
  try {
    await bridge.ready();
  } catch (err) {
    showBanner("AstrBot 面板桥接初始化失败：" + errorText(err), true);
    return;
  }
  bindGlobalEvents();
  await refreshAll(false);
  state.initialised = true;
}

init();
