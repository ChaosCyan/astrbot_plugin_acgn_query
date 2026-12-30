"""Local test harness for astrbot_plugin_acgn_query.

Runs WITHOUT AstrBot installed by stubbing `astrbot.api.logger`.

Usage:
    python tests/test_core.py            # offline parser tests only
    python tests/test_core.py --live     # also hit the real APIs
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
import types
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

# ---------------------------------------------------------------- stub astrbot
if "astrbot" not in sys.modules:
    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")

    class _Logger:
        def info(self, msg, *a, **k):
            print(f"[INFO] {msg}")

        def warning(self, msg, *a, **k):
            print(f"[WARN] {msg}")

        def error(self, msg, *a, **k):
            print(f"[ERROR] {msg}")

        def debug(self, msg, *a, **k):
            pass

    api.logger = _Logger()
    astrbot.api = api
    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api

from core import bangumi as bgm  # noqa: E402
from core import moegirl as moe  # noqa: E402
from core.http import HttpClient, HttpError, normalize_proxy  # noqa: E402

PASS = 0
FAIL = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  PASS  {label}")
    else:
        FAIL += 1
        print(f"  FAIL  {label}  {detail}")


# ---------------------------------------------------------------- offline tests
def test_normalize_proxy() -> None:
    print("\n[1] normalize_proxy")
    check("empty -> None", normalize_proxy("") is None)
    check("plain host gets http://", normalize_proxy("127.0.0.1:7890") == "http://127.0.0.1:7890")
    check("http kept", normalize_proxy("http://a:1") == "http://a:1")
    check("socks5h -> socks5", normalize_proxy("socks5h://a:1080") == "socks5://a:1080")
    check("socks4a -> socks4", normalize_proxy("socks4a://a:1080") == "socks4://a:1080")


def test_opensearch_parser() -> None:
    print("\n[2] opensearch parser")
    payload = [
        "御坂美琴",
        ["御坂美琴", "御坂美琴(蔚蓝档案)", "御坂美铃"],
        ["", "", ""],
        [
            "https://zh.moegirl.org.cn/A",
            "https://zh.moegirl.org.cn/B",
            "https://zh.moegirl.org.cn/C",
        ],
    ]
    results = moe.parse_opensearch(payload)
    check("count", len(results) == 3, str(len(results)))
    check("title", results[0]["title"] == "御坂美琴")
    check("url", results[2]["url"].endswith("/C"))
    check("bad input", moe.parse_opensearch({"x": 1}) == [])


def test_moegirl_is_anonymous_only() -> None:
    print("\n[3] moegirl 匿名只读（无登录逻辑）")
    client = moe.MoegirlClient(object())  # type: ignore[arg-type]
    for attr in (
        "username",
        "bot_password",
        "search_backend",
        "_ensure_login",
        "has_credentials",
        "auth_hint",
    ):
        check(f"已移除 {attr}", not hasattr(client, attr))
    check("不再定义 parse_search_payload", not hasattr(moe, "parse_search_payload"))
    check("不再定义 MoegirlAuthError", not hasattr(moe, "MoegirlAuthError"))


async def test_moegirl_search_is_opensearch_only() -> None:
    print("\n[3b] moegirl search 只走匿名 opensearch")

    class FakeHttp:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def get_json(self, url, **kwargs):
            self.calls.append(dict(kwargs.get("params") or {}))
            return ["御坂", ["御坂美琴", "御坂美铃"], ["", ""], ["u1", "u2"]]

    fake = FakeHttp()
    client = moe.MoegirlClient(fake)  # type: ignore[arg-type]
    results = await client.search("御坂")
    check("返回 list 而不是 tuple", isinstance(results, list) and len(results) == 2, str(results))
    check("只调用一次 API", len(fake.calls) == 1, str(len(fake.calls)))
    check("action 为 opensearch", fake.calls[0].get("action") == "opensearch", str(fake.calls[0]))
    check(
        "未调用登录/令牌类接口",
        all("lgname" not in c and c.get("meta") != "tokens" for c in fake.calls),
    )


def test_extract_parser_and_sections() -> None:
    print("\n[4] extracts parser + section split")
    v2 = {
        "query": {
            "pages": [
                {
                    "pageid": 9757,
                    "title": "御坂美琴",
                    "extract": "简介\n== 简介 ==\n内容A\n== 人物特点 ==\n内容B",
                }
            ]
        }
    }
    pages = moe.parse_extracts(v2)
    check("v2 count", len(pages) == 1)
    check("title", pages[0]["title"] == "御坂美琴")

    v1 = {"query": {"pages": {"9757": {"pageid": 9757, "title": "X", "extract": "Y"}}}}
    check("v1 count", len(moe.parse_extracts(v1)) == 1)

    sections = moe.split_sections("前言\n== 简介 ==\n内容A\n=== 子节 ===\n内容B")
    names = [name for name, _ in sections if name]
    check("section titles", names == ["简介", "子节"], str(names))
    check("no section fallback", moe.split_sections("纯文本") == [("", "纯文本")])


def test_bangumi_helpers() -> None:
    print("\n[5] bangumi helpers")
    check("type 动画", bgm.resolve_subject_type("动画") == 2)
    check("type anime", bgm.resolve_subject_type("anime") == 2)
    check("type 书籍", bgm.resolve_subject_type("书籍") == 1)
    check("type 游戏", bgm.resolve_subject_type("游戏") == 4)
    check("type 音乐", bgm.resolve_subject_type("音乐") == 3)
    check("type 三次元", bgm.resolve_subject_type("三次元") == 5)
    check("type 全部", bgm.resolve_subject_type("全部") is None)
    check("type numeric", bgm.resolve_subject_type("4") == 4)
    check("type bogus", bgm.resolve_subject_type("不存在") is None)
    check("sort alias", bgm.resolve_sort("热度") == "heat")
    check("sort default", bgm.resolve_sort("xxx") == "match")


def test_bangumi_formatters() -> None:
    print("\n[6] bangumi formatters")
    client = bgm.BangumiClient(HttpClient(), search_limit=3, summary_max_chars=50)

    subject = {
        "id": 10380,
        "name": "STEINS;GATE",
        "name_cn": "命运石之门",
        "type": 2,
        "date": "2011-04-06",
        "platform": "TV",
        "summary": "x" * 200,
        "rating": {"score": 9.1, "total": 12345, "rank": 3},
        "tags": [{"name": "科幻"}, {"name": "中二病"}],
        "images": {"large": "https://example.com/a.jpg"},
        "eps": 24,
        "collection": {"wish": 1, "completed": 100},
    }
    brief = client._brief_subject(subject, full=True)
    check("name_cn", brief["name_cn"] == "命运石之门")
    check("type name", brief["type"] == "动画")
    check("rating", "9.1 分" in brief["rating"], brief["rating"])
    check("rank", brief["rank"] == "排名 #3")
    check("tags joined", brief["tags"] == "科幻、中二病")
    check("summary truncated", len(brief["summary"]) < 200 and "截断" in brief["summary"])
    check("url", brief["url"] == "https://bgm.tv/subject/10380")
    check("collection", "看过 100" in brief["collection"], brief["collection"])

    search_text = bgm.format_search_results([brief], "命运石之门")
    check("search text has title", "命运石之门" in search_text)
    check("search text has id", "[ID 10380]" in search_text)

    detail = {
        "subject": brief,
        "episodes": [
            {
                "sort": 1,
                "name": "始与终的序章",
                "name_jp": "x",
                "airdate": "2011-04-05",
                "duration": "00:23:40",
            }
        ],
        "characters": [{"id": 1, "name": "冈部伦太郎", "relation": "主角", "actors": ["宫野真守"]}],
        "persons": [{"id": 2, "name": "花田十辉", "relation": "脚本"}],
    }
    detail_text = bgm.format_subject_detail(detail)
    check("detail title", "《命运石之门》" in detail_text)
    check("detail episode", "第1话" in detail_text)
    check("detail cv", "CV：宫野真守" in detail_text)
    check("detail person", "花田十辉" in detail_text)

    cal = bgm.format_calendar(
        [
            {
                "weekday_id": 3,
                "weekday": "星期三",
                "items": [{"id": 1, "name": "某番", "air_date": "2026-10-08", "rating": "8.0 分"}],
            }
        ],
        "星期三",
    )
    check("calendar filter hit", "某番" in cal)
    cal2 = bgm.format_calendar(
        [
            {
                "weekday_id": 3,
                "weekday": "星期三",
                "items": [{"id": 1, "name": "某番", "air_date": "", "rating": ""}],
            }
        ],
        "星期五",
    )
    check("calendar filter miss", "没有找到" in cal2, cal2)


async def test_person_subjects() -> None:
    print("\n[8] Bangumi 人物参与作品 / 角色登场作品")

    class FakeHttp:
        def __init__(self):
            self.calls = []

        async def get_json(self, url, **kwargs):
            self.calls.append((url, kwargs.get("params")))
            if url.endswith("/persons/200/subjects"):
                return [
                    {
                        "id": 3621,
                        "name": "鎧伝サムライトルーパー",
                        "name_cn": "魔神坛斗士",
                        "type": 2,
                        "staff": "补间动画",
                        "image": "https://example.com/a.jpg",
                    },
                    {"id": 1, "name": "X", "name_cn": "", "type": 4, "staff": "脚本"},
                ]
            if url.endswith("/characters/12392/subjects"):
                return [
                    {
                        "id": 3154,
                        "name": "STEINS;GATE",
                        "name_cn": "命运石之门",
                        "type": 4,
                        "staff": "主角",
                    }
                ]
            return []

    fake = FakeHttp()
    client = bgm.BangumiClient(fake, retry_times=0)
    people = await client.get_person_subjects(200, limit=2)
    check("人物作品数量", len(people) == 2, str(people))
    check("作品中文名优先", people[0]["name"] == "魔神坛斗士", people[0]["name"])
    check("保留原名", people[0]["original"] == "鎧伝サムライトルーパー")
    check("类型映射为中文", people[0]["type"] == "动画", people[0]["type"])
    check("staff 关系保留", people[0]["staff"] == "补间动画", people[0]["staff"])
    check("英文名回退", people[1]["name"] == "X", people[1]["name"])
    check(
        "请求路径与参数",
        fake.calls[0][0].endswith("/v0/persons/200/subjects")
        and fake.calls[0][1] == {"limit": 2, "offset": 0},
        str(fake.calls),
    )
    chars = await client.get_character_subjects(12392, limit=5)
    check("角色登场作品", len(chars) == 1 and chars[0]["staff"] == "主角", str(chars))
    check(
        "角色请求路径",
        fake.calls[1][0].endswith("/v0/characters/12392/subjects")
        and fake.calls[1][1] == {"limit": 5, "offset": 0},
        str(fake.calls),
    )
    small_client = bgm.BangumiClient(FakeHttp(), retry_times=0)
    small = await small_client.get_person_subjects(200, limit=1)
    check("API 多返回时仍按 limit 截断", len(small) == 1, str(len(small)))
    text = bgm.format_person_subjects(people, name="佐藤卓哉", kind="person")
    check("人物作品文本标题", "人物参与作品：佐藤卓哉" in text, text[:80])
    check("人物作品文本条目", "《魔神坛斗士》" in text and "补间动画" in text and "ID 3621" in text)
    text2 = bgm.format_person_subjects(chars, name="冈部伦太郎", kind="character")
    check("角色作品文本标题", "角色登场作品：冈部伦太郎" in text2, text2[:80])
    check("空作品文本", "暂无作品记录" in bgm.format_person_subjects([], name="某人"))


def test_empty_results() -> None:
    print("\n[7] empty result messages")
    check("moegirl empty", "没有找到" in moe.format_search_results([], "xx"))
    check("bangumi empty", "没有找到" in bgm.format_search_results([], "xx"))
    check("episodes empty", "暂无剧集" in bgm.format_episodes({"name_cn": "X"}, []))
    check("characters empty", "暂无角色" in bgm.format_characters({"name_cn": "X"}, []))


# ---------------------------------------------------------------- live tests
async def test_live_bangumi() -> None:
    print("\n[L1] live: bangumi search + detail")
    http = HttpClient(timeout=20, cache_ttl=0)
    client = bgm.BangumiClient(http, search_limit=3)
    try:
        results = await client.search("命运石之门", subject_type="动画")
        check("search returned rows", len(results) > 0, str(len(results)))
        if results:
            text = bgm.format_search_results(results, "命运石之门")
            check("formatted search non-empty", len(text) > 30)
            subject_id = int(results[0]["id"])
            detail = await client.get_subject_detailed(subject_id)
            detail_text = bgm.format_subject_detail(detail)
            check("detail text", len(detail_text) > 50)
            check("episodes fetched", len(detail.get("episodes") or []) > 0)
            check("characters fetched", len(detail.get("characters") or []) > 0)
            print("    sample:", detail_text.splitlines()[0][:60])
    except HttpError as exc:
        print(f"  SKIP  network unavailable: {exc}")
    finally:
        await http.close()


async def test_live_moegirl() -> None:
    print("\n[L2] live: moegirl opensearch + extracts")
    http = HttpClient(timeout=20, cache_ttl=0)
    client = moe.MoegirlClient(http, search_limit=3)
    try:
        results = await client.search("御坂美琴")
        check("search returns list", isinstance(results, list), str(type(results)))
        check("search rows", len(results) > 0, str(len(results)))
        check("formatted", "御坂美琴" in moe.format_search_results(results, "御坂美琴"))

        page = await client.get_page("御坂美琴", intro_only=True, max_chars=300)
        check("page title", page["title"] == "御坂美琴", page["title"])
        check("page content", len(page["content"]) > 20)
        check("page url", page["url"].startswith("http"))
        print("    sample:", page["content"][:60].replace("\n", " "))

        full = await client.get_page("御坂美琴", max_chars=8000)
        check("full length > intro", full["full_length"] >= page["full_length"])
        check("sections parsed", len(full["sections"]) > 0, str(full["sections"][:5]))

        section_page = await client.get_page("御坂美琴", section="人物特点", max_chars=500)
        check(
            "section matched",
            section_page["matched_section"] == "人物特点",
            section_page["matched_section"],
        )
    except HttpError as exc:
        print(f"  SKIP  network unavailable: {exc}")
    finally:
        await http.close()


async def test_live_missing_page() -> None:
    print("\n[L3] live: moegirl missing page raises")
    http = HttpClient(timeout=20, cache_ttl=0)
    client = moe.MoegirlClient(http)
    try:
        try:
            await client.get_page("这个条目一定不存在_zzz_12345")
            check("missing page raises", False, "no exception")
        except HttpError:
            check("missing page raises", True)
    finally:
        await http.close()


async def test_http_429_and_throttle() -> None:
    print("\n[9] HTTP 429 退避与按 host 限速")
    from aiohttp import web

    hits: list[float] = []

    async def handler(request):
        hits.append(time.monotonic())
        if request.path == "/limited":
            return web.Response(status=429, headers={"Retry-After": "0.1"}, text="slow down")
        if len(hits) == 1:
            return web.Response(status=429, headers={"Retry-After": "0.1"}, text="slow down")
        return web.json_response({"ok": True})

    app = web.Application()
    app.router.add_get("/x", handler)
    app.router.add_get("/limited", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    http = HttpClient(timeout=5, min_interval=0.15, max_429_retries=2)
    try:
        data = await http.get_json(f"{base}/x")
        check("429 后自动重试成功", data == {"ok": True}, str(data))
        check("429 正好重试一次", len(hits) == 2, str(len(hits)))
        if len(hits) >= 2:
            check(
                "429 遵循 Retry-After（至少 0.5s）",
                hits[1] - hits[0] >= 0.45,
                f"{hits[1] - hits[0]:.2f}s",
            )
        # 限速：同 host 并发两次请求也应至少间隔 min_interval
        started = time.monotonic()
        await asyncio.gather(http.get_json(f"{base}/x?n=1"), http.get_json(f"{base}/x?n=2"))
        elapsed = time.monotonic() - started
        check("同 host 请求按 min_interval 串行", elapsed >= 0.12, f"{elapsed:.2f}s")
    finally:
        await http.close()

    http2 = HttpClient(timeout=5, min_interval=0.01, max_429_retries=1)
    try:
        try:
            await http2.get_json(f"{base}/limited")
            check("持续 429 最终抛错", False, "no error")
        except HttpError as exc:
            check("持续 429 最终抛 HttpError", exc.status == 429, str(exc))
    finally:
        await http2.close()
        await runner.cleanup()


async def test_http_runtime_config() -> None:
    print("\n[10] HTTP 配置热更新（timeout / User-Agent 请求级生效）")
    from aiohttp import web

    agents: list[str] = []

    async def ua_handler(request):
        agents.append(request.headers.get("User-Agent", ""))
        return web.json_response({"ok": True})

    app = web.Application()
    app.router.add_get("/ua", ua_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    http = HttpClient(
        timeout=5,
        user_agent="AstrBot-Test-UA-1",
        min_interval=0.01,
        cache_ttl=0,
    )
    try:
        await http.get_json(f"{base}/ua")
        http.update_runtime(user_agent="AstrBot-Test-UA-2", timeout=7)
        await http.get_json(f"{base}/ua")
        check(
            "User-Agent 热更新对后续请求即时生效",
            agents == ["AstrBot-Test-UA-1", "AstrBot-Test-UA-2"],
            str(agents),
        )

        # 用伪 session 检查每次 request 都带上当前 timeout（session 本身的超时是创建时固定的）。
        class _FakeResponse:
            status = 200
            headers = {"Content-Type": "application/json"}

            async def read(self):
                return b'{"ok": true}'

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

        captured: list[dict] = []

        class _FakeSession:
            def request(self, **kwargs):
                captured.append(kwargs)
                return _FakeResponse()

        fake_http = HttpClient(timeout=5, min_interval=0, cache_ttl=0)
        fake_session = _FakeSession()

        async def _get_fake_session():
            return fake_session

        fake_http._get_session = _get_fake_session  # type: ignore[method-assign]
        try:
            await fake_http.get_json("http://example.invalid/first")
            check(
                "首次请求使用初始 timeout=5",
                captured
                and captured[-1].get("timeout") is not None
                and captured[-1]["timeout"].total == 5,
                str(captured[-1].get("timeout") if captured else None),
            )
            fake_http.update_runtime(timeout=9, user_agent="AstrBot-Test-UA-3")
            await fake_http.get_json("http://example.invalid/second")
            last = captured[-1] if captured else {}
            check(
                "timeout 热更新为 9 后请求级 timeout 立即生效",
                last.get("timeout") is not None and last["timeout"].total == 9,
                str(last.get("timeout")),
            )
            check(
                "请求级带最新 User-Agent",
                (last.get("headers") or {}).get("User-Agent") == "AstrBot-Test-UA-3",
                str(last.get("headers")),
            )
        finally:
            await fake_http.close()
    finally:
        await http.close()
        await runner.cleanup()


async def test_bangumi_retry_policy() -> None:
    print("\n[11] Bangumi 重试策略（429 不再放大 / 5xx 才重试换基址）")

    class _FakeHttp:
        def __init__(self, status: int) -> None:
            self.status = status
            self.calls = 0

        async def get_json(self, url, **kwargs):
            self.calls += 1
            raise HttpError(f"HTTP {self.status}", status=self.status)

    fake_429 = _FakeHttp(429)
    client_429 = bgm.BangumiClient(
        fake_429,
        fallback_api_base="https://fallback.invalid",
        retry_times=2,
        retry_delay=0,
    )
    try:
        await client_429._request("GET", "/v0/subjects/1")
        check("429 直接抛出", False, "no error")
    except HttpError as exc:
        check("429 保留状态码", exc.status == 429, str(exc))
    check(
        "429 不在 BangumiClient 层重试/切备用地址（HttpClient 已处理）",
        fake_429.calls == 1,
        f"calls={fake_429.calls}",
    )

    fake_500 = _FakeHttp(500)
    client_500 = bgm.BangumiClient(
        fake_500,
        fallback_api_base="https://fallback.invalid",
        retry_times=1,
        retry_delay=0,
    )
    try:
        await client_500._request("GET", "/v0/subjects/1")
        check("500 最终抛出", False, "no error")
    except HttpError as exc:
        check("500 保留状态码", exc.status == 500, str(exc))
    check(
        "500 仍按 retry_times × 主/备地址重试",
        fake_500.calls == 4,
        f"calls={fake_500.calls}",
    )


async def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: core tests")
    print("=" * 60)

    test_normalize_proxy()
    test_opensearch_parser()
    test_moegirl_is_anonymous_only()
    await test_moegirl_search_is_opensearch_only()
    test_extract_parser_and_sections()
    test_bangumi_helpers()
    test_bangumi_formatters()
    await test_person_subjects()
    await test_http_429_and_throttle()
    await test_http_runtime_config()
    await test_bangumi_retry_policy()
    test_empty_results()

    if "--live" in sys.argv:
        await test_live_bangumi()
        await test_live_moegirl()
        await test_live_missing_page()

    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
