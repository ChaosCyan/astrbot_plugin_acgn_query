"""Dashboard 插件页面浏览器 E2E 测试（Playwright + Chromium）。

用本地静态服务器托管 views/dashboard，并注入 mock 的 window.AstrBotPluginView 桥接，
验证面板真实浏览器行为：首屏状态、数据源、工具列表、连通性探测、错误提示。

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
            "detail": "重试 2 次，Access Token 已配置",
        },
        {"id": "moegirl", "name": "萌娘百科", "enabled": True, "detail": "匿名只读 · 标题前缀匹配"},
    ],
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
    "links": {"moegirl": "https://zh.moegirl.org.cn/", "bangumi": "https://bgm.tv/"},
}

MOCK_CHECK = {
    "results": {
        "bangumi": {"ok": True, "ms": 123, "message": "搜索成功，返回 1 条"},
        "moegirl": {"ok": False, "ms": 45, "message": "HTTP 429（触发限流）"},
    }
}


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args, **kwargs):  # noqa: D102
        pass


def start_server():
    handler = functools.partial(QuietHandler, directory=str(DASH_DIR))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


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
            page = browser.new_page(viewport={"width": 1100, "height": 1000})
            page_errors: list[str] = []
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            # 在页面脚本执行前注入 mock 桥接
            page.add_init_script(
                "window.__calls = [];"
                f"window.__mockStatus = {json.dumps(MOCK_STATUS, ensure_ascii=False)};"
                f"window.__mockCheck = {json.dumps(MOCK_CHECK, ensure_ascii=False)};"
                "window.AstrBotPluginView = {"
                "  ready: async () => true,"
                "  apiGet: async (path) => { window.__calls.push(['GET', path]); return window.__mockStatus; },"
                "  apiPost: async (path, body) => { window.__calls.push(['POST', path, body]); return window.__mockCheck; },"
                "};"
            )
            page.goto(base_url + "/index.html", wait_until="networkidle")
            page.wait_for_function(
                "document.getElementById('version').textContent === " + json.dumps("v" + VERSION)
            )

            check("页面标题", "冻鳗糕手" in page.title(), page.title())
            check("首屏插件名", page.text_content("#plugin-name") == "我是冻鳗糕手")
            check(
                "首屏版本号",
                page.text_content("#version") == f"v{VERSION}",
                page.text_content("#version"),
            )
            check(
                "AstrBot 版本徽标",
                page.is_visible("#astrbot-version")
                and "4.30.5" in (page.text_content("#astrbot-version") or ""),
            )
            check("数据源渲染 2 个", page.locator(".source").count() == 2)
            check(
                "数据源名称",
                page.locator(".source-name").all_text_contents() == ["Bangumi", "萌娘百科"],
                str(page.locator(".source-name").all_text_contents()),
            )
            check("启用状态圆点", page.locator(".source .dot.ok").count() == 2)
            check("工具 chip 数量 9", page.locator("#tools .chip").count() == 9)
            check("工具计数", "9 个已注册" in (page.text_content("#tool-count") or ""))
            config_text = page.text_content("#config") or ""
            check(
                "配置区渲染代理/超时",
                "http://127.0.0.1:7890" in config_text and "15 秒" in config_text,
                config_text,
            )
            check("会话区活跃会话 3", "3" in (page.text_content("#session") or ""))
            check(
                "链接写入",
                page.get_attribute("#link-moegirl", "href") == "https://zh.moegirl.org.cn/",
            )
            check("初始无错误横幅", page.locator("#banner.hidden").count() == 1)

            # 点击“测试连通性”：一个成功一个失败，检查结果行与提示
            page.click("#check")
            page.wait_for_function(
                "document.getElementById('banner').textContent.includes('连通性检测完成')"
            )
            banner = page.text_content("#banner") or ""
            check("探测结果横幅", "成功 1 个数据源" in banner, banner)
            check(
                "成功/失败结果各 1",
                page.locator(".source-result.ok").count() == 1
                and page.locator(".source-result.bad").count() == 1,
            )
            check("探测消息内容", "HTTP 429" in (page.text_content("#sources") or ""))
            check(
                "按钮恢复可用",
                page.is_enabled("#check") and page.text_content("#check") == "测试连通性",
            )
            calls = page.evaluate("window.__calls")
            check(
                "调用 GET status",
                any(c[0] == "GET" and c[1] == "status" for c in calls),
                str(calls),
            )
            check(
                "调用 POST check",
                any(c[0] == "POST" and c[1] == "check" for c in calls),
                str(calls),
            )

            # 错误路径：apiGet 抛错时显示红色错误横幅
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
