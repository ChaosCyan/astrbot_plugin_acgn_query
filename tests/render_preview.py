"""卡片视觉预览工具（开发用）。

用真实数据生成 4 种卡片的 HTML，并用 Playwright 截图，便于检查排版效果。

用法：
    python tests/render_preview.py --proxy http://127.0.0.1:7890
    # 输出到 tests/_preview/*.png 与 *.html

依赖：aiohttp、jinja2、playwright（含 chromium）。
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import os
import sys
import types
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

if "astrbot" not in sys.modules:
    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")

    class _Logger:
        def info(self, msg, *a, **k):
            print(f"  [INFO] {msg}")

        def warning(self, msg, *a, **k):
            print(f"  [WARN] {msg}")

        def error(self, msg, *a, **k):
            print(f"  [ERROR] {msg}")

        def debug(self, msg, *a, **k):
            pass

    api.logger = _Logger()
    astrbot.api = api
    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api

import jinja2  # noqa: E402

from core import bangumi as bgm  # noqa: E402
from core import cards as card_data  # noqa: E402
from core import moegirl as moe  # noqa: E402
from core import render as render_mod  # noqa: E402
from core.http import HttpClient  # noqa: E402

OUT_DIR = Path(os.environ.get("ACGN_PREVIEW_DIR") or (Path(__file__).resolve().parent / "_preview"))
TEMPLATE_DIR = PLUGIN_ROOT / "templates"


def build_html(kind: str, card: dict) -> str:
    """本地用 Jinja2 渲染模板（autoescape=False，文本已在 cards 层转义）。"""
    tmpl_path = TEMPLATE_DIR / render_mod.TEMPLATE_FILES[kind]
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)), autoescape=False)
    template = env.get_template(tmpl_path.name)
    return template.render(card=card)


async def make_uri(http: HttpClient, url: str, encoder) -> str:
    """复用插件的图片编码逻辑（缩放 + 转 JPEG + base64），保证预览与线上一致。"""
    if not url:
        return ""
    try:
        data = await http.get_bytes(url)
    except Exception as exc:  # noqa: BLE001
        print(f"  [WARN] 配图下载失败 {url}: {exc}")
        return ""
    return encoder(data)


async def collect(proxy: str) -> dict[str, dict]:
    http = HttpClient(proxy=proxy, timeout=30, cache_ttl=0)
    bgm_client = bgm.BangumiClient(http, search_limit=5)
    moe_client = moe.MoegirlClient(http, extract_max_chars=1200)
    renderer = render_mod.CardRenderer(None, http, str(TEMPLATE_DIR))
    cards: dict[str, dict] = {}
    try:
        print("[1] Bangumi subject card")
        results = await bgm_client.search("命运石之门", subject_type="动画")
        if results:
            data = await bgm_client.get_subject_detailed(int(results[0]["id"]))
            cover = await make_uri(
                http, (data.get("subject") or {}).get("image") or "", renderer._encode
            )
            cards["subject"] = card_data.subject_card(data, cover=cover)
            print(f"    {cards['subject']['title']} | cover={'yes' if cover else 'no'}")

        print("[2] Moegirl card")
        page = await moe_client.get_page_resolved("一方通行", max_chars=1200)
        cover2 = await make_uri(http, page.get("image") or "", renderer._encode)
        facts = await moe_client.get_wiki_facts(str(page.get("title") or "一方通行"))
        cards["moegirl"] = card_data.moegirl_card(page, cover=cover2, facts=facts)
        print(
            f"    {cards['moegirl']['title']} | cover={'yes' if cover2 else 'no'} | "
            f"facts={len(cards['moegirl']['facts'])} extra={len(cards['moegirl']['extra_facts'])}"
        )

        print("[3] Options card")
        if results:
            items = [
                {
                    "title": r.get("name_cn") or r.get("name"),
                    "subtitle": " ｜ ".join(
                        x for x in [r.get("type"), r.get("date"), r.get("rating")] if x
                    ),
                }
                for r in results
            ]
            covers = {}
            for index, raw in enumerate(results[:4], start=1):
                uri = await make_uri(
                    http, raw.get("image") or "", lambda d: renderer._encode(d, max_width=260)
                )
                if uri:
                    covers[index] = uri
            cards["options"] = card_data.options_card(
                items, keyword="命运石之门", source="Bangumi", covers=covers, max_items=6
            )
            print(f"    {cards['options']['count']} options, {len(covers)} thumbs")

        print("[4] List card (episodes)")
        if results:
            subject = await bgm_client.get_subject(int(results[0]["id"]))
            episodes = await bgm_client.get_episodes(int(results[0]["id"]), limit=10)
            rows = []
            for ep in episodes:
                no = ep.get("sort")
                left = f"第{int(no)}话" if isinstance(no, (int, float)) else "特别篇"
                rows.append(
                    {"left": left, "main": ep.get("name") or "", "right": ep.get("airdate") or ""}
                )
            cards["list"] = card_data.list_card(
                kind="剧集表",
                title=f"《{subject.get('name_cn') or subject.get('name')}》",
                subtitle=f"共 {len(episodes)} 集",
                rows=rows,
                url=subject.get("url") or "",
            )
            print(f"    {len(rows)} rows")
    finally:
        await http.close()
    return cards


async def screenshot(html_path: Path, png_path: Path, chrome: str = "", width: int = 820) -> bool:
    """用 Playwright 截图（宽度 760，整页）。"""
    try:
        from playwright.async_api import async_playwright
    except Exception as exc:  # noqa: BLE001
        print(f"  [SKIP] 未安装 playwright: {exc}")
        return False

    launch_kwargs: dict = {}
    if chrome and Path(chrome).exists():
        launch_kwargs["executable_path"] = chrome

    async with async_playwright() as p:
        try:
            browser = await p.chromium.launch(**launch_kwargs)
        except Exception as exc:  # noqa: BLE001
            print(
                f"  [SKIP] 无法启动 chromium（可运行 playwright install chromium）: {str(exc)[:120]}"
            )
            return False
        try:
            # 模拟 T2I 服务：viewport_width=820（与模板 meta 一致）、高度很小 + full_page
            page = await browser.new_page(
                viewport={"width": width, "height": 200}, device_scale_factor=2
            )
            await page.goto(html_path.as_uri())
            await page.wait_for_timeout(300)
            await page.screenshot(path=str(png_path), full_page=True)
            return True
        finally:
            await browser.close()


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--proxy", default="")
    parser.add_argument("--no-screenshot", action="store_true")
    parser.add_argument("--viewport-width", type=int, default=820, help="模拟 T2I 视口宽度")
    parser.add_argument(
        "--chrome",
        default=os.environ.get("ACGN_CHROME", ""),
        help="可执行文件路径（默认用 Playwright 自带版本）",
    )
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("=" * 60)
    print("卡片视觉预览 | proxy =", args.proxy or "(直连)")
    print("=" * 60)

    cards = await collect(args.proxy)
    if not cards:
        print("没有采集到数据，退出")
        return 1

    ok = 0
    for kind, card in cards.items():
        html = build_html(kind, card)
        html_path = OUT_DIR / f"card_{kind}.html"
        html_path.write_text(html, encoding="utf-8")
        print(f"\n[{kind}] HTML: {html_path}  ({len(html)} chars)")
        if args.no_screenshot:
            ok += 1
            continue
        png_path = OUT_DIR / f"card_{kind}.png"
        if await screenshot(html_path, png_path, args.chrome, args.viewport_width):
            size = png_path.stat().st_size
            print(f"[{kind}] PNG : {png_path}  ({size // 1024} KB)")
            ok += 1

    print(f"\n完成：{ok}/{len(cards)} 张卡片")
    return 0 if ok == len(cards) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
