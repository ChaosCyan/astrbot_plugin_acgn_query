"""WebUI 控制台后端测试：全量配置编辑 + 用户登录信息管理。

覆盖 core/console.py、webui.py 新路由、以及 Dashboard 前端静态完整性。
不访问网络；使用 test_v14_features.py 的 FakeContext / FakeBgm / VEvent。
"""

from __future__ import annotations

import asyncio
import copy
import importlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_v14_features as v14  # noqa: E402

PACKAGE = v14.PACKAGE
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
DASHBOARD_DIR = PLUGIN_ROOT / "views" / "dashboard"
base = v14.base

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


def run(coro):
    return asyncio.run(coro)


async def _collect(agen):
    return [item async for item in agen]


class FakeWebRequest:
    """模拟 astrbot.api.web.request（仅测试用）。"""

    def __init__(self, method="GET", payload=None):
        self.method = method
        self.payload = payload or {}

    async def json(self, default=None):
        return self.payload if self.payload is not None else (default or {})


def make_plugin():
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    ctx = v14.FakeContext()
    config = base.AstrBotConfig(copy.deepcopy(v14.CONFIG))
    plugin = main_mod.AcgnQueryPlugin(ctx, config)
    return plugin, ctx, config, main_mod


def test_schema_coverage() -> None:
    print("\n[1] 配置 schema 全覆盖 & secret 不回显")
    console = importlib.import_module(f"{PACKAGE}.core.console")
    plugin, ctx, config, _ = make_plugin()
    payload = console.build_config_payload(plugin)
    schema = json.loads((PLUGIN_ROOT / "config.schema.json").read_text(encoding="utf-8"))

    expected_paths = ["enable"]
    for key, spec in schema.items():
        if key == "enable":
            continue
        expected_paths.extend(f"{key}.{sub}" for sub in spec["items"])

    got_paths = [field["path"] for group in payload["groups"] for field in group["fields"]]
    check("动态表单字段数 29", payload["field_count"] == 29, str(payload["field_count"]))
    check(
        "所有 schema 配置项都被覆盖",
        sorted(got_paths) == sorted(expected_paths),
        str(set(expected_paths) - set(got_paths)),
    )
    check("分组数 8", len(payload["groups"]) == 8, str([g["key"] for g in payload["groups"]]))
    check(
        "分组顺序/图标",
        [g["key"] for g in payload["groups"]]
        == [
            "general",
            "network",
            "bangumi",
            "moegirl",
            "anilist",
            "trace_moe",
            "subscriptions",
            "reply",
        ],
        str([g["key"] for g in payload["groups"]]),
    )
    by_path = {f["path"]: f for g in payload["groups"] for f in g["fields"]}
    check(
        "布尔字段带 value",
        by_path["enable"]["type"] == "bool" and by_path["enable"]["value"] is True,
    )
    check(
        "整数字段带 slider",
        by_path["network.timeout"]["slider"]["min"] == 5
        and by_path["network.timeout"]["value"] == 20,
    )
    check(
        "下拉字段带选项/副标题",
        by_path["reply.render_mode"]["options"] == ["图片卡片", "自动", "纯文本"]
        and len(by_path["reply.render_mode"]["subtitles"]) == 3,
    )
    check("默认值来自 schema", by_path["reply.card_quality"]["value"] == 92)
    check(
        "账号/展示字段有 hint",
        bool(by_path["network.proxy"]["hint"]) and bool(by_path["bangumi.access_token"]["hint"]),
    )
    check(
        "secret 字段不回显明文",
        by_path["bangumi.access_token"]["has_value"] is False
        and by_path["bangumi.access_token"]["value"] == "",
        str(by_path["bangumi.access_token"]),
    )

    # 已设置 token 时只显示 has_value，不返回明文
    config["bangumi"]["access_token"] = "very-secret-token-XYZ"
    payload2 = console.build_config_payload(plugin)
    by_path2 = {f["path"]: f for g in payload2["groups"] for f in g["fields"]}
    check("已设置 token 时 has_value=True", by_path2["bangumi.access_token"]["has_value"] is True)
    check(
        "配置接口响应不含 token 明文",
        "very-secret-token-XYZ" not in json.dumps(payload2, ensure_ascii=False),
    )


def test_validation() -> None:
    print("\n[2] 配置校验（类型/范围/选项/时间/secret）")
    console = importlib.import_module(f"{PACKAGE}.core.console")
    v = console.validate_config_updates

    updates, errors = v({"values": {"network.timeout": "30", "anilist.enable": "false"}})
    check(
        "字符串数字转 int / 字符串布尔转 bool",
        updates == {"network.timeout": 30, "anilist.enable": False} and not errors,
        str((updates, errors)),
    )
    updates, errors = v({"values": {"network.timeout": 999, "bangumi.search_limit": 0}})
    check(
        "slider 越界自动 clamp",
        updates["network.timeout"] == 60 and updates["bangumi.search_limit"] == 1,
        str(updates),
    )
    _, errors = v({"values": {"network.timeout": 3.5}})
    check("非整数拒绝", bool(errors) and "整数" in errors[0], str(errors))
    _, errors = v({"values": {"network.timeout": True}})
    check("bool 当 int 拒绝", bool(errors))
    _, errors = v({"values": {"reply.render_mode": "不存在的模式"}})
    check("非法选项拒绝", bool(errors) and "选项" in errors[0], str(errors))
    _, errors = v({"values": {"unknown.key": 1}})
    check("未知配置项拒绝", bool(errors) and "未知配置项" in errors[0], str(errors))
    _, errors = v({"values": {"enable": "maybe"}})
    check("非法布尔拒绝", bool(errors))

    updates, errors = v({"values": {"subscriptions.default_time": "8:5"}})
    check(
        "default_time 规范为 HH:MM",
        updates.get("subscriptions.default_time") == "08:05" and not errors,
        str((updates, errors)),
    )
    _, errors = v({"values": {"subscriptions.default_time": "25:00"}})
    check("非法 default_time 拒绝", bool(errors), str(errors))

    updates, errors = v({"values": {"bangumi.access_token": "   "}})
    check("secret 留空不更新", updates == {} and not errors, str((updates, errors)))
    updates, errors = v({"values": {"bangumi.access_token": " new-token "}})
    check("secret 新值 trim", updates == {"bangumi.access_token": "new-token"} and not errors)
    updates, errors = v({"clear": ["bangumi.access_token"]})
    check(
        "secret 可清除",
        updates == {"bangumi.access_token": ""} and not errors,
        str((updates, errors)),
    )
    _, errors = v({"clear": ["network.proxy"]})
    check("非 secret 不允许 clear", bool(errors))
    updates, errors = v({"values": {"network.proxy": " http://127.0.0.1:7890 "}})
    check("proxy 去空白", updates.get("network.proxy") == "http://127.0.0.1:7890")
    updates, errors = v({"values": {"network.user_agent": "MyUA"}})
    check("普通字符串原样", updates.get("network.user_agent") == "MyUA")


def test_apply_config() -> None:
    print("\n[3] 保存配置热生效 / 回滚")
    console = importlib.import_module(f"{PACKAGE}.core.console")
    plugin, ctx, config, main_mod = make_plugin()

    ok, errors = run(
        console.apply_config_updates(
            plugin,
            {
                "values": {
                    "network.timeout": 25,
                    "reply.render_mode": "纯文本",
                    "anilist.enable": False,
                    "trace_moe.enable": False,
                    "subscriptions.default_time": "7:5",
                }
            },
        )
    )
    check("保存成功", ok and not errors, str(errors))
    check(
        "config 已写入",
        plugin.config["network"]["timeout"] == 25
        and plugin.config["reply"]["render_mode"] == "纯文本",
    )
    check(
        "_apply_config 已应用",
        plugin._summary.get("render_mode") == "纯文本"
        and plugin.anilist is None
        and plugin.tracemoe is None,
    )
    check(
        "default_time 归一化并生效",
        plugin.config["subscriptions"]["default_time"] == "07:05"
        and plugin._summary.get("digest_time") == "07:05",
    )
    check("tools 重新注册", len(plugin._tool_names) == 9, str(plugin._tool_names))

    # 回滚：save_config 抛异常时恢复旧配置且不损坏运行状态
    before = copy.deepcopy(dict(plugin.config))
    original_saver = plugin.config.save_config
    plugin.config.save_config = lambda: (_ for _ in ()).throw(RuntimeError("disk full"))
    ok, errors = run(console.apply_config_updates(plugin, {"values": {"network.timeout": 50}}))
    check("save_config 失败返回错误", not ok and any("disk full" in e for e in errors), str(errors))
    check("失败后内存配置回滚", plugin.config["network"]["timeout"] == before["network"]["timeout"])
    check(
        "失败后运行状态保持旧值",
        plugin._summary.get("timeout") == before["network"]["timeout"],
        str(plugin._summary.get("timeout")),
    )
    plugin.config.save_config = original_saver

    ok, _ = run(console.apply_config_updates(plugin, {"values": {"enable": True}}))
    check("无变化也可重复保存", ok)

    # 非法提交不写入
    ok, errors = run(console.apply_config_updates(plugin, {"values": {"network.timeout": "oops"}}))
    check(
        "非法提交被拒绝且不修改配置",
        not ok and errors and plugin.config["network"]["timeout"] == before["network"]["timeout"],
    )


def test_accounts() -> None:
    print("\n[4] 用户登录信息管理（列表/绑定/刷新/退出/清缓存；远端为准 + 账号页轻量计数）")
    console = importlib.import_module(f"{PACKAGE}.core.console")
    http_mod = importlib.import_module(f"{PACKAGE}.core.http")
    plugin, ctx, config, _ = make_plugin()
    bgm = v14.FakeBgm()
    plugin.bangumi = bgm

    res = run(console.bind_account(plugin, "aiocqhttp:alice", "valid-token"))
    check(
        "管理员绑定成功",
        "已为 aiocqhttp:alice 绑定" in res["message"]
        and res["account"]["nickname"] == "测试员"
        and "已从 Bangumi 拉取收藏 1 条" in res["message"],
        res["message"],
    )
    check(
        "绑定后自动拉取收藏（不是推送本地）",
        res["account"]["shelf_total"] == 1
        and res["account"]["last_sync_at"] > 0
        and res["sync"]["remote_total"] == 1
        and not bgm.post_calls,
        str(res["account"]),
    )
    check("绑定响应不含令牌", "valid-token" not in json.dumps(res, ensure_ascii=False))
    check(
        "账号确实保存到 storage",
        run(plugin.userdata.get_account("aiocqhttp:alice"))["access_token"] == "valid-token",
    )
    check(
        "账号保存 Bangumi 资料（头像/签名，用于个人主页）",
        run(plugin.userdata.get_account("aiocqhttp:alice")).get("sign") == "看番，然后写代码。",
    )

    res2 = run(console.bind_account(plugin, "telegram:bob", "valid-token"))
    check(
        "多用户可分别绑定",
        res2["account"]["platform"] == "telegram" and res2["account"]["sender_id"] == "bob",
    )
    check("绑定操作会全量拉取收藏", bgm.fetch_all_calls == 2 and bgm.collection_total_calls == 0)

    listing = run(console.list_accounts(plugin))
    check("账号列表总数 2", listing["total"] == 2 and len(listing["accounts"]) == 2, str(listing))
    check("账号列表书架合计", listing["shelf_total"] == 2 and listing["dirty_total"] == 0)
    check(
        "列表不含 access_token 字段", all("access_token" not in row for row in listing["accounts"])
    )
    check("列表响应不含令牌明文", "valid-token" not in json.dumps(listing, ensure_ascii=False))

    # WebUI 加载账号页：refresh=True → 每个账号仅 1 次轻量请求读取远端收藏总数
    bgm.collections[60001] = bgm._raw(60001, status=1, rate=0)
    fetch_before = bgm.fetch_all_calls
    total_before = bgm.collection_total_calls
    live_listing = run(console.list_accounts(plugin, refresh=True))
    check("账号页实时拉取：live=True", live_listing.get("live") is True)
    check(
        "账号页实时显示远端总数（含远端新增）",
        live_listing["shelf_total"] == 4
        and all(
            row["shelf_total"] == 2 and row["remote_total"] == 2 for row in live_listing["accounts"]
        ),
        str([row["shelf_total"] for row in live_listing["accounts"]]),
    )
    check(
        "账号页轻量计数：每账号 1 次请求、不全量翻页",
        bgm.collection_total_calls == total_before + 2 and bgm.fetch_all_calls == fetch_before,
        f"total_calls={bgm.collection_total_calls - total_before} fetch_all={bgm.fetch_all_calls - fetch_before}",
    )
    check(
        "实时列表无 dirty/待同步语义",
        live_listing.get("dirty_total") == 0
        and all(row.get("dirty") == 0 for row in live_listing["accounts"]),
    )

    # 错误输入
    try:
        run(console.bind_account(plugin, "badkey", "valid-token"))
        check("非法 user_key 被拒", False)
    except ValueError as exc:
        check("非法 user_key 被拒", "平台:发送者ID" in str(exc), str(exc))
    try:
        run(console.bind_account(plugin, "aiocqhttp:carol", "bad-token"))
        check("无效令牌被拒", False)
    except Exception as exc:  # noqa: BLE001
        check("无效令牌被拒", "401" in str(exc), str(exc))
    check("无效令牌未保存账号", run(plugin.userdata.get_account("aiocqhttp:carol")) is None)

    # 刷新收藏：远端新增 → 单向拉取；不推送任何修改
    bgm.collections[60002] = bgm._raw(60002, status=2, rate=6)
    posts_before = len(bgm.post_calls)
    patches_before = len(bgm.patch_calls)
    sync_res = run(console.sync_account(plugin, "aiocqhttp:alice"))
    check(
        "管理员触发刷新：单向拉取远端新增",
        sync_res["account"]["shelf_total"] == 3
        and sync_res["sync"]["remote_total"] == 3
        and "已从 Bangumi 刷新收藏" in sync_res["message"],
        str(sync_res)[:240],
    )
    check(
        "刷新只拉取不推送",
        len(bgm.post_calls) == posts_before and len(bgm.patch_calls) == patches_before,
    )
    check("刷新更新时间", sync_res["account"]["last_sync_at"] > 0)

    # 拉取失败：列表保留缓存 + 标记 sync_error；手动刷新报可读错误
    original_total = bgm.get_user_collection_total

    async def _boom(*args, **kwargs):
        raise http_mod.HttpError("模拟离线", status=503)

    bgm.get_user_collection_total = _boom
    degraded = run(console.list_accounts(plugin, refresh=True))
    check(
        "账号页计数拉取失败保留缓存并标记 sync_error",
        degraded["total"] == 2
        and degraded["shelf_total"] == 4
        and degraded.get("live") is False
        and degraded.get("failed_count") == 2
        and all("模拟离线" in row["sync_error"] for row in degraded["accounts"]),
        str(degraded)[:260],
    )
    bgm.get_user_collection_total = original_total
    original_fetch = bgm.fetch_all_user_collections_with_total
    bgm.fetch_all_user_collections_with_total = _boom
    try:
        run(console.sync_account(plugin, "aiocqhttp:alice"))
        check("刷新失败返回可读错误", False)
    except ValueError as exc:
        check(
            "刷新失败返回可读错误",
            "从 Bangumi 刷新收藏失败" in str(exc) and "模拟离线" in str(exc),
            str(exc),
        )
    bgm.fetch_all_user_collections_with_total = original_fetch

    # 清除缓存：只清本地缓存，账号保留；下次加载自动从远端重新拉取
    cleared = run(console.clear_user_shelf(plugin, "aiocqhttp:alice"))
    check(
        "清除缓存提示（非清空远端）",
        "已清除" in cleared["message"]
        and "缓存" in cleared["message"]
        and "重新拉取" in cleared["message"],
    )
    check("清除后账号仍在", run(plugin.userdata.get_account("aiocqhttp:alice")) is not None)
    check(
        "清除后本地缓存为空", len(run(plugin.userdata.get_shelf("aiocqhttp:alice"))["items"]) == 0
    )
    refetched = run(console.list_accounts(plugin, refresh=True))
    alice_refetched = next(
        row for row in refetched["accounts"] if row["user_key"] == "aiocqhttp:alice"
    )
    check(
        "清除缓存后账号页仍显示远端总数（轻量计数，不重建全量缓存）",
        alice_refetched["shelf_total"] == 3
        and len(run(plugin.userdata.get_shelf("aiocqhttp:alice"))["items"]) == 0,
        str([(r["sender_id"], r["shelf_total"]) for r in refetched["accounts"]]),
    )

    # 全量刷新会重建缓存（用户 /书架、/我的、WebUI「刷新收藏」走这条路径）
    repopulated = run(console.sync_account(plugin, "aiocqhttp:alice"))
    before_shelf = len(run(plugin.userdata.get_shelf("aiocqhttp:alice"))["items"])
    check(
        "全量刷新（刷新收藏）重建缓存",
        repopulated["account"]["shelf_total"] == 3 and before_shelf == 3,
        str(repopulated["account"]),
    )

    # 退出登录：删除账号并清除缓存（不再保留本地方向的书架）
    out = run(console.logout_account(plugin, "aiocqhttp:alice"))
    check("退出登录提示", "已退出" in out["message"] and "缓存已清除" in out["message"])
    check("退出后账号删除", run(plugin.userdata.get_account("aiocqhttp:alice")) is None)
    check(
        "退出后本地缓存清除（远端收藏不受影响）",
        len(run(plugin.userdata.get_shelf("aiocqhttp:alice"))["items"]) == 0
        and before_shelf > 0
        and len([row for row in bgm.collections.values() if row]) >= 3,
    )
    try:
        run(console.logout_account(plugin, "aiocqhttp:alice"))
        check("重复退出提示未找到", False)
    except ValueError as exc:
        check("重复退出提示未找到", "未找到" in str(exc))
    check("账号总数回到 1", run(console.list_accounts(plugin))["total"] == 1)


def test_subscriptions_console() -> None:
    print("\n[4b] WebUI 逐会话订阅管理")
    console = importlib.import_module(f"{PACKAGE}.core.console")
    digest_mod = importlib.import_module(f"{PACKAGE}.core.digest")
    plugin, ctx, config, _ = make_plugin()
    storage = ctx.storage
    store = digest_mod.SubscriptionStore(storage)

    check(
        "群聊 unified_msg_origin 推导 scope",
        console.derive_scope_from_session("aiocqhttp:GroupMessage:555") == "group:aiocqhttp:555",
    )
    check(
        "私聊 unified_msg_origin 保持 scope",
        console.derive_scope_from_session("aiocqhttp:FriendMessage:u1")
        == "aiocqhttp:FriendMessage:u1",
    )
    check("已是 scope 原样保留", console.derive_scope_from_session("group:x:y") == "group:x:y")
    check("空 session 返回空", console.derive_scope_from_session("  ") == "")

    run(
        store.save(
            "group:aiocqhttp:555",
            {
                "session": "aiocqhttp:GroupMessage:555",
                "time": "09:15",
                "enabled": True,
                "last_date": "2026-12-24",
                "owner": "aiocqhttp:u1",
                "updated_at": 1700000000,
            },
        )
    )
    run(
        store.save(
            "aiocqhttp:FriendMessage:u2",
            {
                "session": "aiocqhttp:FriendMessage:u2",
                "time": "21:00",
                "enabled": False,
                "last_date": "",
                "owner": "aiocqhttp:u2",
                "updated_at": 1700000100,
            },
        )
    )
    listed = run(console.list_subscriptions(plugin))
    check(
        "订阅列表包含关闭记录",
        listed["total"] == 2 and listed["enabled"] == 1 and listed["disabled"] == 1,
        str(listed),
    )
    check(
        "订阅默认时间/全局状态",
        listed["default_time"] == "08:30" and listed["global_enabled"] is True,
    )
    by_scope = {row["scope"]: row for row in listed["subscriptions"]}
    group_row = by_scope.get("group:aiocqhttp:555") or {}
    private_row = by_scope.get("aiocqhttp:FriendMessage:u2") or {}
    check(
        "群聊标签/平台",
        group_row.get("session_label") == "群聊 · 555"
        and group_row.get("session_type") == "group"
        and group_row.get("platform") == "aiocqhttp",
    )
    check(
        "私聊标签/平台",
        private_row.get("session_label") == "私聊 · u2"
        and private_row.get("session_type") == "private",
    )
    check(
        "订阅列表含时间/上次推送/owner",
        group_row.get("time") == "09:15"
        and group_row.get("last_date") == "2026-12-24"
        and group_row.get("owner") == "aiocqhttp:u1",
    )
    check("订阅列表无令牌字段", "access_token" not in json.dumps(listed, ensure_ascii=False))

    # 更新已有会话：改时间 + 关闭；last_date 保留
    res = run(
        console.save_subscription(
            plugin,
            {"scope": "group:aiocqhttp:555", "enabled": False, "time": "7:05"},
        )
    )
    check(
        "保存已有订阅成功",
        "已保存会话订阅" in res["message"]
        and res["subscription"]["time"] == "07:05"
        and res["subscription"]["enabled"] is False,
        str(res),
    )
    rec = run(store.get("group:aiocqhttp:555"))
    check(
        "关闭保留 time/last_date/session",
        rec["enabled"] is False
        and rec["time"] == "07:05"
        and rec["last_date"] == "2026-12-24"
        and rec["session"] == "aiocqhttp:GroupMessage:555",
    )
    check(
        "关闭后订阅计数减 1",
        plugin._summary.get("subscription_count") == 0,
        str(plugin._summary.get("subscription_count")),
    )
    res = run(
        console.save_subscription(
            plugin, {"scope": "group:aiocqhttp:555", "enabled": True, "time": "8:5"}
        )
    )
    check(
        "重新开启并规范时间",
        res["subscription"]["enabled"] is True and res["subscription"]["time"] == "08:05",
    )
    check("重新开启后订阅计数 1", plugin._summary.get("subscription_count") == 1)

    # 新增：按 unified_msg_origin 自动推导 scope
    res = run(
        console.save_subscription(
            plugin,
            {"session": "telegram:GroupMessage:999", "time": "10:30", "enabled": True},
        )
    )
    check(
        "新增订阅成功",
        "已新增会话订阅" in res["message"] and res["subscription"]["scope"] == "group:telegram:999",
        str(res),
    )
    rec_new = run(store.get("group:telegram:999"))
    check(
        "新增记录字段完整",
        rec_new
        and rec_new["session"] == "telegram:GroupMessage:999"
        and rec_new["time"] == "10:30"
        and rec_new["enabled"] is True
        and rec_new["last_date"] == "",
    )
    listed2 = run(console.list_subscriptions(plugin))
    check(
        "新增后订阅总数 3",
        listed2["total"] == 3 and listed2["enabled"] == 2 and listed2["disabled"] == 1,
        str(listed2),
    )

    # 显式 scope：新增订阅不信任客户端 scope，统一由 session 推导；
    # scope 字段仅用于定位既有订阅。
    res = run(
        console.save_subscription(
            plugin,
            {
                "session": "aiocqhttp:GroupMessage:777",
                "scope": "group:aiocqhttp:999",
                "time": "11:00",
                "enabled": True,
            },
        )
    )
    check(
        "新增订阅忽略客户端显式 scope，按 session 推导规范 scope",
        res["subscription"]["scope"] == "group:aiocqhttp:777"
        and run(store.get("group:aiocqhttp:777")) is not None
        and run(store.get("group:aiocqhttp:999")) is None
        and run(store.get("group:aiocqhttp:777"))["session"] == "aiocqhttp:GroupMessage:777",
        str(res)[:240],
    )

    # 已有记录：scope 仍可用于定位并更新（WebUI 行内保存走这条路径）
    res = run(
        console.save_subscription(
            plugin,
            {"scope": "group:aiocqhttp:777", "enabled": False, "time": "11:30"},
        )
    )
    rec = run(store.get("group:aiocqhttp:777")) or {}
    check(
        "已有记录可用 scope 定位更新",
        res["subscription"]["scope"] == "group:aiocqhttp:777"
        and rec.get("enabled") is False
        and rec.get("time") == "11:30",
        str(res)[:240],
    )

    # 校验错误
    try:
        run(console.save_subscription(plugin, {"scope": "group:aiocqhttp:555", "time": "25:00"}))
        check("非法时间拒绝", False)
    except ValueError as exc:
        check("非法时间拒绝", "HH:MM" in str(exc), str(exc))
    try:
        run(console.save_subscription(plugin, {"session": "bad-format", "time": "09:00"}))
        check("非法会话标识拒绝", False)
    except ValueError as exc:
        check("非法会话标识拒绝", "unified_msg_origin" in str(exc), str(exc))
    try:
        run(
            console.save_subscription(
                plugin, {"scope": "group:none:000", "enabled": True, "time": "09:00"}
            )
        )
        check("未知 scope 无 session 拒绝", False)
    except ValueError as exc:
        check("未知 scope 无 session 拒绝", "未找到该订阅记录" in str(exc), str(exc))
    try:
        run(console.delete_subscription(plugin, "group:none:000"))
        check("删除未知订阅拒绝", False)
    except ValueError as exc:
        check("删除未知订阅拒绝", "未找到该订阅记录" in str(exc))

    # 移除记录
    before_count = plugin._summary.get("subscription_count")
    out = run(console.delete_subscription(plugin, "group:telegram:999"))
    check("移除订阅提示", "已移除该会话的订阅记录" in out["message"])
    check("移除后 storage 记录消失", run(store.get("group:telegram:999")) is None)
    check(
        "移除后订阅计数减少", plugin._summary.get("subscription_count") == (before_count or 0) - 1
    )

    # 全局开关关闭时的提示数据
    plugin._summary["subscriptions_enabled"] = False
    listed3 = run(console.list_subscriptions(plugin))
    check("全局关闭状态返回 global_enabled=False", listed3["global_enabled"] is False)
    plugin._summary["subscriptions_enabled"] = True

    # Web API handler
    webui = importlib.import_module(f"{PACKAGE}.webui")
    original_request = webui._web_request
    try:
        webui._web_request = FakeWebRequest(method="GET")
        data = run(plugin.web_api_subscriptions())
        check(
            "web_api_subscriptions 返回列表",
            isinstance(data, dict) and "subscriptions" in data and data["total"] >= 2,
        )
        webui._web_request = FakeWebRequest(
            method="POST",
            payload={
                "action": "save",
                "scope": "group:aiocqhttp:555",
                "enabled": False,
                "time": "06:45",
            },
        )
        res = run(plugin.web_api_subscription_action())
        check(
            "web_api_subscription_action save",
            res.get("ok") is True and res.get("subscription", {}).get("time") == "06:45",
            str(res)[:160],
        )
        webui._web_request = FakeWebRequest(
            method="POST",
            payload={
                "action": "save",
                "session": "aiocqhttp:GroupMessage:321",
                "time": "12:00",
                "enabled": True,
            },
        )
        res = run(plugin.web_api_subscription_action())
        check(
            "web_api_subscription_action create",
            res.get("ok") is True and run(store.get("group:aiocqhttp:321")) is not None,
        )
        webui._web_request = FakeWebRequest(
            method="POST", payload={"action": "delete", "scope": "group:aiocqhttp:321"}
        )
        res = run(plugin.web_api_subscription_action())
        check(
            "web_api_subscription_action delete",
            res.get("ok") is True and run(store.get("group:aiocqhttp:321")) is None,
        )
        webui._web_request = FakeWebRequest(
            method="POST", payload={"action": "explode", "scope": "x"}
        )
        res = run(plugin.web_api_subscription_action())
        check(
            "未知订阅操作返回 error",
            res.get("status") == "error" and "不支持" in res.get("message", ""),
            str(res),
        )
        webui._web_request = FakeWebRequest(
            method="POST",
            payload={"action": "save", "scope": "group:aiocqhttp:555", "time": "99:99"},
        )
        res = run(plugin.web_api_subscription_action())
        check(
            "订阅时间错误返回 400 结构",
            res.get("status") == "error" and "HH:MM" in res.get("message", ""),
            str(res),
        )
    finally:
        webui._web_request = original_request


def test_web_api_routes() -> None:
    print("\n[5] Web API 路由与 handler")
    webui = importlib.import_module(f"{PACKAGE}.webui")
    plugin, ctx, config, main_mod = make_plugin()
    prefix = f"/{main_mod.PLUGIN_NAME}"
    check("注册 config 路由", prefix + "/config" in ctx.routes, str(list(ctx.routes)))
    check(
        "config 路由支持 GET+POST",
        ctx.routes.get(prefix + "/config", {}).get("methods") == ["GET", "POST"],
    )
    check(
        "注册 accounts 路由",
        prefix + "/accounts" in ctx.routes
        and ctx.routes[prefix + "/accounts"]["methods"] == ["GET"],
    )
    check(
        "注册 accounts/action 路由",
        prefix + "/accounts/action" in ctx.routes
        and ctx.routes[prefix + "/accounts/action"]["methods"] == ["POST"],
    )
    check(
        "注册 subscriptions 路由",
        prefix + "/subscriptions" in ctx.routes
        and ctx.routes[prefix + "/subscriptions"]["methods"] == ["GET"],
    )
    check(
        "注册 subscriptions/action 路由",
        prefix + "/subscriptions/action" in ctx.routes
        and ctx.routes[prefix + "/subscriptions/action"]["methods"] == ["POST"],
    )
    check(
        "注册 status/check 路由仍保留",
        prefix + "/status" in ctx.routes and prefix + "/check" in ctx.routes,
    )

    original_request = webui._web_request
    try:
        webui._web_request = None
        data = run(plugin.web_api_config())
        check(
            "GET config 返回动态表单",
            isinstance(data, dict)
            and len(data.get("groups", [])) == 8
            and data.get("field_count") == 29,
        )

        # POST config
        webui._web_request = FakeWebRequest(
            method="POST",
            payload={"values": {"network.timeout": 22, "reply.render_mode": "自动"}},
        )
        res = run(plugin.web_api_config())
        check(
            "POST config 保存成功",
            isinstance(res, dict)
            and res.get("ok") is True
            and res.get("message") == "配置已保存并生效",
            str(res)[:120],
        )
        check("POST config 返回新的表单数据", res.get("config", {}).get("field_count") == 29)
        check(
            "POST config 已应用",
            plugin._summary.get("timeout") == 22
            and plugin.config["reply"]["render_mode"] == "自动",
        )

        # POST config 校验失败
        webui._web_request = FakeWebRequest(
            method="POST", payload={"values": {"network.timeout": "bad"}}
        )
        res = run(plugin.web_api_config())
        check(
            "POST config 校验失败返回 error 结构",
            isinstance(res, dict)
            and res.get("status") == "error"
            and "整数" in res.get("message", ""),
            str(res),
        )

        # 为账号测试替换假 Bangumi
        bgm = v14.FakeBgm()
        plugin.bangumi = bgm
        webui._web_request = FakeWebRequest(
            method="POST",
            payload={"action": "bind", "user_key": "aiocqhttp:alice", "token": "valid-token"},
        )
        res = run(plugin.web_api_account_action())
        check(
            "POST accounts/action bind 成功",
            isinstance(res, dict)
            and res.get("ok") is True
            and res.get("account", {}).get("nickname") == "测试员",
            str(res)[:160],
        )
        check("bind 响应无 token", "valid-token" not in json.dumps(res, ensure_ascii=False))
        check("bind 后列表可读", run(plugin.web_api_accounts())["total"] == 1)

        webui._web_request = FakeWebRequest(
            method="POST", payload={"action": "sync", "user_key": "aiocqhttp:alice"}
        )
        res = run(plugin.web_api_account_action())
        check("POST accounts/action sync 成功", res.get("ok") is True and "sync" in res)

        webui._web_request = FakeWebRequest(
            method="POST", payload={"action": "logout", "user_key": "aiocqhttp:alice"}
        )
        res = run(plugin.web_api_account_action())
        check("POST accounts/action logout 成功", res.get("ok") is True)
        check("logout 后列表为空", run(plugin.web_api_accounts())["total"] == 0)

        webui._web_request = FakeWebRequest(
            method="POST", payload={"action": "hack", "user_key": "aiocqhttp:alice"}
        )
        res = run(plugin.web_api_account_action())
        check(
            "未知 action 返回 error",
            res.get("status") == "error" and "不支持" in res.get("message", ""),
            str(res),
        )

        webui._web_request = FakeWebRequest(
            method="POST", payload={"action": "bind", "user_key": "bad", "token": "x"}
        )
        res = run(plugin.web_api_account_action())
        check(
            "bind 参数错误返回 error",
            res.get("status") == "error" and "用户标识格式" in res.get("message", ""),
            str(res),
        )
    finally:
        webui._web_request = original_request


def test_frontend_static() -> None:
    print("\n[6] Dashboard 前端静态完整性")
    html = (DASHBOARD_DIR / "index.html").read_text(encoding="utf-8")
    js = (DASHBOARD_DIR / "app.js").read_text(encoding="utf-8")
    css = (DASHBOARD_DIR / "style.css").read_text(encoding="utf-8")

    ids_in_js = set(re.findall(r'\$\("([a-zA-Z0-9_-]+)"\)', js))
    ids_in_html = set(re.findall(r'\bid="([a-zA-Z0-9_-]+)"', html))
    missing = sorted(ids_in_js - ids_in_html)
    check("app.js 引用的所有 id 都存在于 HTML", not missing, str(missing))
    check(
        "存在配置表单容器",
        'id="config-form"' in html and 'id="config-save"' in html and 'id="config-reset"' in html,
    )
    check(
        "存在用户账号容器",
        'id="accounts-list"' in html
        and 'id="accounts-empty"' in html
        and 'id="account-form"' in html,
    )
    check(
        "存在四标签导航",
        all(
            f'data-tab="{tab}"' in html
            for tab in ("overview", "config", "subscriptions", "accounts")
        ),
    )
    check(
        "存在逐会话订阅管理容器",
        'id="subscriptions-list"' in html
        and 'id="subscription-form"' in html
        and 'id="subscription-session"' in html
        and 'id="subscriptions-empty"' in html,
    )
    metadata_text = (PLUGIN_ROOT / "metadata.yaml").read_text(encoding="utf-8")
    view_block = metadata_text.split("views:", 1)[-1]
    view_title = re.search(r"^\s*title:\s*(.+?)\s*$", view_block, re.M)
    check(
        "控制台视图标题使用插件名（不是「控制台」）",
        view_title is not None
        and view_title.group(1).strip() == "我是冻鳗糕手"
        and "title: 控制台" not in metadata_text,
        view_title.group(1) if view_title else "missing",
    )
    check(
        "保留既有 E2E 选择器",
        all(
            f'id="{x}"' in html
            for x in (
                "plugin-name",
                "version",
                "banner",
                "sources",
                "features",
                "config",
                "session",
                "tools",
                "tool-count",
            )
        ),
    )
    check(
        "JS 调用 config/accounts/subscriptions API",
        'apiGet("config")' in js
        and 'apiGet("accounts")' in js
        and 'apiGet("subscriptions")' in js
        and 'apiPost("config"' in js
        and 'apiPost("accounts/action"' in js
        and 'apiPost("subscriptions/action"' in js,
    )
    check(
        "JS 渲染逐会话订阅开关/时间/保存/移除",
        "subscription-card" in js
        and 'dataset.role = "enabled"' in js
        and 'dataset.role = "time"' in js
        and "data-sub-action" in js
        and "subscriptions/action" in js,
    )
    check(
        "自定义确认弹窗替代 window.confirm（iframe 安全）",
        all(
            f'id="{x}"' in html
            for x in (
                "confirm-modal",
                "confirm-title",
                "confirm-message",
                "confirm-ok",
                "confirm-cancel",
            )
        )
        and "function confirmDialog(" in js
        and "settleConfirm(" in js
        and "bindConfirmModal" in js
        and "window.confirm(" not in js
        and "页面资源版本不一致" in js,
    )
    check(
        "订阅移除 / 账号退出与清缓存均走自定义确认弹窗",
        js.count("await confirmDialog(") >= 3
        and "移除该会话的订阅记录" in js
        and "清除本地收藏缓存" in js
        and "退出 Bangumi 登录" in js,
    )
    check(
        "自定义确认弹窗样式齐全",
        ".confirm-backdrop" in css
        and ".confirm-dialog" in css
        and ".confirm-actions" in css
        and "confirm-ok" in html
        and 'role="dialog"' in html
        and 'aria-modal="true"' in html,
    )
    check(
        "账号页改为远端为准文案（无待同步/清空书架旧按钮）",
        "待同步" not in html
        and "待同步" not in js
        and "立即同步" not in html
        and "清空书架" not in html
        and "刷新收藏" in js
        and "清除缓存" in js
        and "总数已从 Bangumi 实时获取" in js
        and "上次完整拉取" in js,
    )
    check(
        "JS 渲染全部动态字段",
        "field.path" in js
        and "field.secret" in js
        and "field.slider" in js
        and "field.options" in js,
    )
    check(
        "JS 支持删除/绑定/同步/清空操作",
        all(a in js for a in ('"logout"', '"clear_shelf"', '"sync"', '"bind"')),
    )
    check(
        "JS 不渲染令牌字段（仅配置路径可出现）",
        "account.access_token" not in js
        and "accessToken" not in js
        and "access_token" not in html
        and "bangumi.access_token" in js,
    )
    check(
        "样式含毛玻璃/渐变现代视觉",
        "backdrop-filter" in css and "linear-gradient" in css and ".stats-grid" in css,
    )
    check(
        "样式含暗色主题", 'html[data-theme="dark"]' in css and "prefers-color-scheme: dark" in css
    )
    check(
        "样式含响应式布局",
        "@media (max-width: 980px)" in css and "@media (max-width: 720px)" in css,
    )
    check(
        "样式覆盖配置/账号/开关/滑块组件",
        all(
            cls in css
            for cls in (
                ".group-card",
                ".field",
                ".switch",
                ".account-card",
                ".secret-row",
                ".range-row",
                ".subscription-card",
                ".subscription-body",
                ".subscription-time",
            )
        ),
    )
    check(
        "无外部 CDN 依赖",
        "https://cdn" not in html and "fonts.googleapis" not in html and "unpkg.com" not in html,
    )
    check(
        "HTML 保留四源页脚链接",
        all(
            f'id="{x}"' in html
            for x in ("link-moegirl", "link-bangumi", "link-anilist", "link-trace")
        ),
    )
    check(
        "外部地址改为可选中文本 + 复制按钮（不依赖 target=_blank）",
        'target="_blank"' not in html
        and all(
            f'data-copy-target="{x}"' in html
            for x in (
                "link-moegirl",
                "link-bangumi",
                "link-anilist",
                "link-trace",
                "token-url",
                "github-url",
            )
        )
        and 'id="token-url"' in html
        and 'id="github-url"' in html
        and "navigator.clipboard" in js
        and "execCommand" in js
        and "copyToClipboard" in js
        and "data-copy-target" in js,
    )
    check(
        "复制/短 URL 样式存在",
        ".copy-btn" in css and ".url-text" in css and ".badge[hidden]" in css,
    )
    check(
        "初始激活导航 aria-current + 配置控件 aria-label",
        'class="nav-item active" data-tab="overview" aria-current="page"' in html
        and "（数值）" in js
        and 'select.setAttribute("aria-label"' in js,
    )
    check(
        "配置保存保护：保存中禁用输入 / 不提前解禁 / dirty 刷新确认 / beforeunload",
        "setConfigInputsDisabled" in js
        and "beforeunload" in js
        and "放弃未保存的修改" in js
        and "await Promise.all([loadStatus(), loadConfig(true)])" in js,
    )
    check(
        "请求竞态保护：请求序号 / in-flight 复用 / 弹窗 inert+focus trap",
        all(
            token in js
            for token in (
                "accountsRequestSeq",
                "subscriptionsRequestSeq",
                "accountsPending",
                "subscriptionsPending",
                "shell.inert = true",
                'event.key !== "Tab"',
            )
        ),
    )
    check(
        "订阅草稿保留 + busy 反馈",
        "subscriptionDrafts" in js
        and "● 未保存" in js
        and "保存中…" in js
        and "移除中…" in js
        and 'dirtyMark.dataset.role = "dirty"' in js,
    )
    check(
        "账号 live 文案按 sync_error / failed_count 显示",
        '"Bangumi 实时"' in js
        and '"部分失败"' in js
        and "rowFailures" in js
        and "failed_count" in js,
    )
    check(
        "收藏总数新文案",
        "收藏总数" in html and "收藏条目（缓存）" not in html,
    )
    check(
        "scope 字段文案：仅定位已有订阅，新增按 session 推导",
        "仅用于定位已有订阅" in html
        and "仅用于定位已有订阅" in (html[html.find("subscription-scope") :][:500])
        and "新增按会话标识自动推导" in html,
    )


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: WebUI console tests")
    print("=" * 60)
    test_schema_coverage()
    test_validation()
    test_apply_config()
    test_accounts()
    test_subscriptions_console()
    test_web_api_routes()
    test_frontend_static()
    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
