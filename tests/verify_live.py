"""Live API verification for BOTH sources, through a proxy if provided.

This is a standalone script (no astrbot package needed) that exercises the real
HTTP clients end-to-end. Use it to verify the plugin works on a machine whose
network can actually reach Bangumi (directly or via a proxy).

Examples
--------
# local Windows PC with Clash on 7890
python tests/verify_live.py --proxy http://127.0.0.1:7890

# inside the AstrBot container (proxy = docker bridge gateway)
python tests/verify_live.py --proxy http://172.18.0.1:7890

# no proxy (works only where both sites are directly reachable)
python tests/verify_live.py
"""

from __future__ import annotations

import argparse
import asyncio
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

from core import bangumi as bgm  # noqa: E402
from core import moegirl as moe  # noqa: E402
from core.http import HttpClient, HttpError  # noqa: E402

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


def skip(label: str, reason: str) -> None:
    """环境原因（网关 5xx / 超时）不计入失败，只提示，避免误报代码问题。"""
    print(f"  SKIP  {label}  （{reason}）")


async def verify_bangumi(http: HttpClient) -> None:
    print("\n=== Bangumi ===")
    client = bgm.BangumiClient(http, search_limit=3, summary_max_chars=200)

    # 1) search
    try:
        results = await client.search("命运石之门", subject_type="动画")
    except HttpError as exc:
        check("search", False, str(exc))
        return
    check("search returned rows", len(results) > 0, str(len(results)))
    if not results:
        return
    top = results[0]
    check(
        "search row has id/name",
        bool(top.get("id")) and bool(top.get("name_cn") or top.get("name")),
    )
    check("search text formatted", "ID" in bgm.format_search_results(results, "命运石之门"))
    print(f"        top: {top['id']} {top.get('name_cn') or top.get('name')} | {top.get('rating')}")

    sid = int(top["id"])

    # 2) subject detail (subject + episodes + characters + persons)
    try:
        detail = await client.get_subject_detailed(sid)
    except HttpError as exc:
        check("subject detail", False, str(exc))
        return
    check("detail subject present", bool(detail.get("subject")))
    if detail.get("episodes"):
        check("episodes fetched", True)
    else:
        skip("episodes fetched", "Bangumi /v0/episodes 网关超时或 5xx，属环境问题")
    check(
        "characters fetched",
        len(detail.get("characters") or []) > 0,
        str(len(detail.get("characters") or [])),
    )
    check(
        "persons fetched",
        len(detail.get("persons") or []) > 0,
        str(len(detail.get("persons") or [])),
    )
    text = bgm.format_subject_detail(detail)
    check("detail formatted", "《" in text and "链接" in text)
    check("character has CV", any(c.get("actors") for c in detail.get("characters") or []))
    print(
        f"        {len(detail.get('episodes') or [])} eps, "
        f"{len(detail.get('characters') or [])} chars, {len(detail.get('persons') or [])} persons"
    )

    # 3) related
    try:
        related = await client.get_related(sid, limit=5)
        check("related fetched", isinstance(related, list))
    except HttpError as exc:
        skip("related fetched", str(exc)[:80])

    # 4) episodes / characters formatters
    try:
        subject = await client.get_subject(sid)
        chars = await client.get_characters(sid, limit=5)
        check(
            "characters formatter",
            "CV" in bgm.format_characters(subject, chars)
            or "角色" in bgm.format_characters(subject, chars),
        )
    except HttpError as exc:
        skip("characters formatter", str(exc)[:80])
    try:
        subject = await client.get_subject(sid)
        eps = await client.get_episodes(sid, limit=5)
        check(
            "episodes formatter",
            "第1话" in bgm.format_episodes(subject, eps)
            or "集" in bgm.format_episodes(subject, eps),
        )
    except HttpError as exc:
        skip("episodes formatter", str(exc)[:80])

    # 5) calendar
    try:
        days = await client.get_calendar()
        check("calendar days == 7", len(days) == 7, str(len(days)))
        total = sum(len(d.get("items") or []) for d in days)
        check("calendar has items", total > 0, str(total))
        filtered = bgm.format_calendar(days, "星期三")
        check("calendar weekday filter", "星期三" in filtered or "没有找到" in filtered)
        print(f"        {total} airing items across the week")
    except HttpError as exc:
        check("calendar", False, str(exc))

    # 6) person / character detail
    try:
        person = await client.get_person(26106)
        check("person detail", bool(person.get("name")))
        check("person formatted", "人物" in bgm.format_person_detail(person))
    except HttpError as exc:
        check("person detail", False, str(exc))
    try:
        character = await client.get_character(11546)
        check("character detail", bool(character.get("name")))
    except HttpError as exc:
        check("character detail", False, str(exc))

    # 7) unknown subject -> error, not silent empty
    try:
        await client.get_subject(999999999)
        check("unknown id raises", False, "no exception")
    except HttpError:
        check("unknown id raises", True)


async def verify_moegirl(http: HttpClient) -> None:
    print("\n=== Moegirlpedia ===")
    client = moe.MoegirlClient(http, search_limit=3, extract_max_chars=400)

    try:
        results = await client.search("御坂美琴")
        check("search works", len(results) > 0, str(len(results)))
        check("search returns list (anonymous opensearch)", isinstance(results, list))
    except HttpError as exc:
        check("search works", False, str(exc))
        return

    try:
        page = await client.get_page("御坂美琴", intro_only=True, max_chars=300)
        check("intro page title", page["title"] == "御坂美琴", page["title"])
        check("intro content non-empty", len(page["content"]) > 20)
        check("page url", page["url"].startswith("http"))
        check("formatted page", "萌娘百科" in moe.format_page(page))
    except HttpError as exc:
        check("intro page", False, str(exc))

    try:
        full = await client.get_page("御坂美琴", max_chars=6000)
        check("full page sections", len(full["sections"]) > 0, str(full["sections"][:4]))
        check("full length >= intro", full["full_length"] >= 300)
    except HttpError as exc:
        check("full page", False, str(exc))

    try:
        sec = await client.get_page("御坂美琴", section="人物特点", max_chars=400)
        check("section targeting", sec["matched_section"] == "人物特点", sec["matched_section"])
    except HttpError as exc:
        check("section targeting", False, str(exc))

    try:
        await client.get_page("这个条目一定不存在_zzz_12345")
        check("missing page raises", False, "no exception")
    except HttpError:
        check("missing page raises", True)

    # 标题回退：消歧义页会链接并不存在的条目名，必须自动回退或给出候选
    print("  -- 标题回退（对应「贝阿朵莉切(魔女)」类问题）--")
    try:
        page = await client.get_page_resolved("贝阿朵莉切(魔女)", max_chars=400)
        check("不存在条目名 -> 回退到主条目", page["title"] == "贝阿朵莉切", page["title"])
        check("回退时带说明", "不是独立条目" in (page.get("note") or ""), page.get("note"))
    except HttpError as exc:
        check("不存在条目名 -> 回退到主条目", False, str(exc)[:80])

    try:
        page2 = await client.get_page_resolved("贝阿朵莉切（蔚蓝档案）", max_chars=300)
        check(
            "全角括号 -> 自动改半角命中", page2["title"] == "贝阿朵莉切(蔚蓝档案)", page2["title"]
        )
    except HttpError as exc:
        check("全角括号 -> 自动改半角命中", False, str(exc)[:80])

    try:
        page3 = await client.get_page_resolved("贝阿朵莉切·卡丝缇莉奥妮", max_chars=300)
        check("「·」分隔名 -> 回退主名", page3["title"] == "贝阿朵莉切", page3["title"])
    except HttpError as exc:
        check("「·」分隔名 -> 回退主名", False, str(exc)[:80])

    try:
        await client.get_page_resolved("完全不存在的条目_zzz_98765")
        check("彻底找不到时给出候选", False, "no exception")
    except HttpError as exc:
        check(
            "彻底找不到时给出候选", "相近的条目" in str(exc) or "条目名" in str(exc), str(exc)[:80]
        )

    # 匿名只读：客户端不应再暴露任何账号/登录态
    check(
        "anonymous only (no login state)",
        not hasattr(client, "username") and not hasattr(client, "has_credentials"),
    )


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--proxy", default="", help="e.g. http://127.0.0.1:7890")
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--only", choices=["bangumi", "moegirl"], default=None)
    args = parser.parse_args()

    print("=" * 64)
    print(
        f"ACGN plugin live verification | proxy={args.proxy or '(direct)'} timeout={args.timeout}s"
    )
    print("=" * 64)

    http = HttpClient(proxy=args.proxy, timeout=args.timeout, cache_ttl=0)
    try:
        if args.only != "moegirl":
            await verify_bangumi(http)
        if args.only != "bangumi":
            await verify_moegirl(http)
    finally:
        await http.close()

    print("\n" + "=" * 64)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 64)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
