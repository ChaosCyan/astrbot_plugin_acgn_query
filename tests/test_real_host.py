"""真实 AstrBot 宿主冒烟测试（CI host-compat job 使用）。

与离线测试不同：这里**不 stub astrbot**，使用 pip 安装的真实 AstrBot（4.30.5）验证：
1. 插件模块可以用真实 AstrBot API 导入；
2. @filter.command_group / @acgn.command 注册到真实 star_handlers_registry，
   且 51 个指令 handler、指令组子命令过滤器与裸 `/冻鳗` 精确过滤完整
   （AstrBot 会按 handler 模块路径绑定插件类）；
3. build_tools() 产出 9 个真实 FunctionTool 实例，参数 schema 合法；
4. Web API 的 json_response 导入路径可用。

用法：先 pip install astrbot==4.30.5，再运行本脚本（CI 见 .github/workflows/ci.yml host-compat job）。
"""

from __future__ import annotations

import asyncio
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))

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


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: real AstrBot host test")
    print("=" * 60)
    try:
        import astrbot
        from astrbot.api import FunctionTool
        from astrbot.api.star import Context, Star
        from astrbot.core.star.filter.command import CommandFilter
        from astrbot.core.star.filter.command_group import CommandGroupFilter
        from astrbot.core.star.register.star_handler import star_handlers_registry
    except Exception as exc:  # noqa: BLE001
        print(f"SKIP: 未安装真实 AstrBot（{type(exc).__name__}: {exc}）")
        return 2

    print(f"  AstrBot version: {getattr(astrbot, '__version__', 'unknown')}")
    try:
        import astrbot_plugin_acgn_query.main as main_mod
        from astrbot_plugin_acgn_query.tools import ToolContext, build_tools
    except Exception as exc:  # noqa: BLE001
        print(f"  FAIL  导入插件失败: {type(exc).__name__}: {exc}")
        raise
    check("真实 AstrBot 下导入插件 main 成功", True)
    check("AcgnQueryPlugin 继承真实 Star", issubclass(main_mod.AcgnQueryPlugin, Star))

    # ---- handlers registry: 模块路径必须仍是 astrbot_plugin_acgn_query.main
    handlers = [
        h
        for h in star_handlers_registry
        if h.handler_module_path == "astrbot_plugin_acgn_query.main"
    ]
    by_name = {h.handler_name: h for h in handlers}
    expected_cmds = {
        "cmd_help",
        "cmd_status",
        "cmd_pref",
        "cmd_reload",
        "cmd_select",
        "cmd_list",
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
        "cmd_guide_entry",
    }
    missing = expected_cmds - set(by_name)
    check(
        "51 个指令 handler 注册到真实 registry（50 子指令 + 裸 /冻鳗）",
        not missing,
        f"missing={sorted(missing)}",
    )
    check("指令组 handler 注册", "acgn" in by_name, str(sorted(by_name)))
    check(
        "指令 handler 均为异步生成器",
        all(inspect.isasyncgenfunction(by_name[n].handler) for n in expected_cmds if n in by_name),
    )

    # ---- command group：子命令过滤器中应包含新老子指令（中文名 + alias）
    acgn_md = by_name.get("acgn")
    groups = [
        f for f in (acgn_md.event_filters if acgn_md else []) if isinstance(f, CommandGroupFilter)
    ]
    group_names = [f.group_name for f in groups]
    check("根指令组为 冻鳗", "冻鳗" in group_names, str(group_names))
    sub_names: set[str] = set()
    if groups:
        for sub in groups[0].sub_command_filters:
            if isinstance(sub, CommandFilter):
                sub_names.add(sub.command_name)
            elif isinstance(sub, CommandGroupFilter):
                sub_names.add(sub.group_name)
    for name in (
        "搜索",
        "番组",
        "动画",
        "书籍",
        "游戏",
        "音乐",
        "三次元",
        "萌百",
        "人物",
        "作品",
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
        "我的",
        "订阅",
        "今日新番",
        "猜番",
        "猜A",
        "猜B",
        "猜C",
        "猜D",
        "状态",
        "偏好",
    ):
        check(f"子指令「{name}」已注册", name in sub_names, str(sorted(sub_names)))
    check(
        "新指令「作品」注册",
        "作品" in sub_names
        and any(
            "works" in (getattr(sub, "alias", set()) or set())
            for sub in groups[0].sub_command_filters
        )
        if groups
        else False,
    )
    compact_aliases: set[str] = set()
    compact_names: set[str] = set()
    for sub in groups[0].sub_command_filters if groups else []:
        if isinstance(sub, CommandFilter) and sub.command_name in {"猜A", "猜B", "猜C", "猜D"}:
            compact_names.add(sub.command_name)
            compact_aliases |= set(getattr(sub, "alias", set()) or set())
    check(
        "无空格猜番指令 猜A-D 注册且含小写/猜番别名",
        compact_names == {"猜A", "猜B", "猜C", "猜D"}
        and {"猜a", "猜b", "猜c", "猜d", "猜番A", "猜番B", "猜番C", "猜番D"} <= compact_aliases,
        f"names={sorted(compact_names)} aliases={sorted(compact_aliases)}",
    )

    # ---- 裸 /冻鳗（cmd_guide_entry）与指令组根过滤器：无参数时出图文指南、不重复触发子指令
    bare_md = by_name.get("cmd_guide_entry")
    bare_filters = bare_md.event_filters if bare_md else []
    bare_primary_names: set[str] = set()
    bare_aliases: set[str] = set()
    for filter_ in bare_filters:
        if isinstance(filter_, CommandFilter):
            bare_primary_names.add(filter_.command_name)
            aliases = set(getattr(filter_, "alias", set()) or set())
            bare_aliases |= aliases
    check(
        "裸 /冻鳗 注册为顶层指令（主名不与指令组重名 + 冻鳗/acgn 别名 + 精确过滤）",
        bare_md is not None
        and len(bare_primary_names) == 1
        and not (bare_primary_names & set(group_names))
        and {"冻鳗", "acgn"} <= bare_aliases
        and len(bare_filters) == 2
        and type(bare_filters[0]).__name__ == "_BareCommandOnly",
        f"primary={sorted(bare_primary_names)} aliases={sorted(bare_aliases)}",
    )

    class _FilterEvent:
        def __init__(self, text: str) -> None:
            self.message_str = text
            self.is_at_or_wake_command = True
            self.extras: dict = {}

        def get_message_str(self) -> str:
            return self.message_str

        def set_extra(self, key: str, value) -> None:
            self.extras[key] = value

    def _filters_pass(filters, text: str) -> bool:
        event = _FilterEvent(text)
        try:
            return all(filter_.filter(event, {}) for filter_ in filters)
        except Exception:  # noqa: BLE001
            return False

    check(
        "指令组根过滤器不再对裸 /冻鳗 抛出 help 异常",
        "冻鳗" in group_names and _filters_pass(groups, "冻鳗") and _filters_pass(groups, "acgn"),
    )
    check(
        "裸 /冻鳗、/acgn、/冻鳗指南 仅激活 cmd_guide_entry",
        _filters_pass(bare_filters, "冻鳗")
        and _filters_pass(bare_filters, "acgn")
        and _filters_pass(bare_filters, "冻鳗指南")
        and not _filters_pass(bare_filters, "冻鳗 指南")
        and not _filters_pass(bare_filters, "冻鳗指南 帮助"),
    )
    check(
        "子指令 /冻鳗 指南 仍由 cmd_help 处理",
        _filters_pass(by_name["cmd_help"].event_filters, "冻鳗 指南")
        and not _filters_pass(bare_filters, "冻鳗 指南"),
    )

    # ---- 真实 FunctionTool：9 个工具、schema 校验、参数描述
    ctx = ToolContext()
    tools = build_tools(ctx)
    check("build_tools 返回 9 个工具", len(tools) == 9, str(len(tools)))
    check("均为真实 FunctionTool 实例", all(isinstance(t, FunctionTool) for t in tools))
    names = sorted(t.name for t in tools)
    check(
        "工具名齐全",
        names
        == sorted(
            [
                "moegirl_search",
                "moegirl_article",
                "bangumi_search",
                "bangumi_subject",
                "bangumi_episodes",
                "bangumi_characters",
                "bangumi_related",
                "bangumi_calendar",
                "bangumi_person",
            ]
        ),
        str(names),
    )
    bad_schema = []
    for t in tools:
        params = getattr(t, "parameters", None)
        if (
            not isinstance(params, dict)
            or params.get("type") != "object"
            or "properties" not in params
        ):
            bad_schema.append(t.name)
    check("工具 parameters 均为合法 JSON Schema 对象", not bad_schema, str(bad_schema))
    check(
        "人物工具描述含「作品」",
        any("作品" in (t.description or "") for t in tools if t.name == "bangumi_person"),
    )
    try:
        from astrbot.core.star.context import _resolve_tool_handler_module_path

        module_paths = {t.name: _resolve_tool_handler_module_path(t) for t in tools}
        check(
            "真实 AstrBot 工具归属解析到本插件模块（而非 astrbot 自带工具）",
            all("astrbot_plugin_acgn_query" in path for path in module_paths.values()),
            str(module_paths),
        )
    except Exception as exc:  # noqa: BLE001
        check("真实 AstrBot 工具归属解析", False, f"{type(exc).__name__}: {exc}")
    try:
        import types as _types

        class _BareWrapper:
            def __init__(self):
                self.context = _types.SimpleNamespace(event=_types.SimpleNamespace(message_str=""))

        _bare = next(t for t in tools if t.name == "moegirl_search")
        _bare_out = asyncio.run(_bare.call(_BareWrapper(), keyword="test"))
        check(
            "真实 FunctionTool.call 路径可调用插件 handler",
            isinstance(_bare_out, str) and bool(_bare_out),
            str(_bare_out)[:120],
        )
    except Exception as exc:  # noqa: BLE001
        check(
            "真实 FunctionTool.call 路径可调用插件 handler", False, f"{type(exc).__name__}: {exc}"
        )

    # ---- 真实 Web API 导出路径（>=4.30）
    try:
        from astrbot_plugin_acgn_query import webui

        check("Web API json_response 导入成功", callable(webui._json_response))
        check(
            "Web API request 代理与 error_response 可用",
            webui._web_request is not None and callable(webui._error_response),
        )
    except Exception as exc:  # noqa: BLE001
        check("Web API json_response 导入成功", False, f"{type(exc).__name__}: {exc}")

    # ---- 用真实 Context 类型做一次轻量实例化可行性检查（只检查类签名，不启动宿主）
    check(
        "插件类 MRO 包含 CommandsMixin/PrefsMixin/WebUIMixin",
        all(
            cls.__name__ in [c.__name__ for c in main_mod.AcgnQueryPlugin.__mro__]
            for cls in (main_mod.CommandsMixin, main_mod.PrefsMixin, main_mod.WebUIMixin)
        ),
    )

    # ---- 用真实 Context 子类做最小宿主：实例化 + initialize + 工具注册 + Web API 路由
    # 注意：真实 AstrBot 4.30.5 的 Context 没有 storage；插件持久化走 Star 的 KV 方法。
    class _ToolManager:
        def __init__(self):
            self.funcs = {}

        def remove_func(self, name):
            self.funcs.pop(name, None)

    class _MiniContext(Context):
        """只实现插件用到的 Context 接口；instanceof 仍是真实 AstrBot Context。"""

        def __init__(self):
            self.tool_manager = _ToolManager()
            self.routes = {}
            self.added = []

        def get_llm_tool_manager(self):
            return self.tool_manager

        def add_llm_tools(self, *new_tools):
            self.added.extend(new_tools)
            for tool in new_tools:
                self.tool_manager.funcs[tool.name] = tool

        def register_web_api(self, route, handler, methods, desc=""):
            self.routes[route] = list(methods)

        async def get_locale(self, umo=None):
            return "zh-CN"

    host_ctx = _MiniContext()
    try:
        host_plugin = main_mod.AcgnQueryPlugin(host_ctx, {"enable": True})
        # 真实宿主由 StarManager 注入以下属性（KV 命名空间依赖 plugin_id）
        host_plugin.name = "acgn_host_test"
        host_plugin.author = "local"
        host_plugin.plugin_id = "local/acgn_host_test"
        asyncio.run(host_plugin.initialize())
        from astrbot_plugin_acgn_query.core import console as console_mod
        from astrbot_plugin_acgn_query.core.storage import PluginKVStorage

        check("真实 Context 子类实例化插件", isinstance(host_plugin, main_mod.AcgnQueryPlugin))
        check("插件 context 为真实 Context", isinstance(host_plugin.context, Context))
        check("真实 AstrBot 4.30.5 Context 无 storage 属性", not hasattr(host_ctx, "storage"))
        check(
            "插件存储自动适配真实 Star KV（非 context.storage）",
            isinstance(host_plugin.storage, PluginKVStorage) and host_plugin.userdata.available,
        )
        check(
            "initialize 注册 9 个真实 FunctionTool",
            len(host_ctx.added) == 9 and all(isinstance(t, FunctionTool) for t in host_ctx.added),
            str(len(host_ctx.added)),
        )
        check("工具管理器收到 9 个工具", sorted(host_ctx.tool_manager.funcs) == names)
        check(
            "Web API 路由注册 7 条",
            set(host_ctx.routes)
            == {
                "/astrbot_plugin_acgn_query/status",
                "/astrbot_plugin_acgn_query/check",
                "/astrbot_plugin_acgn_query/config",
                "/astrbot_plugin_acgn_query/accounts",
                "/astrbot_plugin_acgn_query/accounts/action",
                "/astrbot_plugin_acgn_query/subscriptions",
                "/astrbot_plugin_acgn_query/subscriptions/action",
            },
            str(host_ctx.routes),
        )
        check(
            "Web API 新路由方法正确（config GET+POST / accounts GET / action POST / subscriptions GET / action POST）",
            host_ctx.routes.get("/astrbot_plugin_acgn_query/config") == ["GET", "POST"]
            and host_ctx.routes.get("/astrbot_plugin_acgn_query/accounts") == ["GET"]
            and host_ctx.routes.get("/astrbot_plugin_acgn_query/accounts/action") == ["POST"]
            and host_ctx.routes.get("/astrbot_plugin_acgn_query/subscriptions") == ["GET"]
            and host_ctx.routes.get("/astrbot_plugin_acgn_query/subscriptions/action") == ["POST"],
            str(host_ctx.routes),
        )
        from astrbot.api.message_components import Image as RealImage
        from astrbot.api.message_components import Reply as RealReply

        real_reply = RealReply(
            id="42", chain=[RealImage(file="https://example.invalid/quoted.jpg")]
        )
        quoted_images = host_plugin._collect_image_segments([real_reply])
        check(
            "真实 Reply.chain 引用图片组件可解析",
            len(quoted_images) == 1 and isinstance(quoted_images[0], RealImage),
            str(quoted_images),
        )
        mixed_images = host_plugin._collect_image_segments(
            [real_reply, RealImage(file="https://example.invalid/direct.jpg")]
        )
        check(
            "真实组件：当前消息图片优先于引用图",
            len(mixed_images) == 2
            and mixed_images[0].file.endswith("direct.jpg")
            and mixed_images[1].file.endswith("quoted.jpg"),
            str([getattr(i, "file", "") for i in mixed_images]),
        )
        kv_saved = asyncio.run(
            console_mod.save_subscription(
                host_plugin,
                {
                    "session": "default:GroupMessage:523528830",
                    "time": "08:30",
                    "enabled": True,
                    "scope": "",
                },
            )
        )
        check(
            "真实 4.30.5 KV 存储：WebUI 新增订阅成功",
            kv_saved.get("subscription", {}).get("scope") == "group:default:523528830",
            str(kv_saved)[:160],
        )
        kv_listed = asyncio.run(console_mod.list_subscriptions(host_plugin))
        check(
            "真实 4.30.5 KV 存储：订阅列表可读回",
            kv_listed.get("total") == 1
            and kv_listed["subscriptions"][0]["session_label"] == "群聊 · 523528830",
            str(kv_listed)[:200],
        )
        kv_keys = asyncio.run(host_plugin.storage.keys())
        check(
            "真实 4.30.5 KV 存储：key 索引可枚举",
            "digest:v1:group:default:523528830" in kv_keys,
            str(kv_keys),
        )
        # 清理测试 KV 数据，避免污染真实 sp 存储
        for key in list(kv_keys):
            asyncio.run(host_plugin.storage.delete(key))
        asyncio.run(host_plugin.delete_kv_data("__acgn_storage_index_v1"))
        asyncio.run(host_plugin.terminate())
        check("terminate 释放工具与 HTTP 会话", len(host_ctx.tool_manager.funcs) == 0)
    except Exception as exc:  # noqa: BLE001
        check("真实 Context 子类实例化插件", False, f"{type(exc).__name__}: {exc}")

    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
