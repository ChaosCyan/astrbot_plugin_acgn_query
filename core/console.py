"""WebUI 控制台后端：全量配置读取/保存 + 多用户 Bangumi 登录信息管理。

- 配置表单从 ``config.schema.json`` 动态生成，所有字段（含隐藏的 secret 字段）都可由
  Dashboard 面板编辑；secret 字段只返回 ``has_value``，不会回传明文；
- 保存前逐项校验类型/范围/选项，保存失败会回滚并恢复旧配置；
- 用户登录信息按 `context.storage` 中的 ``bangumi:account:v1:*`` 列出，
  只暴露昵称/用户名/UID/登录时间/书架统计，**永远不返回 access_token**；
  管理员可绑定/更新令牌（经 ``/v0/me`` 校验后立即同步）、退出登录、清空书架、立即同步。
"""

from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Any

from .digest import parse_digest_time
from .shelf import UserDataStore, shelf_stats, sync_shelf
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
def _dirty_count(shelf: dict[str, Any]) -> int:
    return sum(
        1
        for entry in (shelf.get("items") or {}).values()
        if isinstance(entry, dict) and (entry.get("dirty") or entry.get("progress_dirty"))
    )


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
        "by_status": stats["by_status"],
        "dirty": _dirty_count(shelf),
        "has_token": bool(to_text(account.get("access_token"))),
    }


async def list_accounts(plugin: Any) -> dict[str, Any]:
    """列出所有已登录用户的公开摘要（不含令牌）。"""
    userdata: UserDataStore = plugin.userdata
    rows: list[dict[str, Any]] = []
    for user_key in await userdata.list_account_keys():
        account = await userdata.get_account(user_key)
        if not account:
            continue
        shelf = await userdata.get_shelf(user_key)
        rows.append(account_summary(user_key, account, shelf))
    rows.sort(key=lambda item: item.get("logged_in_at") or 0, reverse=True)
    return {
        "accounts": rows,
        "total": len(rows),
        "shelf_total": sum(row["shelf_total"] for row in rows),
        "dirty_total": sum(row["dirty"] for row in rows),
    }


def _validate_user_key(user_key: Any) -> str:
    key = to_text(user_key).strip()
    platform, sep, sender = key.partition(":")
    if not sep or not platform.strip() or not sender.strip():
        raise ValueError("用户标识格式应为「平台:发送者ID」，例如 aiocqhttp:123456789")
    if len(key) > 200:
        raise ValueError("用户标识过长")
    return key


async def bind_account(plugin: Any, user_key: Any, token: Any) -> dict[str, Any]:
    """管理员在 WebUI 中为某个 AstrBot 用户绑定/更新 Bangumi 个人令牌。"""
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
    userdata: UserDataStore = plugin.userdata
    old = await userdata.get_account(key)
    if old and old.get("user_id") and old.get("user_id") != me.get("id"):
        await userdata.clear_shelf(key)
    account = {
        "access_token": token_text,
        "username": to_text(me.get("username")),
        "nickname": to_text(me.get("nickname")) or to_text(me.get("username")),
        "user_id": me.get("id"),
        "logged_in_at": int(time.time()),
        "last_sync_at": int(old.get("last_sync_at") or 0)
        if old and old.get("user_id") == me.get("id")
        else 0,
    }
    await userdata.save_account(key, account)
    shelf = await userdata.get_shelf(key)
    sync_error = ""
    outcome: dict[str, Any] = {}
    try:
        outcome = await sync_shelf(bangumi, account, shelf)
        await userdata.save_shelf(key, shelf)
        if not outcome.get("errors"):
            account["last_sync_at"] = int(time.time())
            await userdata.save_account(key, account)
        else:
            sync_error = to_text(outcome["errors"][0])
    except Exception as exc:  # noqa: BLE001
        sync_error = str(exc)
    refresh = getattr(plugin, "_refresh_feature_counts", None)
    if callable(refresh):
        await refresh()
    return {
        "message": f"已为 {key} 绑定 Bangumi 账号：{account['nickname']}",
        "account": account_summary(key, account, shelf),
        "sync": outcome,
        "sync_error": sync_error,
    }


async def logout_account(plugin: Any, user_key: Any) -> dict[str, Any]:
    """退出指定用户的 Bangumi 登录（仅清账号，不清书架）。"""
    key = _validate_user_key(user_key)
    userdata: UserDataStore = plugin.userdata
    account = await userdata.get_account(key)
    if not account:
        raise ValueError("未找到该用户的登录信息")
    await userdata.clear_account(key)
    refresh = getattr(plugin, "_refresh_feature_counts", None)
    if callable(refresh):
        await refresh()
    return {
        "message": f"已退出 {key} 的 Bangumi 登录（书架保留）",
        "user_key": key,
    }


async def clear_user_shelf(plugin: Any, user_key: Any) -> dict[str, Any]:
    """清空指定用户的本地书架（不影响 Bangumi 账号本身）。"""
    key = _validate_user_key(user_key)
    userdata: UserDataStore = plugin.userdata
    shelf = await userdata.get_shelf(key)
    total = len(shelf.get("items") or {})
    await userdata.clear_shelf(key)
    refresh = getattr(plugin, "_refresh_feature_counts", None)
    if callable(refresh):
        await refresh()
    return {"message": f"已清空 {key} 的本地书架（{total} 条）", "user_key": key}


async def sync_account(plugin: Any, user_key: Any) -> dict[str, Any]:
    """管理员触发指定用户的 Bangumi 双向同步。"""
    key = _validate_user_key(user_key)
    userdata: UserDataStore = plugin.userdata
    account = await userdata.get_account(key)
    if not account:
        raise ValueError("该用户尚未登录 Bangumi")
    bangumi = getattr(plugin, "bangumi", None)
    if bangumi is None:
        raise ValueError("Bangumi 查询已在插件配置中关闭")
    shelf = await userdata.get_shelf(key)
    outcome = await sync_shelf(bangumi, account, shelf)
    await userdata.save_shelf(key, shelf)
    if not outcome.get("errors"):
        account["last_sync_at"] = int(time.time())
        await userdata.save_account(key, account)
    refresh = getattr(plugin, "_refresh_feature_counts", None)
    if callable(refresh):
        await refresh()
    summary = account_summary(key, account, shelf)
    return {"message": "同步完成", "account": summary, "sync": outcome}


__all__ = [
    "account_summary",
    "apply_config_updates",
    "bind_account",
    "build_config_payload",
    "clear_user_shelf",
    "list_accounts",
    "load_schema",
    "logout_account",
    "sync_account",
    "validate_config_updates",
]
