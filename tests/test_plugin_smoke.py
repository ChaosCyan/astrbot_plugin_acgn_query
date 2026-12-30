"""Plugin smoke test: instantiate the plugin and exercise its commands.

Uses the stubs from test_tools_contract (imported first) so that main.py can be
imported without a real AstrBot installation. Verifies that:
  * the entrypoint class instantiates with an AstrBotConfig
  * configuration is parsed and clients/tools are wired up
  * build_tools is registered through context.add_llm_tools
  * command coroutines exist and _apply_config() is re-entrant (hot reload)
  * /acgn status renders without raising

Usage:
    python tests/test_plugin_smoke.py
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import io
import sys
import types
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# reuse the astrbot stubs + path setup from the contract test
import test_tools_contract as base  # noqa: E402

PACKAGE = base.PACKAGE
PARENT = base.PARENT
PLUGIN_ROOT = Path(__file__).resolve().parent.parent

import importlib  # noqa: E402

base_selection = importlib.import_module(f"{PACKAGE}.core.selection")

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


class FakeToolManager:
    def __init__(self) -> None:
        self.funcs: dict[str, object] = {}

    def remove_func(self, name: str) -> None:
        self.funcs.pop(name, None)


class FakeStorage:
    """模拟 AstrBot context.storage（异步 KV）。"""

    def __init__(self) -> None:
        self.data: dict[str, object] = {}

    async def get(self, key, default=None):
        return self.data.get(key, default)

    async def set(self, key, value) -> None:
        self.data[key] = value

    async def delete(self, key) -> None:
        self.data.pop(key, None)

    async def keys(self) -> list[str]:
        return sorted(self.data)


class FakeContext:
    def __init__(self) -> None:
        self.added: list[object] = []
        self.tool_manager = FakeToolManager()
        self.web_routes: dict[str, dict] = {}
        self.storage = FakeStorage()
        self.locale = "zh-CN"

    async def get_locale(self, umo=None) -> str:
        return self.locale

    def add_llm_tools(self, *tools) -> None:
        for tool in tools:
            self.added.append(tool)
            self.tool_manager.funcs[tool.name] = tool

    def get_llm_tool_manager(self) -> FakeToolManager:
        return self.tool_manager

    def register_web_api(self, route, handler, methods, desc="") -> None:
        """模拟 AstrBot context.register_web_api（>= 新版插件视图）。"""
        self.web_routes[route] = {"handler": handler, "methods": list(methods), "desc": desc}


async def _collect(agen):
    return [item async for item in agen]


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: plugin smoke test")
    print("=" * 60)

    main_mod = importlib.import_module(f"{PACKAGE}.main")
    plugin_cls = main_mod.AcgnQueryPlugin

    print("\n[1] construct plugin with a config")
    ctx = FakeContext()
    config = {
        "enable": True,
        "network": {
            "proxy": "http://172.18.0.1:7890",
            "timeout": 20,
            "user_agent": "AstrBot-ACGN-Query/1.0",
            "bangumi_api_base": "https://api.bgm.tv",
            "moegirl_api_base": "https://zh.moegirl.org.cn",
            "moegirl_fallback_api_base": "https://mzh.moegirl.org.cn",
        },
        "bangumi": {
            "enable": True,
            "access_token": "",
            "search_limit": 4,
            "summary_max_chars": 200,
        },
        "moegirl": {
            "enable": True,
            "search_limit": 5,
            "extract_max_chars": 900,
        },
        "reply": {
            "use_image": False,
            "show_source_link": True,
            "cache_ttl": 300,
            "max_concurrent": 3,
        },
    }
    try:
        plugin = plugin_cls(ctx, config)
        check("instantiated", True)
    except Exception as exc:  # noqa: BLE001
        check("instantiated", False, f"{type(exc).__name__}: {exc}")
        raise

    check("normalized proxy", plugin.http.proxy == "http://172.18.0.1:7890", str(plugin.http.proxy))
    check("timeout applied", plugin.http.timeout == 20, str(plugin.http.timeout))
    check("bangumi client built", plugin.bangumi is not None)
    check("moegirl client built", plugin.moegirl is not None)
    check(
        "bangumi search_limit", plugin.bangumi.search_limit == 4, str(plugin.bangumi.search_limit)
    )
    check(
        "moegirl extract len",
        plugin.moegirl.extract_max_chars == 900,
        str(plugin.moegirl.extract_max_chars),
    )
    check("moegirl fallback base", plugin.moegirl.fallback_api_base == "https://mzh.moegirl.org.cn")
    check(
        "moegirl facts TTL 跟随 cache_ttl",
        plugin.moegirl._facts_ttl == 300,
        str(plugin.moegirl._facts_ttl),
    )

    print("\n[2] tools registered through context")
    check("9 tools added", len(ctx.added) == 9, str(len(ctx.added)))
    names = sorted(t.name for t in ctx.added)
    check("tool manager populated", sorted(ctx.tool_manager.funcs) == names)
    print("    ", ", ".join(names))

    print("\n[3] command handlers exist (async generator or coroutine)")
    for cmd in [
        "cmd_help",
        "cmd_status",
        "cmd_reload",
        "cmd_search",
        "cmd_moegirl_search",
        "cmd_article",
        "cmd_bgm_search",
        "cmd_anime",
        "cmd_book",
        "cmd_game",
        "cmd_music",
        "cmd_real",
        "cmd_subject",
        "cmd_episodes",
        "cmd_characters",
        "cmd_related",
        "cmd_calendar",
        "cmd_person",
        "cmd_works",
        "cmd_proxy",
        "cmd_select",
        "cmd_list",
        "cmd_compare",
        "cmd_season",
        "cmd_recommend",
        "cmd_random",
        "cmd_image_search",
        "cmd_login",
        "cmd_account",
        "cmd_logout",
        "cmd_sync",
        "cmd_want",
        "cmd_watching",
        "cmd_watched",
        "cmd_onhold",
        "cmd_dropped",
        "cmd_rate",
        "cmd_comment",
        "cmd_progress",
        "cmd_shelf",
        "cmd_stats",
        "cmd_profile",
        "cmd_subscribe",
        "cmd_today",
        "cmd_quiz",
        "cmd_guess_a",
        "cmd_guess_b",
        "cmd_guess_c",
        "cmd_guess_d",
    ]:
        fn = getattr(plugin, cmd, None)
        is_async = fn is not None and (
            inspect.isasyncgenfunction(fn) or inspect.iscoroutinefunction(fn)
        )
        kind = "asyncgen" if fn is not None and inspect.isasyncgenfunction(fn) else "coro"
        check(f"{cmd} async ({kind})", is_async)

    print("\n[3b] 指令全部为中文，且注册了英文别名")
    source = (PLUGIN_ROOT / "main.py").read_text(encoding="utf-8")
    check("指令组名为 冻鳗", '@filter.command_group("冻鳗"' in source)
    check("指令组保留 acgn 别名", 'alias={"acgn"}' in source)
    check(
        "裸指南入口主名不与指令组重名，处理函数使用新名字",
        '@filter.command("冻鳗指南", alias={"冻鳗", "acgn"})' in source
        and "async def cmd_guide_entry(" in source
        and "async def cmd_root_help(" not in source,
    )

    class _BareEvent:
        def __init__(self, text: str) -> None:
            self.message_str = text

        def get_message_str(self) -> str:
            return self.message_str

    bare_filter = main_mod._BareCommandOnly()
    check(
        "裸指南过滤器只放行 冻鳗 / acgn / 冻鳗指南",
        all(
            bare_filter.filter(_BareEvent(text), {})
            for text in ("冻鳗", "acgn", "冻鳗指南", " 冻鳗 ")
        )
        and not any(
            bare_filter.filter(_BareEvent(text), {})
            for text in ("冻鳗 指南", "冻鳗 猜番", "冻鳗指南 帮助", "acgn 状态")
        ),
    )
    for name in [
        "指南",
        "状态",
        "重载",
        "选择",
        "列表",
        "搜索",
        "萌娘",
        "萌百",
        "番组",
        "动画",
        "书籍",
        "游戏",
        "音乐",
        "三次元",
        "条目",
        "剧集",
        "角色",
        "相关",
        "放送",
        "人物",
        "作品",
        "代理",
        "对比",
        "本季",
        "推荐",
        "随机",
        "以图搜番",
        "登录",
        "账号",
        "登出",
        "同步",
        "想看",
        "在看",
        "看过",
        "搁置",
        "抛弃",
        "评分",
        "短评",
        "进度",
        "书架",
        "统计",
        "订阅",
        "今日新番",
        "猜番",
    ]:
        check(f"子指令「{name}」已注册", f'@acgn.command("{name}"' in source)
    check("帮助文本含新指令 今日新番", "/冻鳗 今日新番" in main_mod.HELP_TEXT)
    check("说明指令不再叫 帮助", '@acgn.command("帮助"' not in source)
    check("说明指令不含 help 别名", 'alias={"help"' not in source)
    check("帮助文本使用中文前缀 /冻鳗", "/冻鳗" in main_mod.HELP_TEXT)
    check("帮助文本含新指令 作品", "/冻鳗 作品" in main_mod.HELP_TEXT)
    check("帮助文本含信息框字段说明", "信息框" in main_mod.HELP_TEXT)
    check("帮助文本不含旧英文指令", "/acgn search" not in main_mod.HELP_TEXT)
    check("插件显示名为 我是冻鳗糕手", main_mod.PLUGIN_DISPLAY_NAME == "我是冻鳗糕手")

    print("\n[4] /冻鳗 状态 output")
    text = asyncio.run(plugin._build_status_text())
    check("status mentions proxy", "172.18.0.1:7890" in text)
    check("status lists tools", "moegirl_search" in text and "bangumi_search" in text)
    check("status mentions selection", "候选清单" in text)
    check("status mentions moegirl login", "萌娘百科" in text)
    check("status shows plugin display name", "我是冻鳗糕手" in text)
    check("status shows render mode", "输出形式" in text)

    print("\n[4a] WebUI 状态面板（Web API 注册 + 数据）")
    route_status = f"/{main_mod.PLUGIN_NAME}/status"
    route_check = f"/{main_mod.PLUGIN_NAME}/check"
    check("注册了 status 路由", route_status in ctx.web_routes, str(list(ctx.web_routes)))
    check("注册了 check 路由", route_check in ctx.web_routes, str(list(ctx.web_routes)))
    if route_status in ctx.web_routes:
        check("status 为 GET", ctx.web_routes[route_status]["methods"] == ["GET"])
    if route_check in ctx.web_routes:
        check("check 为 POST", ctx.web_routes[route_check]["methods"] == ["POST"])

    dash = plugin.dashboard_status()
    check(
        "面板数据含版本", dash.get("version") == main_mod.PLUGIN_VERSION, str(dash.get("version"))
    )
    check("面板数据含四个数据源", len(dash.get("sources") or []) == 4)
    check("面板数据含扩展功能", "features" in dash and "shelf" in dash["features"])
    check(
        "面板数据源含 AniList/trace.moe",
        {src.get("id") for src in dash.get("sources") or []}
        == {"bangumi", "moegirl", "anilist", "trace_moe"},
        str([src.get("id") for src in dash.get("sources") or []]),
    )
    check("面板数据含工具列表", "moegirl_search" in dash.get("tools", []))
    check("面板数据含渲染模式", dash.get("render", {}).get("mode") == "图片卡片")
    check("面板数据含网络超时", dash.get("network", {}).get("timeout") == 20)
    check("面板数据含会话数", dash.get("sessions") == 0, str(dash.get("sessions")))
    check(
        "代理账号密码被隐藏",
        plugin._mask_proxy("http://user:secret@proxy.example:7890") == "http://proxy.example:7890",
        plugin._mask_proxy("http://user:secret@proxy.example:7890"),
    )
    check(
        "无账号密码的代理原样返回",
        plugin._mask_proxy("http://172.18.0.1:7890") == "http://172.18.0.1:7890",
    )
    status_resp = asyncio.run(plugin.web_api_status())
    check("web_api_status 返回状态数据", isinstance(status_resp, dict) and "sources" in status_resp)

    class FakeSearchClient:
        def __init__(self):
            self.keywords = []

        async def search(self, keyword, **kwargs):
            self.keywords.append(keyword)
            return [{"id": 1, "title": "ok"}]

    class FakeTraceClient:
        def __init__(self):
            self.called = 0

        async def me(self):
            self.called += 1
            return {"quota": 100, "quota_used": 5, "priority": 0}

    original_bangumi, original_moegirl = plugin.bangumi, plugin.moegirl
    original_anilist, original_trace = plugin.anilist, plugin.tracemoe
    fake_b, fake_m = FakeSearchClient(), FakeSearchClient()
    fake_al, fake_trace = FakeSearchClient(), FakeTraceClient()
    plugin.bangumi, plugin.moegirl = fake_b, fake_m
    plugin.anilist, plugin.tracemoe = fake_al, fake_trace
    try:
        check_resp = asyncio.run(plugin.web_api_check())
        results = check_resp.get("results", {})
        check(
            "连通性检测返回四个源",
            set(results) == {"bangumi", "moegirl", "anilist", "trace_moe"},
            str(results),
        )
        check("连通性检测成功", all(r.get("ok") for r in results.values()), str(results))
        check("检测调用 Bangumi 搜索", fake_b.keywords and fake_b.keywords[0] == "命运石之门")
        check("检测调用萌百搜索", fake_m.keywords and fake_m.keywords[0] == "御坂美琴")
        check("检测调用 AniList 搜索", fake_al.keywords and fake_al.keywords[0] == "Steins;Gate")
        check("检测调用 trace.moe 配额", fake_trace.called == 1)
    finally:
        plugin.bangumi, plugin.moegirl = original_bangumi, original_moegirl
        plugin.anilist, plugin.tracemoe = original_anilist, original_trace

    # 旧版 AstrBot 没有 register_web_api 时不应报错
    class OldContext(FakeContext):
        register_web_api = None

    old_ctx = OldContext()
    try:
        old_plugin = plugin_cls(old_ctx, config)
        check("旧版宿主（无 web api）可正常实例化", old_plugin is not None)
    except Exception as exc:  # noqa: BLE001
        check("旧版宿主（无 web api）可正常实例化", False, f"{type(exc).__name__}: {exc}")

    print("\n[4b-1] 每会话输出形式偏好（context.storage 持久化）")

    class PrefEvent:
        unified_msg_origin = "aiocqhttp:GroupMessage:555"
        outputs: list = []

        def get_group_id(self):
            return "555"

        def get_platform_name(self):
            return "aiocqhttp"

        def plain_result(self, text):
            self.outputs.append(text)
            return text

        def stop_event(self):
            pass

    ev = PrefEvent()
    check("默认跟随全局输出形式", plugin._render_mode_for(ev) == "图片卡片")
    persisted = asyncio.run(plugin._set_render_pref(ev, "纯文本"))
    check("设置偏好并持久化", persisted is True)
    check("会话内立即生效", plugin._render_mode_for(ev) == "纯文本")
    pref_key = plugin._pref_key(plugin._scope(ev))
    check("写入 storage 键", ctx.storage.data.get(pref_key) == "纯文本", str(ctx.storage.data))

    plugin_b = plugin_cls(ctx, config)
    asyncio.run(plugin_b.initialize())
    check("重新加载后从 storage 恢复偏好", plugin_b._render_mode_for(ev) == "纯文本")

    class OtherScope:
        unified_msg_origin = "aiocqhttp:FriendMessage:u9"

        def get_group_id(self):
            return ""

    check("其他会话不受影响", plugin_b._render_mode_for(OtherScope()) == "图片卡片")

    cleared = asyncio.run(plugin._set_render_pref(ev, ""))
    check("清除偏好成功", cleared is True)
    check("清除后回退全局", plugin._render_mode_for(ev) == "图片卡片")
    check("storage 键已删除", pref_key not in ctx.storage.data)

    pref_msgs: list = []

    async def run_pref(args):
        pref_msgs.clear()
        async for result in plugin.cmd_pref(ev, args):
            pref_msgs.append(result)

    asyncio.run(run_pref("纯文本"))
    check("cmd_pref 设置提示", any("纯文本" in m for m in pref_msgs), str(pref_msgs[-1:]))
    check("cmd_pref 生效并持久化", plugin._render_mode_for(ev) == "纯文本")
    asyncio.run(run_pref(""))
    check("cmd_pref 查看当前偏好", any("纯文本" in m for m in pref_msgs), str(pref_msgs[-1:]))
    asyncio.run(run_pref("默认"))
    check("cmd_pref 默认恢复全局", plugin._render_mode_for(ev) == "图片卡片")
    check("cmd_pref 已清除 storage", pref_key not in ctx.storage.data)

    print("\n[4b-1b] 候选/已选状态持久化（context.storage）")

    class SelEvent:
        unified_msg_origin = "aiocqhttp:GroupMessage:556"

        def get_group_id(self):
            return "556"

        def get_platform_name(self):
            return "aiocqhttp"

    sel_scope = plugin._scope(SelEvent())
    sel_items = [
        base_selection.SelectionItem(
            id=10380, title="命运石之门", subtitle="动画", source="Bangumi"
        ),
        base_selection.SelectionItem(
            id=101788, title="神圣之门", subtitle="游戏", source="Bangumi"
        ),
    ]
    plugin.selection.remember(sel_scope, sel_items, source="Bangumi", keyword="石头门")
    plugin.selection.select(sel_scope, 2)
    asyncio.run(plugin._persist_selection(sel_scope))
    sel_key = plugin._selection_key(sel_scope)
    check("候选状态写入 storage", sel_key in ctx.storage.data, str(ctx.storage.data.keys()))
    plugin_sel = plugin_cls(ctx, config)
    asyncio.run(plugin_sel.initialize())
    restored_sel = plugin_sel._state(SelEvent())
    check("新实例恢复候选清单", restored_sel is not None and len(restored_sel.items) == 2)
    check(
        "新实例恢复已选条目",
        restored_sel is not None
        and restored_sel.current is not None
        and restored_sel.current.id == 101788,
    )
    check("新实例恢复 keyword", restored_sel is not None and restored_sel.keyword == "石头门")
    plugin_sel.selection.clear(sel_scope)
    asyncio.run(plugin_sel._persist_selection(sel_scope))
    check("清除后 storage 键删除", sel_key not in ctx.storage.data)

    print("\n[4b-2] 英文回复（en-US）")
    ctx.locale = "en-US"
    check("_locale 返回 en-US", asyncio.run(plugin._locale(ev)) == "en-US")
    en_status = asyncio.run(plugin._build_status_text_en())
    check("英文状态包含 Output format", "Output format" in en_status)
    check("英文状态包含 Proxy", "Proxy:" in en_status)
    check("英文帮助包含 /acgn pref", "/acgn pref" in main_mod.HELP_TEXT_EN)
    ctx.locale = "zh-CN"
    check("_locale 回退 zh-CN", asyncio.run(plugin._locale(ev)) == "zh-CN")

    print("\n[4c] 图片卡片：渲染成功走图片，失败降级文本")
    config["reply"]["render_mode"] = "图片卡片"
    plugin._apply_config()

    class FakeEvent:
        def __init__(self):
            self.outputs = []

        def plain_result(self, text):
            self.outputs.append(("text", text))
            return ("text", text)

        def image_result(self, url):
            self.outputs.append(("image", url))
            return ("image", url)

    async def drive(card, fallback):
        ev = FakeEvent()
        async for _ in plugin._send_card(ev, "episodes", card, fallback):
            pass
        return ev.outputs

    card = {
        "kind": "剧集表",
        "source": "Bangumi",
        "title": "《测试》",
        "subtitle": "共 1 集",
        "rows": [{"left": "第1话", "main": "标题", "right": "2011-04-05"}],
        "hidden": 0,
        "url": "https://bgm.tv/subject/1",
        "note": "",
    }
    outputs = asyncio.run(drive(card, "纯文本回退"))
    check("卡片渲染成功时发送图片", outputs and outputs[0][0] == "image", str(outputs[:1]))

    # 让渲染返回 None，验证降级
    original_render = plugin.renderer.render

    async def broken_render(kind, card):
        return None

    plugin.renderer.render = broken_render
    try:
        outputs2 = asyncio.run(drive(card, "纯文本回退"))
        check("渲染失败时降级为文本", outputs2 and outputs2[0][0] == "text", str(outputs2[:1]))
        check("降级文本内容正确", outputs2[0][1] == "纯文本回退")
    finally:
        plugin.renderer.render = original_render

    # 纯文本模式直接发文本
    config["reply"]["render_mode"] = "纯文本"
    plugin._apply_config()
    outputs3 = asyncio.run(drive(card, "纯文本回退"))
    check("纯文本模式不渲染图片", outputs3 and outputs3[0][0] == "text", str(outputs3[:1]))

    print("\n[4b] selection flow helpers")
    store = plugin.selection
    items = [
        base_selection.SelectionItem(id=10380, title="命运石之门", subtitle="动画"),
        base_selection.SelectionItem(id=101788, title="神圣之门", subtitle="游戏"),
    ]
    store.remember("umo:test", items, source="Bangumi", keyword="石头门")
    check("state remembered", store.get("umo:test") is not None)
    picked = store.select("umo:test", 2)
    check("select works", picked is not None and picked.id == 101788)
    check("current set", store.get("umo:test").current.id == 101788)

    print("\n[4c] _scope：群聊不随「隔离对话」分裂")

    class GroupEv:
        unified_msg_origin = "aiocqhttp:GroupMessage:123_uid1"

        def get_group_id(self):
            return "123"

        def get_platform_name(self):
            return "aiocqhttp"

    class GroupEvOtherUser(GroupEv):
        unified_msg_origin = "aiocqhttp:GroupMessage:123_uid2"

    class OtherGroup(GroupEv):
        def get_group_id(self):
            return "456"

    class PrivateEv:
        unified_msg_origin = "aiocqhttp:FriendMessage:u1"

        def get_group_id(self):
            return ""

    scope1 = plugin._scope(GroupEv())
    scope2 = plugin._scope(GroupEvOtherUser())
    check("同群不同用户 scope 相同（隔离对话下仍共享）", scope1 == scope2, f"{scope1} != {scope2}")
    check("scope 含平台名与群号", "aiocqhttp" in scope1 and "123" in scope1, scope1)
    check("不同群 scope 不同", scope1 != plugin._scope(OtherGroup()), scope1)
    check(
        "私聊仍按 unified_msg_origin 区分",
        plugin._scope(PrivateEv()) == "aiocqhttp:FriendMessage:u1",
    )
    check(
        "事件无 get_group_id 时安全回退",
        plugin._scope(type("OldEv", (), {"unified_msg_origin": "legacy:1"})()) == "legacy:1",
    )

    print("\n[4e] 错误日志级别（warning / error）")
    log_calls: list = []
    orig_warning, orig_error = main_mod.logger.warning, main_mod.logger.error
    main_mod.logger.warning = lambda msg, *a, **k: log_calls.append(("warning", msg, k))
    main_mod.logger.error = lambda msg, *a, **k: log_calls.append(("error", msg, k))
    try:
        main_mod._log_failure("测试", main_mod.HttpError("HTTP 502", status=502))
        check(
            "HttpError 记为 warning（黄色）",
            log_calls and log_calls[-1][0] == "warning" and "测试" in log_calls[-1][1],
            str(log_calls[-1:]),
        )
        main_mod._log_failure("测试", ValueError("boom"))
        check(
            "未预期异常记为 error（红色）",
            log_calls[-1][0] == "error" and "ValueError" in log_calls[-1][1],
            str(log_calls[-1:]),
        )
        check("未预期异常带 exc_info 堆栈", log_calls[-1][2].get("exc_info") is True)

        class BrokenBgm:
            async def get_subject_detailed(self, sid):
                raise main_mod.HttpError("HTTP 502（Bad Gateway）", status=502)

        class LogEvent:
            unified_msg_origin = "aiocqhttp:GroupMessage:777"

            def get_group_id(self):
                return "777"

            def get_platform_name(self):
                return "aiocqhttp"

            def plain_result(self, text):
                return text

            def stop_event(self):
                pass

        original_bgm = plugin.bangumi
        plugin.bangumi = BrokenBgm()
        log_calls.clear()
        try:

            async def run_detail():
                async for _ in plugin._send_subject_detail(LogEvent(), 10380):
                    pass

            asyncio.run(run_detail())
        finally:
            plugin.bangumi = original_bgm
        check(
            "指令查询失败路径写 warning 日志",
            any(c[0] == "warning" and "Bangumi 查询" in c[1] for c in log_calls),
            str(log_calls),
        )
    finally:
        main_mod.logger.warning = orig_warning
        main_mod.logger.error = orig_error

    print("\n[4f] /冻鳗 作品 指令（人物参与作品 / 角色登场作品）")

    class WorksFakeBgm:
        async def get_person(self, person_id):
            return {"id": person_id, "name": "佐藤卓哉", "url": "https://bgm.tv/person/200"}

        async def get_person_subjects(self, person_id, *, limit=20):
            return [
                {"id": 3621, "name": "魔神坛斗士", "type": "动画", "staff": "补间动画"},
                {"id": 1, "name": "X", "type": "游戏", "staff": "脚本"},
            ]

        async def get_character(self, character_id):
            return {
                "id": character_id,
                "name": "冈部伦太郎",
                "url": "https://bgm.tv/character/12392",
            }

        async def get_character_subjects(self, character_id, *, limit=20):
            return [{"id": 3154, "name": "命运石之门", "type": "游戏", "staff": "主角"}]

    class WorksEvent:
        unified_msg_origin = "aiocqhttp:GroupMessage:557"
        outputs: list = []

        def get_group_id(self):
            return "557"

        def get_platform_name(self):
            return "aiocqhttp"

        def plain_result(self, text):
            self.outputs.append(text)
            return text

        def stop_event(self):
            pass

    original_bgm = plugin.bangumi
    original_mode = plugin._summary.get("render_mode")
    works_event = WorksEvent()
    try:
        plugin.bangumi = WorksFakeBgm()
        plugin._summary["render_mode"] = "纯文本"
        asyncio.run(_collect(plugin.cmd_works(works_event, "200")))
        check(
            "人物作品输出",
            any("人物参与作品：佐藤卓哉" in m and "魔神坛斗士" in m for m in works_event.outputs),
            str(works_event.outputs[-1:]),
        )
        works_event.outputs.clear()
        asyncio.run(_collect(plugin.cmd_works(works_event, "角色 12392")))
        check(
            "角色作品输出",
            any("角色登场作品：冈部伦太郎" in m and "命运石之门" in m for m in works_event.outputs),
            str(works_event.outputs[-1:]),
        )
        works_event.outputs.clear()
        asyncio.run(_collect(plugin.cmd_works(works_event, "")))
        check(
            "作品用法提示",
            any("用法：/冻鳗 作品" in m for m in works_event.outputs),
            str(works_event.outputs[-1:]),
        )
    finally:
        plugin.bangumi = original_bgm
        if original_mode is not None:
            plugin._summary["render_mode"] = original_mode

    print("\n[4g] Bangumi 分类指令（动画/书籍/游戏/音乐/三次元）")

    class TypeSearchFake:
        def __init__(self):
            self.calls = []

        async def search(self, keyword, *, subject_type=None, sort="match", limit=None):
            self.calls.append(
                {"keyword": keyword, "subject_type": subject_type, "sort": sort, "limit": limit}
            )
            return [
                {
                    "id": 100 + i,
                    "name": f"作品{i}",
                    "name_cn": f"作品{i}",
                    "type": subject_type,
                    "date": "2020-01-01",
                    "rating": "8.0 分 / 100 人评分",
                    "image": "",
                }
                for i in range(1, 3)
            ]

    type_fake = TypeSearchFake()
    original_bgm = plugin.bangumi
    original_mode = plugin._summary.get("render_mode")
    try:
        plugin.bangumi = type_fake
        plugin._summary["render_mode"] = "纯文本"
        for method, expected in [
            ("cmd_anime", "动画"),
            ("cmd_book", "书籍"),
            ("cmd_game", "游戏"),
            ("cmd_music", "音乐"),
            ("cmd_real", "三次元"),
        ]:
            type_fake.calls.clear()
            works_event.outputs.clear()
            asyncio.run(
                _collect(
                    getattr(plugin, method)(
                        works_event, "命运石之门 --排序 heat --数量 3 --类型 游戏"
                    )
                )
            )
            call = type_fake.calls[-1] if type_fake.calls else {}
            check(
                f"{method} 固定分类 {expected}",
                call.get("subject_type") == expected
                and call.get("keyword") == "命运石之门"
                and call.get("sort") == "heat"
                and call.get("limit") == 3,
                str(call),
            )
            check(
                f"{method} 来源标签",
                any(f"Bangumi · {expected}" in m for m in works_event.outputs),
                str(works_event.outputs[-1:]),
            )
        works_event.outputs.clear()
        asyncio.run(_collect(plugin.cmd_anime(works_event, "")))
        check(
            "分类指令空关键词用法",
            any("用法：/冻鳗 动画" in m for m in works_event.outputs),
            str(works_event.outputs[-1:]),
        )
        type_fake.calls.clear()
        asyncio.run(
            _collect(plugin.cmd_bgm_search(works_event, "测试 --类型 游戏 --排序 score --数量 4"))
        )
        call = type_fake.calls[-1] if type_fake.calls else {}
        check(
            "番组 --类型 仍可覆盖",
            call.get("subject_type") == "游戏"
            and call.get("sort") == "score"
            and call.get("limit") == 4,
            str(call),
        )
    finally:
        plugin.bangumi = original_bgm
        if original_mode is not None:
            plugin._summary["render_mode"] = original_mode

    print("\n[5] config hot-reload is re-entrant")
    config["network"]["proxy"] = ""
    config["bangumi"]["enable"] = False
    try:
        plugin._apply_config()
        check("reload ok", True)
    except Exception as exc:  # noqa: BLE001
        check("reload ok", False, f"{type(exc).__name__}: {exc}")
    check("proxy cleared", plugin.http.proxy is None, str(plugin.http.proxy))
    check("bangumi disabled -> client None", plugin.bangumi is None)
    check(
        "bangumi tools removed",
        all(not n.startswith("bangumi") for n in ctx.tool_manager.funcs),
        str(sorted(ctx.tool_manager.funcs)),
    )

    print("\n[6] disabled total switch")
    config["enable"] = False
    plugin._apply_config()
    check("all tools dropped", ctx.tool_manager.funcs == {}, str(sorted(ctx.tool_manager.funcs)))
    check("no clients", plugin.bangumi is None and plugin.moegirl is None)

    print("\n[7] terminate() releases resources")
    asyncio.run(plugin.terminate())
    check("terminate ok", True)

    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = main()
    sys.stdout.write(buf.getvalue())
    raise SystemExit(rc)
