"""Dashboard 插件页面浏览器 E2E 测试（Playwright + Chromium）。

用本地静态服务器托管 views/dashboard，并注入 mock 的 window.AstrBotPluginView 桥接，
验证控制台真实浏览器行为：总览/连通性、全量配置表单（保存/敏感字段/重置）、
用户登录信息管理（列表/绑定/同步/退出/清空）与错误提示。

CI 运行：
    pip install playwright && python -m playwright install --with-deps chromium
    python tests/test_dashboard_e2e.py
本地可用环境变量 PLAYWRIGHT_CHROMIUM_EXECUTABLE 指定已有的 Chromium 可执行文件。
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASH_DIR = ROOT / "views" / "dashboard"
VERSION = (
    re.search(
        r'^version:\s*"?([^"\n]+)', (ROOT / "metadata.yaml").read_text(encoding="utf-8"), re.M
    )
    .group(1)
    .strip()
)
SCHEMA = json.loads((ROOT / "config.schema.json").read_text(encoding="utf-8"))

PASS = 0
FAIL = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS  {label}")
    else:
        FAIL += 1
        print(f"  FAIL  {label}  {detail}")


# ---------------------------------------------------------------- mock 数据
MOCK_STATUS = {
    "display_name": "我是冻鳗糕手",
    "version": VERSION,
    "astrbot_version": "4.30.5",
    "enabled": True,
    "sources": [
        {
            "id": "bangumi",
            "name": "Bangumi",
            "enabled": True,
            "detail": "重试 2 次，Access Token 已配置，2 位用户已登录",
            "capabilities": [
                "search",
                "subject",
                "characters",
                "related",
                "calendar",
                "person",
                "collection",
            ],
        },
        {
            "id": "moegirl",
            "name": "萌娘百科",
            "enabled": True,
            "detail": "匿名只读 · 标题前缀匹配 + 信息框",
            "capabilities": ["search", "article", "infobox"],
        },
        {
            "id": "anilist",
            "name": "AniList",
            "enabled": True,
            "detail": "公开 GraphQL · 多站评分 / 本季 / 推荐",
            "capabilities": ["search", "compare", "seasonal", "recommendations"],
        },
        {
            "id": "trace_moe",
            "name": "trace.moe",
            "enabled": True,
            "detail": "免费匿名额度 · 以图搜番",
            "capabilities": ["image_search", "quota"],
        },
    ],
    "features": {
        "shelf": {"enabled": True, "accounts": 2, "entries": 7},
        "subscriptions": {"enabled": True, "count": 3, "default_time": "08:30"},
        "quiz": {"enabled": True},
    },
    "network": {
        "proxy": "http://127.0.0.1:7890",
        "timeout": 15,
        "cache_ttl": 600,
        "max_concurrent": 4,
    },
    "render": {"mode": "图片卡片", "quality": 92, "show_cover": True},
    "tools": [f"tool_{i}" for i in range(9)],
    "sessions": 3,
    "session_ttl": 900,
    "option_limit": 10,
    "cover_limit": 4,
    "links": {
        "moegirl": "https://zh.moegirl.org.cn/",
        "bangumi": "https://bgm.tv/",
        "anilist": "https://anilist.co/",
        "trace_moe": "https://trace.moe/",
    },
}

MOCK_CHECK = {
    "results": {
        "bangumi": {"ok": True, "ms": 123, "message": "搜索成功，返回 1 条"},
        "moegirl": {"ok": False, "ms": 45, "message": "HTTP 429（触发限流）"},
        "anilist": {"ok": True, "ms": 88, "message": "搜索成功，返回 1 条"},
        "trace_moe": {"ok": True, "ms": 32, "message": "配额 97/100（24h）"},
    }
}

MOCK_ACCOUNTS = {
    "accounts": [
        {
            "user_key": "aiocqhttp:10001",
            "platform": "aiocqhttp",
            "sender_id": "10001",
            "nickname": "测试员",
            "username": "tester",
            "user_id": 200,
            "logged_in_at": 1798000000,
            "last_sync_at": 1798003600,
            "shelf_total": 5,
            "by_status": {"1": 1, "2": 2, "3": 2},
            "dirty": 0,
            "has_token": True,
            "sync_error": "",
        },
        {
            "user_key": "telegram:20002",
            "platform": "telegram",
            "sender_id": "20002",
            "nickname": "追番人",
            "username": "watcher",
            "user_id": 300,
            "logged_in_at": 1797900000,
            "last_sync_at": 0,
            "shelf_total": 2,
            "by_status": {"1": 2},
            "dirty": 0,
            "has_token": True,
            "sync_error": "",
        },
    ],
    "total": 2,
    "shelf_total": 7,
    "dirty_total": 0,
    "live": True,
}

MOCK_SUBSCRIPTIONS = {
    "subscriptions": [
        {
            "scope": "group:aiocqhttp:10001",
            "session": "aiocqhttp:GroupMessage:10001",
            "platform": "aiocqhttp",
            "session_type": "group",
            "session_id": "10001",
            "session_label": "群聊 · 10001",
            "enabled": True,
            "time": "08:30",
            "last_date": "2026-12-24",
            "owner": "aiocqhttp:10001",
            "updated_at": 1798001000,
        },
        {
            "scope": "aiocqhttp:FriendMessage:20002",
            "session": "aiocqhttp:FriendMessage:20002",
            "platform": "aiocqhttp",
            "session_type": "private",
            "session_id": "20002",
            "session_label": "私聊 · 20002",
            "enabled": True,
            "time": "09:15",
            "last_date": "",
            "owner": "aiocqhttp:20002",
            "updated_at": 1798000500,
        },
        {
            "scope": "group:telegram:30003",
            "session": "telegram:GroupMessage:30003",
            "platform": "telegram",
            "session_type": "group",
            "session_id": "30003",
            "session_label": "群聊 · 30003",
            "enabled": True,
            "time": "10:30",
            "last_date": "2026-12-23",
            "owner": "telegram:30003",
            "updated_at": 1798000200,
        },
        {
            "scope": "group:aiocqhttp:40004",
            "session": "aiocqhttp:GroupMessage:40004",
            "platform": "aiocqhttp",
            "session_type": "group",
            "session_id": "40004",
            "session_label": "群聊 · 40004",
            "enabled": False,
            "time": "21:00",
            "last_date": "2026-12-20",
            "owner": "aiocqhttp:40004",
            "updated_at": 1798000100,
        },
    ],
    "total": 4,
    "enabled": 3,
    "disabled": 1,
    "default_time": "08:30",
    "global_enabled": True,
}

GROUP_ICONS = {
    "general": "🎛️",
    "network": "🌐",
    "bangumi": "🎬",
    "moegirl": "📖",
    "anilist": "✨",
    "trace_moe": "🔎",
    "subscriptions": "📬",
    "reply": "💬",
}
MOCK_CONFIG_OVERRIDES = {
    "network.proxy": "http://127.0.0.1:7890",
}


def build_mock_config() -> dict:
    """从真实 config.schema.json 生成 29 字段的 mock 配置表单数据。"""
    groups: list[dict] = []

    def field_payload(path: str, spec: dict) -> dict:
        field = {
            "path": path,
            "key": path.split(".")[-1],
            "type": spec.get("type", "string"),
            "description": spec.get("description", ""),
            "hint": spec.get("hint", ""),
            "default": spec.get("default"),
        }
        for key in ("options", "labels", "subtitles", "slider"):
            if key in spec:
                field[key] = spec[key]
        if spec.get("secret"):
            field["secret"] = True
            field["value"] = ""
            field["has_value"] = True
        else:
            field["value"] = MOCK_CONFIG_OVERRIDES.get(path, spec.get("default"))
        return field

    enable_spec = SCHEMA["enable"]
    groups.append(
        {
            "key": "general",
            "title": "总开关",
            "icon": GROUP_ICONS["general"],
            "description": enable_spec.get("description", "总开关"),
            "hint": enable_spec.get("hint", ""),
            "fields": [field_payload("enable", enable_spec)],
        }
    )
    for key, spec in SCHEMA.items():
        if key == "enable":
            continue
        groups.append(
            {
                "key": key,
                "title": spec.get("description", key),
                "icon": GROUP_ICONS.get(key, "⚙️"),
                "description": spec.get("description", key),
                "hint": spec.get("hint", ""),
                "fields": [
                    field_payload(f"{key}.{sub_key}", sub_spec)
                    for sub_key, sub_spec in spec["items"].items()
                ],
            }
        )
    return {
        "groups": groups,
        "field_count": sum(len(group["fields"]) for group in groups),
        "schema_version": 1,
    }


MOCK_CONFIG = build_mock_config()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args, **kwargs):  # noqa: D102
        pass


def start_server():
    handler = functools.partial(QuietHandler, directory=str(DASH_DIR))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def mock_bridge_script() -> str:
    return (
        "window.__calls = [];\n"
        "window.__lastConfigPost = null;\n"
        "window.__configSaves = 0;\n"
        "window.__lastAccountAction = null;\n"
        "window.__lastSubscriptionAction = null;\n"
        "window.__dialogs = [];\n"
        f"window.__mockStatus = {json.dumps(MOCK_STATUS, ensure_ascii=False)};\n"
        f"window.__mockCheck = {json.dumps(MOCK_CHECK, ensure_ascii=False)};\n"
        f"window.__mockConfig = {json.dumps(MOCK_CONFIG, ensure_ascii=False)};\n"
        f"window.__mockAccounts = {json.dumps(MOCK_ACCOUNTS, ensure_ascii=False)};\n"
        f"window.__mockSubscriptions = {json.dumps(MOCK_SUBSCRIPTIONS, ensure_ascii=False)};\n"
        "window.AstrBotPluginView = {\n"
        "  ready: async () => true,\n"
        "  apiGet: async (path) => {\n"
        "    window.__calls.push(['GET', path]);\n"
        "    if (path === 'status') return window.__mockStatus;\n"
        "    if (path === 'config') return window.__mockConfig;\n"
        "    if (path === 'accounts') return window.__mockAccounts;\n"
        "    if (path === 'subscriptions') return window.__mockSubscriptions;\n"
        "    throw new Error('unknown GET ' + path);\n"
        "  },\n"
        "  apiPost: async (path, body) => {\n"
        "    window.__calls.push(['POST', path, body]);\n"
        "    if (path === 'check') return window.__mockCheck;\n"
        "    if (path === 'config') {\n"
        "      window.__lastConfigPost = body;\n"
        "      window.__configSaves += 1;\n"
        "      return { ok: true, message: '配置已保存并生效' };\n"
        "    }\n"
        "    if (path === 'accounts/action') {\n"
        "      window.__lastAccountAction = body;\n"
        "      const labels = { bind: '已绑定 Bangumi 账号', sync: '已从 Bangumi 刷新收藏（7 条）', logout: '已退出 Bangumi 登录（本地收藏缓存已清除）', clear_shelf: '已清除本地收藏缓存（5 条）；下次查看会从 Bangumi 重新拉取' };\n"
        "      return { ok: true, message: labels[body.action] || '操作完成' };\n"
        "    }\n"
        "    if (path === 'subscriptions/action') {\n"
        "      window.__lastSubscriptionAction = body;\n"
        "      const store = window.__mockSubscriptions;\n"
        "      if (body.action === 'delete') {\n"
        "        store.subscriptions = store.subscriptions.filter((s) => s.scope !== body.scope);\n"
        "        store.total = store.subscriptions.length;\n"
        "        store.enabled = store.subscriptions.filter((s) => s.enabled).length;\n"
        "        store.disabled = store.total - store.enabled;\n"
        "        return { ok: true, message: '已移除该会话的订阅记录' };\n"
        "      }\n"
        "      if (body.action === 'save') {\n"
        "        let rec = store.subscriptions.find((s) => s.scope === body.scope);\n"
        "        if (rec) {\n"
        "          rec.enabled = Boolean(body.enabled);\n"
        "          rec.time = body.time;\n"
        "          rec.updated_at = Math.floor(Date.now() / 1000);\n"
        "        } else {\n"
        "          const session = body.session || '';\n"
        "          const parts = session.split(':');\n"
        "          const isGroup = parts.some((p) => /group/i.test(p));\n"
        "          const isPrivate = parts.some((p) => /friend|private/i.test(p));\n"
        "          const kind = isGroup ? 'group' : isPrivate ? 'private' : 'unknown';\n"
        "          const sid = parts.length > 2 ? parts.slice(2).join(':') : session;\n"
        "          const scope = body.scope || (kind === 'group' ? 'group:' + parts[0] + ':' + sid : session);\n"
        "          rec = {\n"
        "            scope,\n"
        "            session,\n"
        "            platform: parts[0] || '—',\n"
        "            session_type: kind,\n"
        "            session_id: sid || '—',\n"
        "            session_label: (kind === 'group' ? '群聊 · ' : kind === 'private' ? '私聊 · ' : '会话 · ') + sid,\n"
        "            enabled: Boolean(body.enabled),\n"
        "            time: body.time,\n"
        "            last_date: '',\n"
        "            owner: '',\n"
        "            updated_at: Math.floor(Date.now() / 1000),\n"
        "          };\n"
        "          store.subscriptions.push(rec);\n"
        "        }\n"
        "        store.total = store.subscriptions.length;\n"
        "        store.enabled = store.subscriptions.filter((s) => s.enabled).length;\n"
        "        store.disabled = store.total - store.enabled;\n"
        "        return { ok: true, message: body.session ? '已新增会话订阅' : '已保存会话订阅' };\n"
        "      }\n"
        "      return { ok: true, message: '操作完成' };\n"
        "    }\n"
        "    throw new Error('unknown POST ' + path);\n"
        "  },\n"
        "};\n"
    )


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: dashboard browser E2E")
    print("=" * 60)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP: playwright 未安装（CI 中应先 pip install playwright）")
        return 2

    httpd, base_url = start_server()
    executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None
    try:
        with sync_playwright() as p:
            browser = (
                p.chromium.launch(executable_path=executable) if executable else p.chromium.launch()
            )
            page = browser.new_page(viewport={"width": 1180, "height": 1000})
            page_errors: list[str] = []
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            dialogs: list[str] = []

            def on_dialog(dialog):
                dialogs.append(dialog.message)
                dialog.accept()

            page.on("dialog", on_dialog)
            page.add_init_script(mock_bridge_script())
            page.goto(base_url + "/index.html", wait_until="networkidle")
            page.wait_for_function(
                "document.getElementById('version').textContent === " + json.dumps("v" + VERSION)
            )
            page.wait_for_function("document.querySelectorAll('#sources .source').length === 4")

            # ---------------------------------------------------------- 总览
            check("页面标题", "冻鳗糕手" in page.title(), page.title())
            check("首屏插件名", page.text_content("#plugin-name") == "我是冻鳗糕手")
            check("首屏版本号", page.text_content("#version") == f"v{VERSION}")
            check(
                "AstrBot 版本徽标",
                page.is_visible("#astrbot-version")
                and "4.30.5" in (page.text_content("#astrbot-version") or ""),
            )
            check(
                "新品牌标识存在",
                page.is_visible(".brand-mark") and "冻" in page.text_content(".brand-mark"),
            )
            check("四标签导航", page.locator(".nav-item").count() == 4)
            check(
                "四标签名称",
                page.locator(".nav-item .nav-copy strong").all_text_contents()
                == ["总览", "配置", "订阅", "用户账号"],
                str(page.locator(".nav-item .nav-copy strong").all_text_contents()),
            )
            check("统计卡片 6 个", page.locator(".stat-card").count() == 6)
            check("统计：数据源 4/4", page.text_content("#stat-sources") == "4 / 4")
            check("统计：登录用户 2", page.text_content("#stat-accounts") == "2")
            check("统计：书架 7", page.text_content("#stat-shelf") == "7")
            check("统计：订阅 3", page.text_content("#stat-subs") == "3")
            check("统计：工具 9", page.text_content("#stat-tools") == "9")
            check("数据源渲染 4 个", page.locator(".source").count() == 4)
            check(
                "数据源名称",
                page.locator(".source-name").all_text_contents()
                == ["Bangumi", "萌娘百科", "AniList", "trace.moe"],
                str(page.locator(".source-name").all_text_contents()),
            )
            check("启用状态圆点", page.locator(".source .dot.ok").count() == 4)
            check("数据源能力标签", page.locator(".source .cap-chip").count() >= 8)
            check("工具 chip 数量 9", page.locator("#tools .chip").count() == 9)
            check("工具计数", "9 个已注册" in (page.text_content("#tool-count") or ""))
            config_text = page.text_content("#config") or ""
            check(
                "配置区渲染代理/超时",
                "http://127.0.0.1:7890" in config_text and "15 秒" in config_text,
                config_text,
            )
            check("会话区活跃会话 3", "3" in (page.text_content("#session") or ""))
            features_text = page.text_content("#features") or ""
            check(
                "扩展功能：书架统计",
                "2 位用户已登录" in features_text and "7 条收藏" in features_text,
                features_text,
            )
            check(
                "扩展功能：简报订阅",
                "3 个会话" in features_text and "默认 08:30" in features_text,
                features_text,
            )
            check("扩展功能：扩展源计数", "2 / 2 已启用" in features_text, features_text)
            check(
                "链接写入",
                page.get_attribute("#link-moegirl", "href") == "https://zh.moegirl.org.cn/",
            )
            check(
                "新增数据源链接",
                page.get_attribute("#link-anilist", "href") == "https://anilist.co/",
            )
            check("初始无错误横幅", page.locator("#banner.hidden").count() == 1)
            calls = page.evaluate("window.__calls")
            for path in ("status", "config", "accounts", "subscriptions"):
                check(
                    f"初始化调用 GET {path}",
                    any(c[0] == "GET" and c[1] == path for c in calls),
                    str(calls),
                )

            # ---------------------------------------------------------- 连通性
            page.click("#check")
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('连通性检测完成')"
            )
            banner = page.text_content("#banner") or ""
            check("探测结果横幅", "成功 3 个数据源" in banner, banner)
            check(
                "成功/失败结果 3 与 1",
                page.locator(".source-result.ok").count() == 3
                and page.locator(".source-result.bad").count() == 1,
            )
            check("探测消息内容", "HTTP 429" in (page.text_content("#sources") or ""))
            check(
                "按钮恢复可用",
                page.is_enabled("#check")
                and (page.text_content("#check .btn-label") or "") == "测试连通性",
            )
            check(
                "调用 POST check",
                any(c[0] == "POST" and c[1] == "check" for c in page.evaluate("window.__calls")),
            )

            # ---------------------------------------------------------- 配置
            page.click('.nav-item[data-tab="config"]')
            page.wait_for_function("document.querySelectorAll('#config-form .field').length === 29")
            check("切到配置页", page.text_content("#page-title") == "配置")
            check("配置分组 8 个", page.locator("#config-form .group-card").count() == 8)
            check("配置字段 29 个", page.locator("#config-form .field").count() == 29)
            check("配置计数文案", page.text_content("#config-count") == "29")
            check(
                "全部关键分组标题",
                all(
                    title in (page.text_content("#config-form") or "")
                    for title in (
                        "网络设置",
                        "Bangumi 设置",
                        "萌娘百科设置",
                        "AniList 扩展设置",
                        "订阅与每日简报",
                        "回复设置",
                    )
                ),
            )
            check(
                "全部配置项路径存在（含开关/secret/时间）",
                all(
                    page.locator(f'#config-form .field[data-path="{path}"]').count() == 1
                    for path in (
                        "enable",
                        "network.proxy",
                        "network.bangumi_fallback_api_base",
                        "bangumi.access_token",
                        "moegirl.extract_max_chars",
                        "anilist.enable",
                        "trace_moe.enable",
                        "subscriptions.default_time",
                        "reply.render_mode",
                        "reply.max_concurrent",
                    )
                ),
            )
            check(
                "滑块字段 12 个",
                page.locator('#config-form .field input[type="range"]').count() == 12,
            )
            check("下拉字段 1 个", page.locator("#config-form .field select").count() == 1)
            check(
                "密钥输入框 1 个",
                page.locator('#config-form .field input[type="password"]').count() == 1,
            )
            check(
                "开关字段 8 个",
                page.locator('#config-form .switch input[type="checkbox"]').count() == 8,
            )
            secret_wrap = page.locator('#config-form .field[data-path="bangumi.access_token"]')
            check(
                "已设置密钥显示占位提示且不回显",
                "已保存"
                in (
                    secret_wrap.locator('input[data-role="value"]').get_attribute("placeholder")
                    or ""
                )
                and (page.text_content("#config-form") or "").count("access_token") >= 1
                and "已配置" in (secret_wrap.text_content() or ""),
            )
            check(
                "渲染模式下拉含副标题",
                "需 AstrBot T2I"
                in (
                    page.locator(
                        '#config-form .field[data-path="reply.render_mode"]'
                    ).text_content()
                    or ""
                ),
            )

            # 修改整数字段 → dirty → 保存
            num = page.locator(
                '#config-form .field[data-path="network.timeout"] [data-role="value"]'
            )
            num.fill("25")
            check("修改后出现未保存提示", page.is_visible("#config-dirty"))
            check("配置页底部悬浮保存条出现", page.is_visible("#config-sticky"))
            page.click("#config-save")
            page.wait_for_function("window.__configSaves === 1")
            post = page.evaluate("window.__lastConfigPost")
            check(
                "保存 payload 覆盖 28 个非空字段（29 项中 secret 留空不提交）",
                len(post.get("values", {})) == 28 and len(post.get("values", {})) + 1 == 29,
                str(len(post.get("values", {}))),
            )
            check(
                "保存 payload 含修改后的超时",
                post["values"].get("network.timeout") == 25,
                str(post.get("values", {}).get("network.timeout")),
            )
            check(
                "保存 payload 含下拉/布尔/滑块值",
                post["values"].get("reply.render_mode") == "图片卡片"
                and post["values"].get("enable") is True
                and post["values"].get("reply.card_quality") == 92,
            )
            check(
                "未填写的 secret 不出现在 values",
                "bangumi.access_token" not in post.get("values", {}),
            )
            check("保存后无未保存提示", page.locator("#config-dirty.hidden").count() == 1)
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('配置已保存并生效')"
            )

            # 修改 secret + 时间 → 保存
            page.fill(
                '#config-form .field[data-path="bangumi.access_token"] [data-role="value"]',
                "new-secret-token-e2e",
            )
            page.fill(
                '#config-form .field[data-path="subscriptions.default_time"] [data-role="value"]',
                "07:30",
            )
            page.click("#config-save")
            page.wait_for_function("window.__configSaves === 2")
            post = page.evaluate("window.__lastConfigPost")
            check(
                "secret 新值进入 payload",
                post["values"].get("bangumi.access_token") == "new-secret-token-e2e",
            )
            check("时间值进入 payload", post["values"].get("subscriptions.default_time") == "07:30")
            check(
                "保存后页面不回显新 secret",
                "new-secret-token-e2e" not in (page.text_content("#config-form") or ""),
            )

            # 清除 secret
            page.check('#config-form .field[data-path="bangumi.access_token"] [data-role="clear"]')
            page.click("#config-save")
            page.wait_for_function("window.__configSaves === 3")
            post = page.evaluate("window.__lastConfigPost")
            check(
                "清除 secret 通过 clear 列表提交",
                post.get("clear") == ["bangumi.access_token"]
                and "bangumi.access_token" not in post.get("values", {}),
                str(post.get("clear")),
            )

            # 重置
            num = page.locator(
                '#config-form .field[data-path="network.timeout"] [data-role="value"]'
            )
            num.fill("33")
            page.click("#config-reset")
            check(
                "重置恢复配置初值",
                page.input_value(
                    '#config-form .field[data-path="network.timeout"] [data-role="value"]'
                )
                == "15",
            )
            check("重置隐藏 dirty 提示", page.locator("#config-dirty.hidden").count() == 1)

            # ---------------------------------------------------------- 订阅
            page.click('.nav-item[data-tab="subscriptions"]')
            page.wait_for_function(
                "document.querySelectorAll('#subscriptions-list .subscription-card').length === 4"
            )
            check("切到订阅页", page.text_content("#page-title") == "订阅")
            check(
                "订阅统计 3 开 / 1 关 / 共 4",
                page.text_content("#subs-enabled") == "3"
                and page.text_content("#subs-disabled") == "1"
                and page.text_content("#subs-total") == "4",
            )
            check("订阅默认时间展示", page.text_content("#subs-default-time") == "08:30")
            check(
                "全局开启无警告", page.locator("#subscriptions-global-warning.hidden").count() == 1
            )
            subs_text = page.text_content("#subscriptions-list") or ""
            check(
                "订阅会话标签",
                all(
                    x in subs_text
                    for x in ("群聊 · 10001", "私聊 · 20002", "群聊 · 30003", "群聊 · 40004")
                ),
            )
            check(
                "订阅原始会话标识",
                "aiocqhttp:GroupMessage:10001" in subs_text
                and "aiocqhttp:FriendMessage:20002" in subs_text,
            )
            check(
                "逐会话开关 3 开 1 关",
                page.locator('#subscriptions-list [data-role="enabled"]:checked').count() == 3
                and page.locator('#subscriptions-list [data-role="enabled"]:not(:checked)').count()
                == 1,
            )
            first_card = page.locator("#subscriptions-list .subscription-card").first
            check(
                "第一条会话时间 08:30",
                first_card.locator('[data-role="time"]').input_value() == "08:30",
            )

            # 改时间并保存
            first_card.locator('[data-role="time"]').fill("07:45")
            first_card.locator('[data-sub-action="save"]').click()
            page.wait_for_function(
                "window.__lastSubscriptionAction && window.__lastSubscriptionAction.action === 'save'"
            )
            action = page.evaluate("window.__lastSubscriptionAction")
            check(
                "保存订阅提交 scope/enabled/time",
                action.get("scope") == "group:aiocqhttp:10001"
                and action.get("enabled") is True
                and action.get("time") == "07:45",
                str(action),
            )
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('已保存会话订阅')"
            )
            check("保存订阅成功提示", "已保存会话订阅" in (page.text_content("#banner") or ""))

            # 关闭第一条会话并保存
            first_card = page.locator("#subscriptions-list .subscription-card").first
            first_card.locator(".switch-track").click()
            check("关闭开关状态即时变化", "已关闭" in (first_card.text_content() or ""))
            first_card.locator('[data-sub-action="save"]').click()
            page.wait_for_function(
                "window.__lastSubscriptionAction && window.__lastSubscriptionAction.action === 'save' && window.__lastSubscriptionAction.enabled === false"
            )
            action = page.evaluate("window.__lastSubscriptionAction")
            check(
                "关闭会话提交 enabled=false",
                action.get("enabled") is False and action.get("time") == "07:45",
                str(action),
            )

            # 新增会话订阅
            page.click("#subscription-form-toggle")
            check("新增订阅表单展开", page.is_visible("#subscription-form-wrap"))
            page.fill("#subscription-session", "aiocqhttp:GroupMessage:88888")
            page.fill("#subscription-time", "23:30")
            page.click("#subscription-create")
            page.wait_for_function(
                "window.__lastSubscriptionAction && window.__lastSubscriptionAction.session === 'aiocqhttp:GroupMessage:88888'"
            )
            action = page.evaluate("window.__lastSubscriptionAction")
            check(
                "新增订阅提交 session/time/enabled",
                action.get("action") == "save"
                and action.get("time") == "23:30"
                and action.get("enabled") is True
                and action.get("session") == "aiocqhttp:GroupMessage:88888",
                str(action),
            )
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('已新增会话订阅')"
            )
            check("新增成功后清空会话输入", page.input_value("#subscription-session") == "")
            page.wait_for_timeout(1000)
            check("新增表单自动收起", page.locator("#subscription-form-wrap.hidden").count() == 1)

            # 移除订阅：自定义确认弹窗（不使用 window.confirm，AstrBot iframe 可能禁用原生弹窗）
            first_card = page.locator("#subscriptions-list .subscription-card").first
            first_card.locator('[data-sub-action="delete"]').click()
            page.wait_for_selector("#confirm-modal:not(.hidden)")
            check("移除订阅弹出自定义确认弹窗", page.is_visible("#confirm-modal"))
            check(
                "移除确认弹窗文案",
                page.text_content("#confirm-title") == "移除会话订阅"
                and "移除该会话的订阅记录" in (page.text_content("#confirm-message") or ""),
                (page.text_content("#confirm-title") or "")
                + " / "
                + (page.text_content("#confirm-message") or ""),
            )
            check(
                "确认前尚未提交删除",
                page.evaluate(
                    "window.__lastSubscriptionAction && window.__lastSubscriptionAction.action"
                )
                != "delete",
            )
            # 取消：弹窗关闭、记录仍在
            page.click("#confirm-cancel")
            page.wait_for_selector("#confirm-modal.hidden", state="attached")
            check(
                "取消移除后不发送请求且记录保留",
                page.evaluate(
                    "window.__lastSubscriptionAction && window.__lastSubscriptionAction.action"
                )
                != "delete"
                and page.locator("#subscriptions-list .subscription-card").count() == 5,
            )
            # 再次移除并确认
            page.locator("#subscriptions-list .subscription-card").first.locator(
                '[data-sub-action="delete"]'
            ).click()
            page.wait_for_selector("#confirm-modal:not(.hidden)")
            page.click("#confirm-ok")
            page.wait_for_function(
                "window.__lastSubscriptionAction && window.__lastSubscriptionAction.action === 'delete'"
            )
            action = page.evaluate("window.__lastSubscriptionAction")
            check(
                "移除订阅提交 scope",
                action.get("scope") == "group:aiocqhttp:10001",
                str(action),
            )
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('已移除该会话的订阅记录')"
            )
            page.wait_for_function(
                "document.querySelectorAll('#subscriptions-list .subscription-card').length === 4"
            )
            check(
                "确认后移除生效（列表 5→4）",
                page.locator("#subscriptions-list .subscription-card").count() == 4
                and page.locator("#confirm-modal.hidden").count() == 1,
            )

            # ---------------------------------------------------------- 用户账号
            page.click('.nav-item[data-tab="accounts"]')
            page.wait_for_function(
                "document.querySelectorAll('#accounts-list .account-card').length === 2"
            )
            check("切到用户账号页", page.text_content("#page-title") == "用户账号")
            check("账号卡片 2 个", page.locator("#accounts-list .account-card").count() == 2)
            accounts_text = page.text_content("#accounts-list") or ""
            check(
                "账号昵称/用户名/UID 展示",
                all(
                    x in accounts_text
                    for x in ("测试员", "@tester", "UID 200", "追番人", "@watcher", "UID 300")
                ),
            )
            check(
                "用户标识展示",
                "aiocqhttp:10001" in accounts_text and "telegram:20002" in accounts_text,
            )
            check(
                "登录时间/上次拉取展示",
                "登录时间" in accounts_text
                and "上次拉取" in accounts_text
                and "尚未同步" not in accounts_text[: accounts_text.find("telegram:20002")],
            )
            check(
                "收藏条目实时拉取展示",
                "5 条 · 已从 Bangumi 实时拉取" in accounts_text
                and "2 条 · 已从 Bangumi 实时拉取" in accounts_text,
            )
            check(
                "账号统计条 4 项",
                page.locator("#accounts-stats .mini-stat").count() == 4
                and page.text_content("#accounts-total") == "2"
                and page.text_content("#accounts-shelf") == "7"
                and page.text_content("#accounts-mode") == "Bangumi 实时"
                and page.locator("#accounts-dirty").count() == 0,
            )
            check(
                "账号页已无待同步/待推送文案",
                "待同步" not in accounts_text and "立即同步" not in accounts_text,
            )
            check(
                "账号操作按钮齐全",
                page.locator('#accounts-list [data-account-action="sync"]').count() == 2
                and page.locator('#accounts-list [data-account-action="logout"]').count() == 2
                and page.locator('#accounts-list [data-account-action="clear_shelf"]').count() == 2,
            )
            check(
                "账号操作按钮文案（刷新收藏/退出登录/清除缓存）",
                "刷新收藏" in accounts_text
                and "退出登录" in accounts_text
                and "清除缓存" in accounts_text,
            )
            check("账号页不含令牌字段", "access_token" not in accounts_text)

            # 管理员绑定
            page.click("#account-form-toggle")
            check(
                "绑定表单展开",
                page.is_visible("#account-form-wrap") and page.is_visible("#account-user-key"),
            )
            page.fill("#account-user-key", "aiocqhttp:88888")
            page.fill("#account-token", "fake-token-e2e")
            page.click("#account-bind")
            page.wait_for_function(
                "window.__lastAccountAction && window.__lastAccountAction.action === 'bind'"
            )
            action = page.evaluate("window.__lastAccountAction")
            check(
                "绑定提交 user_key/token",
                action.get("user_key") == "aiocqhttp:88888"
                and action.get("token") == "fake-token-e2e",
                str(action),
            )
            page.wait_for_function("document.getElementById('account-token').value === ''")
            check("绑定后清空令牌输入", page.input_value("#account-token") == "")
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('已绑定')"
            )
            page.wait_for_timeout(1000)
            check("绑定成功后表单自动收起", page.locator("#account-form-wrap.hidden").count() == 1)

            # 刷新收藏（无确认框，直接执行）
            page.locator("#accounts-list .account-card").first.locator(
                '[data-account-action="sync"]'
            ).click()
            page.wait_for_function(
                "window.__lastAccountAction && window.__lastAccountAction.action === 'sync'"
            )
            action = page.evaluate("window.__lastAccountAction")
            check("刷新提交 user_key", action.get("user_key") == "aiocqhttp:10001", str(action))
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('已从 Bangumi 刷新收藏')"
            )
            check("刷新收藏不弹确认框", page.locator("#confirm-modal.hidden").count() == 1)

            # 退出登录（自定义确认弹窗）
            page.locator("#accounts-list .account-card").first.locator(
                '[data-account-action="logout"]'
            ).click()
            page.wait_for_selector("#confirm-modal:not(.hidden)")
            check(
                "退出登录弹出自定义确认弹窗",
                page.text_content("#confirm-title") == "退出 Bangumi 登录"
                and "清除本地收藏缓存" in (page.text_content("#confirm-message") or ""),
                (page.text_content("#confirm-title") or "")
                + " / "
                + (page.text_content("#confirm-message") or ""),
            )
            check(
                "确认前尚未提交退出",
                page.evaluate("window.__lastAccountAction && window.__lastAccountAction.action")
                != "logout",
            )
            page.click("#confirm-ok")
            page.wait_for_function(
                "window.__lastAccountAction && window.__lastAccountAction.action === 'logout'"
            )
            action = page.evaluate("window.__lastAccountAction")
            check("退出提交 user_key", action.get("user_key") == "aiocqhttp:10001", str(action))
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('已退出')"
            )

            # 清除本地缓存（自定义确认弹窗）
            page.locator("#accounts-list .account-card").first.locator(
                '[data-account-action="clear_shelf"]'
            ).click()
            page.wait_for_selector("#confirm-modal:not(.hidden)")
            check(
                "清除缓存弹出自定义确认弹窗",
                page.text_content("#confirm-title") == "清除本地收藏缓存"
                and "不会删除 Bangumi 网站上的收藏"
                in (page.text_content("#confirm-message") or ""),
                (page.text_content("#confirm-title") or "")
                + " / "
                + (page.text_content("#confirm-message") or ""),
            )
            page.click("#confirm-ok")
            page.wait_for_function(
                "window.__lastAccountAction && window.__lastAccountAction.action === 'clear_shelf'"
            )
            check(
                "清除缓存提交 user_key",
                page.evaluate("window.__lastAccountAction").get("user_key") == "aiocqhttp:10001",
            )
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('已清除本地收藏缓存')"
            )
            check("自定义弹窗全程替代 window.confirm（无原生 dialog）", dialogs == [], str(dialogs))

            # 视觉层检查：渐变主按钮、玻璃卡片、侧栏
            check(
                "主按钮使用渐变",
                "linear-gradient"
                in (
                    page.evaluate(
                        "getComputedStyle(document.getElementById('check')).backgroundImage"
                    )
                    or ""
                ),
            )
            check(
                "卡片使用圆角与阴影",
                "0px"
                not in (
                    page.evaluate(
                        "getComputedStyle(document.querySelector('.stat-card')).borderRadius"
                    )
                    or "0px"
                ),
            )
            check("侧栏在桌面视口可见", page.is_visible(".sidebar") and page.is_visible(".nav"))
            check(
                "无横向滚动条",
                page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2"),
            )

            # ---------------------------------------------------------- 错误路径
            page.evaluate(
                "() => { window.AstrBotPluginView.apiGet = async () => { throw new Error('mock boom'); }; }"
            )
            page.click("#refresh")
            page.wait_for_function("document.getElementById('banner').classList.contains('error')")
            err_banner = page.text_content("#banner") or ""
            check(
                "加载失败显示错误横幅",
                "加载状态失败" in err_banner and "mock boom" in err_banner,
                err_banner,
            )
            check("无未捕获的页面 JS 错误", not page_errors, str(page_errors))
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
