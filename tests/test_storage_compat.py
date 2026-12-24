"""AstrBot 4.30.5 存储兼容 + WebUI 错误响应回归测试。

真实 AstrBot 4.30.5 的 Context 没有 ``storage`` 属性；插件应自动改用 Star 的
``get_kv_data / put_kv_data / delete_kv_data``（PluginKVStoreMixin），并且 WebUI
的 ``error_response(message, *, status_code=...)`` 必须用关键字参数调用。
本文件覆盖：
- PluginKVStorage 的 get/set/delete/keys、索引维护、模拟重载；
- KV-only 宿主下 prefs、账号、书架、逐会话订阅（用户截图中的 default:GroupMessage:523528830）；
- 关键字 error_response 回归（订阅/配置/账号错误路径不能再变成 500）；
- 无可用存储时返回可读错误而不是 TypeError。
"""

from __future__ import annotations

import asyncio
import copy
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_v14_features as v14  # noqa: E402

PACKAGE = v14.PACKAGE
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


class NoStorageContext(v14.FakeContext):
    """模拟真实 AstrBot 4.30.5：Context 没有 storage 属性。"""

    def __init__(self):
        super().__init__()
        del self.storage


class KvPluginBase:
    """给离线插件注入真实 Star 等的 KV 三方法（插件持久化命名空间）。"""

    def _init_kv(self, kv=None):
        self._kv = kv if kv is not None else {}

    async def get_kv_data(self, key, default=None):
        return copy.deepcopy(self._kv.get(key, default))

    async def put_kv_data(self, key, value):
        self._kv[key] = copy.deepcopy(value)

    async def delete_kv_data(self, key):
        self._kv.pop(key, None)


class FakeWebRequest:
    def __init__(self, method="GET", payload=None):
        self.method = method
        self.payload = payload or {}

    async def json(self, default=None):
        return self.payload if self.payload is not None else (default or {})


def make_kv_plugin(kv=None):
    main_mod = importlib.import_module(f"{PACKAGE}.main")

    class KvPlugin(KvPluginBase, main_mod.AcgnQueryPlugin):
        def __init__(self, context, config=None):
            self._init_kv(kv)
            super().__init__(context, config)

    ctx = NoStorageContext()
    plugin = KvPlugin(ctx, copy.deepcopy(v14.CONFIG))
    return plugin, ctx


def test_kv_storage_unit() -> None:
    print("\n[1] PluginKVStorage 适配器 / 索引 / 重载")
    storage_mod = importlib.import_module(f"{PACKAGE}.core.storage")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    plugin, ctx = make_kv_plugin()

    check(
        "无 context.storage 时自动使用 KV 适配器",
        isinstance(plugin.storage, storage_mod.PluginKVStorage),
        type(plugin.storage).__name__,
    )
    check(
        "插件存储可用 / userdata.available",
        plugin.storage is not None and plugin.userdata.available,
    )
    check("真实 4.30.5 形态：context 无 storage", not hasattr(ctx, "storage"))
    check("KV 索引键未混入 keys()", run(plugin.storage.keys()) == [])

    run(plugin.storage.set("k1", {"a": 1, "中文": True}))
    run(plugin.storage.set("k2", [1, 2, 3]))
    check(
        "KV 设置后可读取（保留 dict/list 类型）",
        run(plugin.storage.get("k1")) == {"a": 1, "中文": True}
        and run(plugin.storage.get("k2")) == [1, 2, 3],
    )
    check(
        "KV keys() 枚举全部数据键",
        run(plugin.storage.keys()) == ["k1", "k2"],
        str(run(plugin.storage.keys())),
    )
    check(
        "索引写入独立 key（不暴露给业务 keys）",
        "__acgn_storage_index_v1" in plugin._kv
        and "__acgn_storage_index_v1" not in run(plugin.storage.keys()),
    )
    check("KV get 缺省值", run(plugin.storage.get("missing", "def")) == "def")

    adapter2 = storage_mod.PluginKVStorage(plugin)
    check("新适配器（模拟重载）从 KV 读回索引", run(adapter2.keys()) == ["k1", "k2"])
    run(adapter2.delete("k1"))
    check(
        "KV 删除后 keys 与值同步",
        run(adapter2.keys()) == ["k2"] and run(adapter2.get("k1")) is None,
    )
    adapter3 = storage_mod.PluginKVStorage(plugin)
    check("删除后的索引持久化", run(adapter3.keys()) == ["k2"])

    # resolve_storage 优先级
    class Ctx:
        pass

    c = Ctx()
    c.storage = v14.FakeStorage()
    dummy = type("Dummy", (KvPluginBase,), {})()
    dummy._init_kv()
    check("context.storage 优先于 KV", storage_mod.resolve_storage(dummy, c) is c.storage)
    c.storage = None
    check(
        "无 storage 时退回 KV 适配器",
        isinstance(storage_mod.resolve_storage(dummy, c), storage_mod.PluginKVStorage),
    )
    plain = object()
    check("两者皆无返回 None", storage_mod.resolve_storage(plain, Ctx()) is None)
    bad_ctx = Ctx()
    bad_ctx.storage = object()  # 没有 get/set/delete/keys
    check(
        "storage 不完整时退回 KV",
        isinstance(storage_mod.resolve_storage(dummy, bad_ctx), storage_mod.PluginKVStorage),
    )
    check(
        "离线纯 Star 桩（无 KV）无存储为 None",
        main_mod.AcgnQueryPlugin(NoStorageContext(), copy.deepcopy(v14.CONFIG)).storage is None,
    )


def test_kv_plugin_features() -> None:
    print("\n[2] KV-only 宿主：偏好 / 账号 / 书架 / 逐会话订阅")
    console = importlib.import_module(f"{PACKAGE}.core.console")
    digest_mod = importlib.import_module(f"{PACKAGE}.core.digest")
    plugin, ctx = make_kv_plugin()

    # 偏好持久化 + 模拟重载恢复
    ev = v14.VEvent(private=True, sender="p1")
    check("KV 宿主保存每会话偏好", run(plugin._set_render_pref(ev, "图片卡片")) is True)
    plugin2, _ctx2 = make_kv_plugin(plugin._kv)
    run(plugin2._load_prefs())
    check(
        "重载后恢复每会话偏好",
        plugin2._prefs.get(plugin2._scope(ev)) == "图片卡片",
        str(plugin2._prefs),
    )
    check(
        "KV keys 含偏好键",
        any(k.startswith("pref:render_mode:") for k in run(plugin.storage.keys())),
    )

    # 账号 / 书架持久化（多用户隔离仍走 UserDataStore）
    account = {
        "access_token": "tok",
        "username": "tester",
        "nickname": "测试员",
        "user_id": 200,
        "logged_in_at": 1,
        "last_sync_at": 0,
    }
    check("KV 宿主保存账号", run(plugin.userdata.save_account("aiocqhttp:u1", account)) is True)
    got = run(plugin.userdata.get_account("aiocqhttp:u1"))
    check(
        "KV 宿主读回账号",
        got is not None and got["username"] == "tester" and got["access_token"] == "tok",
    )
    check("KV 宿主账号计数", run(plugin.userdata.account_count()) == 1)
    shelf = {
        "version": 1,
        "items": {
            "12345": {"subject_id": 12345, "title": "命运石之门", "status": 3, "dirty": False}
        },
    }
    check("KV 宿主保存书架", run(plugin.userdata.save_shelf("aiocqhttp:u1", shelf)) is True)
    check("KV 宿主书架统计", run(plugin.userdata.shelf_entry_total()) == 1)
    account_summary_text = str(run(console.list_accounts(plugin)))
    check(
        "KV 宿主账号摘要不泄漏令牌（has_token 计数保留）",
        "access_token" not in account_summary_text
        and "'tok'" not in account_summary_text
        and "has_token" in account_summary_text,
    )

    # 用户截图路径：default:GroupMessage:523528830，scope 留空
    payload = {
        "session": "default:GroupMessage:523528830",
        "time": "08:30",
        "enabled": True,
        "scope": "",
    }
    res = run(console.save_subscription(plugin, payload))
    check(
        "KV 宿主新增订阅成功（用户输入复现）",
        res["subscription"]["scope"] == "group:default:523528830"
        and "已新增会话订阅" in res["message"],
        str(res)[:160],
    )
    check(
        "订阅计数即时刷新",
        plugin._summary.get("subscription_count") == 1,
        str(plugin._summary.get("subscription_count")),
    )
    listed = run(console.list_subscriptions(plugin))
    check(
        "KV 宿主订阅列表读回",
        listed["total"] == 1
        and listed["enabled"] == 1
        and listed["subscriptions"][0]["session"] == "default:GroupMessage:523528830",
    )
    check(
        "KV 宿主订阅 key 已写入",
        run(digest_mod.SubscriptionStore(plugin.storage).get("group:default:523528830"))
        is not None,
    )
    check(
        "订阅更新：关闭 + 改时间",
        run(
            console.save_subscription(
                plugin, {"scope": "group:default:523528830", "enabled": False, "time": "07:05"}
            )
        )["subscription"]["time"]
        == "07:05",
    )
    check("关闭后订阅计数 0", plugin._summary.get("subscription_count") == 0)
    check("关闭记录保留", run(console.list_subscriptions(plugin))["disabled"] == 1)

    # 模拟重载后仍能枚举
    plugin3, _ = make_kv_plugin(plugin._kv)
    listed3 = run(console.list_subscriptions(plugin3))
    check(
        "重载后订阅/账号/书架仍可读",
        listed3["total"] == 1
        and run(plugin3.userdata.account_count()) == 1
        and run(plugin3.userdata.shelf_entry_total()) == 1,
    )

    # 手动触发尚未测试；_refresh_feature_counts 在 KV 宿主也应正常
    run(plugin3._refresh_feature_counts())
    check(
        "KV 宿主 refresh 计数",
        plugin3._summary.get("bangumi_accounts") == 1
        and plugin3._summary.get("shelf_entries") == 1
        and plugin3._summary.get("subscription_count") == 0,
    )


def test_keyword_error_response() -> None:
    print("\n[3] error_response 关键字参数回归（真实 4.30.5 关键字专用）")
    webui = importlib.import_module(f"{PACKAGE}.webui")
    plugin, _ctx = make_kv_plugin()

    def kw_error(message, *, status_code=400, data=None):
        # 复刻 astrbot.api.web.error_response 的 keyword-only 签名
        return {"status": "error", "message": message, "status_code": status_code, "data": data}

    original_error = webui._error_response
    original_request = webui._web_request
    webui._error_response = kw_error
    try:
        webui._web_request = FakeWebRequest(
            method="POST",
            payload={"action": "save", "session": "aiocqhttp:GroupMessage:1", "time": "99:99"},
        )
        res = run(plugin.web_api_subscription_action())
        check(
            "订阅非法时间：返回 400 业务错误（不是 TypeError/500）",
            res.get("status") == "error"
            and res.get("status_code") == 400
            and "HH:MM" in res.get("message", ""),
            str(res),
        )

        webui._web_request = FakeWebRequest(method="POST", payload={"action": "hack"})
        res = run(plugin.web_api_subscription_action())
        check(
            "订阅未知 action：返回 400 业务错误",
            res.get("status") == "error"
            and res.get("status_code") == 400
            and "不支持" in res.get("message", ""),
            str(res),
        )

        webui._web_request = FakeWebRequest(
            method="POST", payload={"values": {"network.timeout": "bad"}}
        )
        res = run(plugin.web_api_config())
        check(
            "配置校验失败：返回 400 业务错误",
            res.get("status") == "error"
            and res.get("status_code") == 400
            and "整数" in res.get("message", ""),
            str(res),
        )

        webui._web_request = FakeWebRequest(
            method="POST", payload={"action": "logout", "user_key": "x:y"}
        )
        res = run(plugin.web_api_account_action())
        check(
            "账号未找到：返回 400 业务错误",
            res.get("status") == "error"
            and res.get("status_code") == 400
            and "未找到" in res.get("message", ""),
            str(res),
        )

        # 无可用存储的纯 4.30.5 桩（无 context.storage 且无 KV 方法）→ 可读错误，不是 Internal server error
        main_mod = importlib.import_module(f"{PACKAGE}.main")
        no_store_plugin = main_mod.AcgnQueryPlugin(NoStorageContext(), copy.deepcopy(v14.CONFIG))
        webui._web_request = FakeWebRequest(
            method="POST",
            payload={
                "action": "save",
                "session": "default:GroupMessage:523528830",
                "time": "08:30",
                "enabled": True,
                "scope": "",
            },
        )
        res = run(no_store_plugin.web_api_subscription_action())
        check(
            "无存储宿主：返回可读错误而非 500 Internal server error",
            res.get("status") == "error"
            and res.get("status_code") == 400
            and "插件存储" in res.get("message", "")
            and "Internal server error" not in str(res),
            str(res),
        )
        listed = run(no_store_plugin.web_api_subscriptions())
        check(
            "无存储宿主：GET 订阅列表安全返回空列表",
            listed.get("total") == 0 and listed.get("subscriptions") == [],
            str(listed),
        )
    finally:
        webui._error_response = original_error
        webui._web_request = original_request


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: AstrBot 4.30.5 storage compatibility")
    print("=" * 60)
    test_kv_storage_unit()
    test_kv_plugin_features()
    test_keyword_error_response()
    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
