"""WebUI 控制台后端：全量配置读取/保存 + 多用户 Bangumi 登录信息管理。

- 配置表单从 ``config.schema.json`` 动态生成，所有字段（含隐藏的 secret 字段）都可由
  Dashboard 面板编辑；secret 字段只返回 ``has_value``，不会回传明文；
- 保存前逐项校验类型/范围/选项，保存失败会回滚并恢复旧配置；
- 用户登录信息按 `context.storage` 中的 ``bangumi:account:v1:*`` 列出，
  只暴露昵称/用户名/UID/登录时间/书架统计，**永远不返回 access_token**；
  管理员可绑定/更新令牌（经 ``/v0/me`` 校验后立即同步）、退出登录、清空书架、立即同步。
"""

from __future__ import annotations

import contextlib
import copy
import time
from pathlib import Path
from typing import Any

from .digest import (
    SubscriptionStore,
    canonical_scope_for_session,
    is_valid_session_umo,
    migrate_subscription_scopes,
    parse_digest_time,
)
from .shelf import UserDataStore, fetch_remote_shelf, shelf_stats
from .utils import to_text

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "config.schema.json"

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
GROUP_ORDER = [
    "general",
    "network",
    "bangumi",
    "moegirl",
    "anilist",
    "trace_moe",
    "subscriptions",
    "reply",
]


# ---------------------------------------------------------------- 配置 schema
def load_schema() -> dict[str, Any]:
    """读取插件配置 schema（新版 config.schema.json）。"""
    import json

    try:
        data = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def _flatten_schema(schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """把嵌套 schema 展平成 {dotted_path: field_spec}。"""
    flat: dict[str, dict[str, Any]] = {}
    if not isinstance(schema, dict):
        return flat
    for key, spec in schema.items():
        if not isinstance(spec, dict):
            continue
        if spec.get("type") == "object" and isinstance(spec.get("items"), dict):
            for sub_key, sub_spec in spec["items"].items():
                if isinstance(sub_spec, dict):
                    flat[f"{key}.{sub_key}"] = sub_spec
        else:
            flat[key] = spec
    return flat


def _get_path(config: Any, path: str, default: Any = None) -> Any:
    node: Any = config
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node.get(part)
    return default if node is None else node


def _set_path(config: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    node: Any = config
    for part in parts[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    node[parts[-1]] = value


def _field_payload(path: str, spec: dict[str, Any], config: Any) -> dict[str, Any]:
    raw_value = _get_path(config, path, spec.get("default"))
    field: dict[str, Any] = {
        "path": path,
        "key": path.split(".")[-1],
        "type": to_text(spec.get("type")) or "string",
        "description": to_text(spec.get("description")),
        "hint": to_text(spec.get("hint")),
        "default": spec.get("default"),
    }
    for key in ("options", "labels", "subtitles", "slider", "obvious_hint"):
        if key in spec:
            field[key] = spec[key]
    if spec.get("secret"):
        field["secret"] = True
        field["value"] = ""
        field["has_value"] = bool(to_text(raw_value).strip())
    else:
        field["value"] = raw_value
    return field


def build_config_payload(plugin: Any) -> dict[str, Any]:
    """把 schema + 当前配置打包为 WebUI 动态表单所需的数据（secret 不回传明文）。"""
    schema = load_schema()
    config = getattr(plugin, "config", {}) or {}
    groups: list[dict[str, Any]] = []

    if isinstance(schema.get("enable"), dict):
        spec = schema["enable"]
        groups.append(
            {
                "key": "general",
                "title": "总开关",
                "icon": GROUP_ICONS.get("general", "🎛️"),
                "description": to_text(spec.get("description")) or "总开关",
                "hint": to_text(spec.get("hint")),
                "fields": [_field_payload("enable", spec, config)],
            }
        )

    for key, spec in schema.items():
        if key == "enable" or not isinstance(spec, dict):
            continue
        items = spec.get("items")
        if spec.get("type") == "object" and isinstance(items, dict):
            fields = [
                _field_payload(f"{key}.{sub_key}", sub_spec, config)
                for sub_key, sub_spec in items.items()
                if isinstance(sub_spec, dict)
            ]
            groups.append(
                {
                    "key": key,
                    "title": to_text(spec.get("description")) or key,
                    "icon": GROUP_ICONS.get(key, "⚙️"),
                    "description": to_text(spec.get("description")) or key,
                    "hint": to_text(spec.get("hint")),
                    "fields": fields,
                }
            )
    groups.sort(
        key=lambda group: GROUP_ORDER.index(group["key"]) if group["key"] in GROUP_ORDER else 99
    )
    return {
        "groups": groups,
        "field_count": sum(len(group["fields"]) for group in groups),
        "schema_version": 1,
    }


# ---------------------------------------------------------------- 配置校验/保存
def _parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    return None


def validate_config_updates(
    payload: Any,
) -> tuple[dict[str, Any], list[str]]:
    """校验 WebUI 提交的配置；返回 ``(updates, errors)``（纯函数，便于单测）。"""
    if not isinstance(payload, dict):
        return {}, ["请求体格式错误"]
    raw_values = payload.get("values")
    raw_clear = payload.get("clear")
    if "values" not in payload and "clear" not in payload:
        return {}, ["请求体缺少 values 或 clear"]
    if "values" in payload and not isinstance(raw_values, dict):
        return {}, ["values 必须是对象"]
    if "clear" in payload and not isinstance(raw_clear, list):
        return {}, ["clear 必须是数组"]
    values = raw_values if isinstance(raw_values, dict) else {}
    clear = raw_clear if isinstance(raw_clear, list) else []
    flat = _flatten_schema(load_schema())
    updates: dict[str, Any] = {}
    errors: list[str] = []

    def label(path: str, spec: dict[str, Any]) -> str:
        return to_text(spec.get("description")) or path

    for path, value in values.items():
        spec = flat.get(path)
        if spec is None:
            errors.append(f"未知配置项：{path}")
            continue
        name = label(path, spec)
        if spec.get("secret"):
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            if not isinstance(value, str):
                errors.append(f"{name} 必须是字符串")
                continue
            if len(value) > 4096:
                errors.append(f"{name} 过长")
                continue
            updates[path] = value.strip()
            continue
        field_type = to_text(spec.get("type")) or "string"
        if field_type == "bool":
            parsed = _parse_bool(value)
            if parsed is None:
                errors.append(f"{name} 必须是布尔值")
                continue
            updates[path] = parsed
        elif field_type == "int":
            if isinstance(value, bool):
                errors.append(f"{name} 必须是整数")
                continue
            try:
                if isinstance(value, float) and not value.is_integer():
                    raise ValueError
                if isinstance(value, str) and not value.strip().lstrip("-").isdigit():
                    raise ValueError
                number = int(value)
            except (TypeError, ValueError):
                errors.append(f"{name} 必须是整数")
                continue
            slider = spec.get("slider") if isinstance(spec.get("slider"), dict) else {}
            if "min" in slider:
                number = max(int(slider["min"]), number)
            if "max" in slider:
                number = min(int(slider["max"]), number)
            updates[path] = number
        else:
            if not isinstance(value, str):
                errors.append(f"{name} 必须是字符串")
                continue
            text = (
                value.strip()
                if path
                in (
                    "network.proxy",
                    "network.user_agent",
                    "network.bangumi_api_base",
                    "network.bangumi_fallback_api_base",
                    "network.moegirl_api_base",
                    "network.moegirl_fallback_api_base",
                    "subscriptions.default_time",
                )
                else value
            )
            options = spec.get("options")
            if isinstance(options, list) and options and text not in options:
                errors.append(f"{name} 必须是以下选项之一：{' / '.join(str(o) for o in options)}")
                continue
            updates[path] = text

    for path in clear:
        if not isinstance(path, str):
            errors.append("clear 列表必须是字符串数组")
            continue
        spec = flat.get(path)
        if spec is None:
            errors.append(f"未知配置项：{path}")
            continue
        if not spec.get("secret"):
            errors.append(f"{label(path, spec)} 不是敏感字段，不能清除")
            continue
        updates[path] = ""

    if "subscriptions.default_time" in updates:
        normalized = parse_digest_time(updates["subscriptions.default_time"])
        if normalized is None:
            errors.append("默认推送时间格式应为 HH:MM（例如 08:30）")
        else:
            updates["subscriptions.default_time"] = normalized
    return updates, errors


async def apply_config_updates(plugin: Any, payload: Any) -> tuple[bool, list[str]]:
    """校验并保存配置；成功后热应用（_apply_config）并刷新计数。失败回滚。"""
    updates, errors = validate_config_updates(payload)
    if errors:
        return False, errors
    if not updates:
        return True, []
    config = getattr(plugin, "config", None)
    if not isinstance(config, dict):
        return False, ["当前插件配置对象不可写"]
    try:
        old = copy.deepcopy(dict(config))
    except Exception:  # noqa: BLE001
        old = None
    try:
        for path, value in updates.items():
            _set_path(config, path, value)
        saver = getattr(config, "save_config", None)
        if callable(saver):
            saver()
        plugin._apply_config()
        refresh = getattr(plugin, "_refresh_feature_counts", None)
        if callable(refresh):
            await refresh()
        starter = getattr(plugin, "_start_digest_scheduler", None)
        if callable(starter):
            starter()
        return True, []
    except Exception as exc:  # noqa: BLE001
        if old is not None:
            try:
                config.clear()
                config.update(old)
                saver = getattr(config, "save_config", None)
                if callable(saver):
                    saver()
                plugin._apply_config()
            except Exception:  # noqa: BLE001
                pass
        return False, [f"保存或应用配置失败：{type(exc).__name__}: {exc}"]


# ---------------------------------------------------------------- 用户登录信息
def account_summary(
    user_key: str, account: dict[str, Any], shelf: dict[str, Any]
) -> dict[str, Any]:
    """对外暴露的账号摘要（绝不含 access_token）。"""
    platform, _, sender = user_key.partition(":")
    stats = shelf_stats(shelf)
    return {
        "user_key": user_key,
        "platform": platform or "—",
        "sender_id": sender or "—",
        "nickname": to_text(account.get("nickname")) or to_text(account.get("username")),
        "username": to_text(account.get("username")),
        "user_id": account.get("user_id"),
        "logged_in_at": int(account.get("logged_in_at") or 0),
        "last_sync_at": int(account.get("last_sync_at") or 0),
        "shelf_total": stats["total"],
        "remote_total": stats["total"],
        "by_status": stats["by_status"],
        "dirty": 0,  # 兼容字段：v1.4.5 起取消双向同步，不再有本地待推送条目
        "has_token": bool(to_text(account.get("access_token"))),
        "avatar": to_text(account.get("avatar")),
        "sign": to_text(account.get("sign")),
        "sync_error": "",
    }


async def list_accounts(plugin: Any, *, refresh: bool = False) -> dict[str, Any]:
    """列出所有已登录用户的公开摘要（不含令牌）。

    ``refresh=True``（WebUI 账号页）对每个账号只发 1 次轻量请求读取 Bangumi
    收藏总数（不翻页、不覆盖缓存，避免 1000+ 收藏账号打开面板要等数十秒）；
    失败时保留缓存计数并标记 ``sync_error``。需要全量同步请调用
    ``sync_account``（WebUI「刷新收藏」）或用户查看 /书架、/我的。
    """
    userdata: UserDataStore = plugin.userdata
    bangumi = getattr(plugin, "bangumi", None)
    rows: list[dict[str, Any]] = []
    failed_count = 0
    for user_key in await userdata.list_account_keys():
        account = await userdata.get_account(user_key)
        if not account:
            continue
        shelf = await userdata.get_shelf(user_key)
        summary = account_summary(user_key, account, shelf)
        sync_error = ""
        if refresh:
            if bangumi is None:
                sync_error = "Bangumi 查询已在插件配置中关闭"
                failed_count += 1
            else:
                try:
                    total = await bangumi.get_user_collection_total(
                        to_text(account.get("username")), to_text(account.get("access_token"))
                    )
                    summary["shelf_total"] = max(0, int(total))
                    summary["remote_total"] = max(0, int(total))
                except Exception as exc:  # noqa: BLE001 - 单用户拉取失败不影响列表
                    sync_error = str(exc)[:200]
                    failed_count += 1
        summary["sync_error"] = sync_error
        rows.append(summary)
    rows.sort(key=lambda item: item.get("logged_in_at") or 0, reverse=True)
    ok_count = len(rows) - failed_count
    return {
        "accounts": rows,
        "total": len(rows),
        "shelf_total": sum(row["shelf_total"] for row in rows),
        "dirty_total": 0,
        "live": bool(refresh) and failed_count == 0,
        "failed_count": failed_count,
        "ok_count": ok_count,
    }


def _account_lock(plugin: Any, user_key: str) -> Any:
    """账号写操作统一使用插件按用户锁；离线下无该 helper 时退化为无锁。"""
    factory = getattr(plugin, "_user_lock", None)
    if callable(factory):
        return factory(user_key)
    return contextlib.nullcontext()


def _validate_user_key(user_key: Any) -> str:
    key = to_text(user_key).strip()
    platform, sep, sender = key.partition(":")
    if not sep or not platform.strip() or not sender.strip():
        raise ValueError("用户标识格式应为「平台:发送者ID」，例如 aiocqhttp:123456789")
    if len(key) > 200:
        raise ValueError("用户标识过长")
    return key


async def bind_account(plugin: Any, user_key: Any, token: Any) -> dict[str, Any]:
    """管理员在 WebUI 中为某个 AstrBot 用户绑定/更新 Bangumi 个人令牌（并拉取收藏）。"""
    key = _validate_user_key(user_key)
    token_text = to_text(token).strip()
    if not token_text:
        raise ValueError("请填写 Bangumi 个人令牌")
    if len(token_text) > 4096:
        raise ValueError("令牌过长")
    bangumi = getattr(plugin, "bangumi", None)
    if bangumi is None:
        raise ValueError("Bangumi 查询已在插件配置中关闭")
    me = await bangumi.get_me(token_text)
    async with _account_lock(plugin, key):
        userdata: UserDataStore = plugin.userdata
        old = await userdata.get_account(key)
        if (
            old
            and old.get("user_id")
            and old.get("user_id") != me.get("id")
            and not await userdata.clear_shelf(key)
        ):
            raise ValueError("清除旧收藏缓存失败：插件存储不可用，未切换账号")
        account = {
            "access_token": token_text,
            "username": to_text(me.get("username")),
            "nickname": to_text(me.get("nickname")) or to_text(me.get("username")),
            "user_id": me.get("id"),
            "avatar": to_text(me.get("avatar")),
            "sign": to_text(me.get("sign")),
            "logged_in_at": int(time.time()),
            "last_sync_at": int(old.get("last_sync_at") or 0)
            if old and old.get("user_id") == me.get("id")
            else 0,
        }
        if not await userdata.save_account(key, account):
            raise ValueError("保存 Bangumi 登录信息失败：插件存储不可用，请稍后重试")
        shelf = await userdata.get_shelf(key)
        sync_error = ""
        outcome: dict[str, Any] = {"remote_total": 0, "truncated": False}
        try:
            shelf, meta = await fetch_remote_shelf(bangumi, account)
            if not await userdata.save_shelf(key, shelf):
                raise RuntimeError("保存收藏缓存失败：插件存储不可用")
            account["last_sync_at"] = int(time.time())
            if not await userdata.save_account(key, account):
                raise RuntimeError("保存同步时间失败：插件存储不可用")
            outcome = {
                "remote_total": int(meta.get("remote_total") or 0),
                "truncated": bool(meta.get("truncated")),
            }
        except Exception as exc:  # noqa: BLE001
            sync_error = str(exc)
            shelf = await userdata.get_shelf(key)
        refresh = getattr(plugin, "_refresh_feature_counts", None)
        if callable(refresh):
            await refresh()
        summary = account_summary(key, account, shelf)
        summary["sync_error"] = sync_error
    message = f"已为 {key} 绑定 Bangumi 账号：{account['nickname']}"
    if sync_error:
        message += "（首次拉取收藏失败，稍后可在账号页点「刷新」重试）"
    else:
        message += f"；已从 Bangumi 拉取收藏 {len(shelf.get('items') or {})} 条"
    return {
        "message": message,
        "account": summary,
        "sync": outcome,
        "sync_error": sync_error,
    }


async def logout_account(plugin: Any, user_key: Any) -> dict[str, Any]:
    """退出指定用户的 Bangumi 登录，并清除本地收藏缓存。"""
    key = _validate_user_key(user_key)
    async with _account_lock(plugin, key):
        userdata: UserDataStore = plugin.userdata
        account = await userdata.get_account(key)
        if not account:
            raise ValueError("未找到该用户的登录信息")
        if not await userdata.clear_account(key):
            raise ValueError("退出登录失败：无法清除本地登录信息（插件存储不可用），请稍后重试")
        if not await userdata.clear_shelf(key):
            raise ValueError("账号已退出，但本地收藏缓存清除失败：插件存储不可用，请稍后重试")
        refresh = getattr(plugin, "_refresh_feature_counts", None)
        if callable(refresh):
            await refresh()
    return {
        "message": f"已退出 {key} 的 Bangumi 登录（本地收藏缓存已清除）",
        "user_key": key,
    }


async def clear_user_shelf(plugin: Any, user_key: Any) -> dict[str, Any]:
    """清除指定用户的本地收藏缓存（不影响 Bangumi 账号/远端收藏）。"""
    key = _validate_user_key(user_key)
    async with _account_lock(plugin, key):
        userdata: UserDataStore = plugin.userdata
        shelf = await userdata.get_shelf(key)
        total = len(shelf.get("items") or {})
        if not await userdata.clear_shelf(key):
            raise ValueError("清除收藏缓存失败：插件存储不可用，请稍后重试")
        refresh = getattr(plugin, "_refresh_feature_counts", None)
        if callable(refresh):
            await refresh()
    return {
        "message": f"已清除 {key} 的本地收藏缓存（{total} 条）；下次查看会从 Bangumi 重新拉取",
        "user_key": key,
    }


async def sync_account(plugin: Any, user_key: Any) -> dict[str, Any]:
    """管理员触发：从 Bangumi 重新拉取该用户全部收藏（单向刷新，远端为准）。"""
    key = _validate_user_key(user_key)
    async with _account_lock(plugin, key):
        userdata: UserDataStore = plugin.userdata
        account = await userdata.get_account(key)
        if not account:
            raise ValueError("该用户尚未登录 Bangumi")
        bangumi = getattr(plugin, "bangumi", None)
        if bangumi is None:
            raise ValueError("Bangumi 查询已在插件配置中关闭")
        try:
            shelf, meta = await fetch_remote_shelf(bangumi, account)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"从 Bangumi 刷新收藏失败：{str(exc)[:200]}") from exc
        if not await userdata.save_shelf(key, shelf):
            raise ValueError("刷新收藏失败：保存本地收藏缓存失败（插件存储不可用）")
        account["last_sync_at"] = int(time.time())
        if not await userdata.save_account(key, account):
            raise ValueError("刷新收藏失败：保存同步时间失败（插件存储不可用）")
        refresh = getattr(plugin, "_refresh_feature_counts", None)
        if callable(refresh):
            await refresh()
    summary = account_summary(key, account, shelf)
    return {
        "message": f"已从 Bangumi 刷新收藏（{len(shelf.get('items') or {})} 条）",
        "account": summary,
        "sync": {
            "remote_total": int(meta.get("remote_total") or 0),
            "truncated": bool(meta.get("truncated")),
        },
    }


# ---------------------------------------------------------------- 逐会话订阅
def _digest_storage(plugin: Any) -> Any:
    storage = getattr(plugin, "storage", None)
    if storage is None:
        storage = getattr(getattr(plugin, "userdata", None), "storage", None)
    if storage is None:
        storage = getattr(getattr(plugin, "context", None), "storage", None)
    return storage


def _default_digest_time(plugin: Any) -> str:
    summary = getattr(plugin, "_summary", {}) or {}
    return parse_digest_time(summary.get("digest_time") or "08:30") or "08:30"


def derive_scope_from_session(session: Any) -> str:
    """从 unified_msg_origin 推导订阅 scope（群聊 → group:平台实例id:群号；私聊 → 原会话串）。

    与 ``CommandsMixin._scope(event)`` 使用同一规则：UMO 第一段是平台实例 id
    （不是类型名）；unique_session 的群会话后缀会按平台剥离。
    """
    return canonical_scope_for_session(session)


def _session_meta(scope: Any, record: dict[str, Any]) -> dict[str, str]:
    """把 session/scope 解析成面板展示用的平台、类型、会话 ID 与友好标签。"""
    session = to_text(record.get("session")).strip()
    raw = session or to_text(scope).strip()
    platform = ""
    kind = "unknown"
    sid = ""
    if raw.startswith(("group:", "private:", "friend:")):
        parts = raw.split(":", 2)
        kind = "group" if parts[0] == "group" else "private"
        platform = parts[1] if len(parts) > 1 else ""
        sid = parts[2] if len(parts) > 2 else ""
    else:
        parts = raw.split(":")
        platform = parts[0] if parts else ""
        token = parts[1] if len(parts) > 1 else ""
        rest = ":".join(parts[2:]) if len(parts) > 2 else ""
        low = token.lower()
        if "group" in low or "channel" in low or "guild" in low:
            kind = "group"
            sid = rest or token
        elif any(key in low for key in ("friend", "private", "direct", "c2c", "user", "peer")):
            kind = "private"
            sid = rest or token
        else:
            sid = raw
    kind_label = {"group": "群聊", "private": "私聊", "unknown": "会话"}[kind]
    return {
        "platform": platform or "—",
        "session_type": kind,
        "session_id": sid or "—",
        "session_label": f"{kind_label} · {sid}" if sid else raw or "未知会话",
    }


def subscription_summary(
    scope: str, record: dict[str, Any], *, default_time: str = "08:30"
) -> dict[str, Any]:
    """订阅记录对外摘要（供 WebUI 逐会话配置开关与时间）。"""
    time_value = parse_digest_time(record.get("time"), default=default_time) or default_time
    return {
        "scope": to_text(scope),
        "session": to_text(record.get("session")),
        "enabled": bool(record.get("enabled", True)),
        "time": time_value,
        "last_date": to_text(record.get("last_date")),
        "owner": to_text(record.get("owner")),
        "updated_at": int(record.get("updated_at") or 0),
        **_session_meta(scope, record),
    }


async def list_subscriptions(plugin: Any) -> dict[str, Any]:
    """列出全部逐会话订阅（含已关闭记录），供 WebUI 管理。"""
    store = SubscriptionStore(_digest_storage(plugin))
    await migrate_subscription_scopes(store)
    default_time = _default_digest_time(plugin)
    rows: list[dict[str, Any]] = []
    for scope, record in await store.list_all(include_disabled=True):
        if isinstance(record, dict):
            rows.append(subscription_summary(scope, record, default_time=default_time))
    rows.sort(key=lambda row: (not row["enabled"], row["time"], row["session_label"]))
    enabled_count = sum(1 for row in rows if row["enabled"])
    summary = getattr(plugin, "_summary", {}) or {}
    return {
        "subscriptions": rows,
        "total": len(rows),
        "enabled": enabled_count,
        "disabled": len(rows) - enabled_count,
        "default_time": default_time,
        "global_enabled": bool(summary.get("subscriptions_enabled", True)),
    }


async def _save_subscription_unlocked(plugin: Any, payload: Any) -> dict[str, Any]:
    """WebUI 保存单个会话的订阅开关与时间；也支持按 unified_msg_origin 新增订阅。"""
    if not isinstance(payload, dict):
        raise ValueError("请求参数错误")
    storage = _digest_storage(plugin)
    if storage is None:
        raise ValueError("当前宿主没有可用的插件存储（storage / KV），无法保存订阅")
    store = SubscriptionStore(storage)
    await migrate_subscription_scopes(store)
    default_time = _default_digest_time(plugin)
    scope = to_text(payload.get("scope")).strip()
    session = to_text(payload.get("session")).strip()
    if session and not is_valid_session_umo(session):
        raise ValueError("会话标识格式应为 unified_msg_origin，例如 default:GroupMessage:123456789")
    existing: dict[str, Any] | None = None
    if scope:
        existing = await store.get(scope)
    if existing is None and session:
        derived = derive_scope_from_session(session)
        for candidate in dict.fromkeys((scope, derived)):
            if not candidate:
                continue
            found = await store.get(candidate)
            if found is not None:
                scope = candidate
                existing = found
                break
    is_new = existing is None
    original_scope = ""
    if is_new:
        if not session:
            raise ValueError("未找到该订阅记录；新增订阅请填写会话标识（unified_msg_origin）")
        # 新增订阅不信任客户端任意 scope：统一由 session 推导，避免重复订阅
        scope = derive_scope_from_session(session)
        record: dict[str, Any] = {
            "session": session,
            "time": default_time,
            "enabled": True,
            "last_date": "",
            "owner": to_text(payload.get("owner")).strip(),
            "updated_at": int(time.time()),
        }
    else:
        record = dict(existing)
        original_scope = scope
        if session:
            record["session"] = session
            canonical = derive_scope_from_session(session)
            if canonical:
                scope = canonical
        if scope == "":
            scope = derive_scope_from_session(record.get("session"))

    if "enabled" in payload:
        parsed_enabled = _parse_bool(payload.get("enabled"))
        if parsed_enabled is None:
            raise ValueError("enabled 必须是布尔值")
        record["enabled"] = parsed_enabled
    else:
        record.setdefault("enabled", True)

    raw_time = payload.get("time", record.get("time") or default_time)
    normalized = parse_digest_time(raw_time)
    if normalized is None:
        raise ValueError("推送时间格式应为 HH:MM（例如 08:30）")
    record["time"] = normalized
    if not record.get("session"):
        raise ValueError("订阅缺少会话标识（unified_msg_origin），无法推送")
    if not to_text(record.get("last_date")):
        record["last_date"] = ""
    if not to_text(record.get("owner")) and payload.get("owner"):
        record["owner"] = to_text(payload.get("owner")).strip()
    record["updated_at"] = int(time.time())
    if not scope:
        scope = derive_scope_from_session(record["session"])
    if not await store.save(scope, record):
        raise ValueError("保存订阅失败")
    if not is_new and original_scope and original_scope != scope:
        await store.delete(original_scope)
    refresh = getattr(plugin, "_refresh_feature_counts", None)
    if callable(refresh):
        await refresh()
    starter = getattr(plugin, "_start_digest_scheduler", None)
    if callable(starter):
        starter()
    return {
        "message": "已新增会话订阅" if is_new else "已保存会话订阅",
        "subscription": subscription_summary(scope, record, default_time=default_time),
    }


async def _delete_subscription_unlocked(plugin: Any, scope: Any) -> dict[str, Any]:
    """移除某会话的整条订阅记录（与「仅关闭」不同，会丢失时间设置）。"""
    key = to_text(scope).strip()
    if not key:
        raise ValueError("缺少订阅 scope")
    store = SubscriptionStore(_digest_storage(plugin))
    existing = await store.get(key)
    if existing is None:
        raise ValueError("未找到该订阅记录")
    await store.delete(key)
    refresh = getattr(plugin, "_refresh_feature_counts", None)
    if callable(refresh):
        await refresh()
    return {"message": "已移除该会话的订阅记录", "scope": key}


def _subscription_lock(plugin: Any) -> Any:
    """与调度器/命令共用的订阅互斥锁（无该 helper 的旧实例退化为无锁）。"""
    factory = getattr(plugin, "_subscription_lock", None)
    if callable(factory):
        return factory()
    return contextlib.nullcontext()


async def save_subscription(plugin: Any, payload: Any) -> dict[str, Any]:
    """WebUI 保存/新增订阅（在插件级订阅锁内执行，避免与调度发送/命令互相覆盖）。"""
    async with _subscription_lock(plugin):
        return await _save_subscription_unlocked(plugin, payload)


async def delete_subscription(plugin: Any, scope: Any) -> dict[str, Any]:
    """WebUI 移除订阅（与调度发送/命令共用订阅锁）。"""
    async with _subscription_lock(plugin):
        return await _delete_subscription_unlocked(plugin, scope)


__all__ = [
    "account_summary",
    "apply_config_updates",
    "bind_account",
    "build_config_payload",
    "clear_user_shelf",
    "delete_subscription",
    "derive_scope_from_session",
    "list_accounts",
    "list_subscriptions",
    "load_schema",
    "logout_account",
    "save_subscription",
    "subscription_summary",
    "sync_account",
    "validate_config_updates",
]
