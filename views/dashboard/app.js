/* 我是冻鳗糕手 · 状态面板（AstrBot Plugin View Bridge）
 * 文档：https://docs.astrbot.app/dev/star/guides/plugin-views/plugin-page.html
 */
const bridge = window.AstrBotPluginView;

const $ = (id) => document.getElementById(id);

let status = null;
let checkResult = null;

function showBanner(text, isError = false) {
  const banner = $("banner");
  banner.textContent = text;
  banner.className = "banner" + (isError ? " error" : "");
}

function hideBanner() {
  $("banner").className = "banner hidden";
}

function setRows(dl, rows) {
  dl.replaceChildren();
  for (const [label, value] of rows) {
    const dt = document.createElement("dt");
    dt.textContent = label;
    const dd = document.createElement("dd");
    dd.textContent = value === undefined || value === null || value === "" ? "—" : String(value);
    dl.append(dt, dd);
  }
}

function renderSources() {
  if (!status) return;
  const box = $("sources");
  box.replaceChildren();
  for (const src of status.sources || []) {
    const row = document.createElement("div");
    row.className = "source";

    const dot = document.createElement("span");
    dot.className = "dot " + (src.enabled ? "ok" : "off");

    const main = document.createElement("div");
    main.style.minWidth = "0";

    const name = document.createElement("div");
    name.className = "source-name";
    name.textContent = src.name;

    const detail = document.createElement("div");
    detail.className = "source-detail";
    detail.textContent = src.enabled ? src.detail : "已关闭";

    main.append(name, detail);

    const probe = checkResult && checkResult[src.id];
    if (probe) {
      const result = document.createElement("div");
      result.className = "source-result " + (probe.ok ? "ok" : "bad");
      result.textContent = (probe.ok ? "✓ " : "✗ ") + probe.message + " · " + probe.ms + " ms";
      main.append(result);
    }

    row.append(dot, main);
    box.append(row);
  }
}

function renderStatus(data) {
  $("plugin-name").textContent = data.display_name || "我是冻鳗糕手";
  $("version").textContent = "v" + (data.version || "?");
  const astrbot = $("astrbot-version");
  if (data.astrbot_version) {
    astrbot.textContent = "AstrBot " + data.astrbot_version;
    astrbot.hidden = false;
  } else {
    astrbot.hidden = true;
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

  const features = data.features || {};
  const shelf = features.shelf || {};
  const subs = features.subscriptions || {};
  const quiz = features.quiz || {};
  setRows($("features"), [
    [
      "Bangumi 个人书架",
      shelf.enabled
        ? (shelf.accounts || 0) + " 位用户已登录 · " + (shelf.entries || 0) + " 条收藏"
        : "已关闭",
    ],
    [
      "每日简报订阅",
      subs.enabled
        ? (subs.count || 0) + " 个会话 · 默认 " + (subs.default_time || "08:30")
        : "已关闭",
    ],
    ["猜番 / 随机盲盒", quiz.enabled ? "可用" : "已关闭"],
    ["AniList / trace.moe", (() => {
      const on = (data.sources || []).filter(
        (s) => (s.id === "anilist" || s.id === "trace_moe") && s.enabled
      ).length;
      return on + " / 2 已启用";
    })()],
  ]);

  const tools = $("tools");
  tools.replaceChildren();
  for (const name of data.tools || []) {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = name;
    tools.append(chip);
  }
  $("tool-count").textContent = "（" + (data.tools || []).length + " 个已注册）";

  const links = data.links || {};
  if (links.moegirl) $("link-moegirl").href = links.moegirl;
  if (links.bangumi) $("link-bangumi").href = links.bangumi;
}

async function loadStatus() {
  hideBanner();
  try {
    status = await bridge.apiGet("status");
    renderStatus(status);
  } catch (err) {
    showBanner("加载状态失败：" + (err && err.message ? err.message : err), true);
  }
}

async function runCheck() {
  const button = $("check");
  button.disabled = true;
  const original = button.textContent;
  button.textContent = "测试中…";
  try {
    const res = await bridge.apiPost("check", {});
    checkResult = (res && res.results) || {};
    renderSources();
    const okCount = Object.values(checkResult).filter((x) => x.ok).length;
    showBanner("连通性检测完成：成功 " + okCount + " 个数据源");
  } catch (err) {
    showBanner("连通性检测失败：" + (err && err.message ? err.message : err), true);
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

async function init() {
  if (!bridge) {
    showBanner("未检测到 AstrBotPluginView：请从 AstrBot Dashboard 的插件页面打开本面板。", true);
    return;
  }
  await bridge.ready();
  $("refresh").addEventListener("click", loadStatus);
  $("check").addEventListener("click", runCheck);
  await loadStatus();
}

init();
