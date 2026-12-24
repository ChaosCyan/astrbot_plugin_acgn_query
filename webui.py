"""Dashboard 插件页 Web API（状态概览 / 连通性 / 配置编辑 / 用户登录管理）。

旧版 AstrBot 没有 ``register_web_api`` 时自动跳过；任何响应都不包含 token 明文。
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from astrbot.api import logger

from .constants import LOG_PREFIX, PLUGIN_DISPLAY_NAME, PLUGIN_NAME, PLUGIN_VERSION
from .core.providers import (
    PROVIDER_IDS,
    dashboard_sources,
    extra_feature_status,
    provider_capabilities,
)
from .core.utils import to_text

try:  # AstrBot >= 4.30 插件 Web API
    from astrbot.api.web import error_response as _error_response
    from astrbot.api.web import json_response as _json_response
    from astrbot.api.web import request as _web_request
except Exception:  # 旧版本没有 Web API：handler 可以直接返回 dict
    _web_request = None  # type: ignore[assignment]

    def _json_response(data: Any, status_code: int = 200) -> Any:  # type: ignore[misc]
        return data

    def _error_response(message: str, status_code: int = 400) -> Any:  # type: ignore[misc]
        return {"status": "error", "message": message, "status_code": status_code}


class WebUIMixin:
    """WebUI 面板数据与 API handler。"""

    @staticmethod
    def _mask_proxy(value: Any) -> str:
        """隐藏代理 URL 中的账号密码（只保留协议/主机/端口）。"""
        text = to_text(value).strip()
        if not text or "@" not in text:
            return text
        try:
            from urllib.parse import urlsplit, urlunsplit

            parts = urlsplit(text)
            if not parts.username and not parts.password:
                return text
            host = parts.hostname or ""
            if parts.port:
                host = f"{host}:{parts.port}"
            return urlunsplit((parts.scheme, host, parts.path, "", ""))
        except Exception:  # noqa: BLE001 - 解析失败时宁可隐藏
            return "***"

    @staticmethod
    def _astrbot_version() -> str:
        """当前 AstrBot 版本（官方 get_astrbot_version，旧版没有则返回空串）。"""
        try:
            from astrbot.api.util import get_astrbot_version

            return str(get_astrbot_version())
        except Exception:  # noqa: BLE001
            return ""

    def dashboard_status(self) -> dict[str, Any]:
        """Dashboard 面板使用的状态数据（不包含任何密钥/令牌）。"""
        summary = self._summary
        return {
            "display_name": PLUGIN_DISPLAY_NAME,
            "version": PLUGIN_VERSION,
            "astrbot_version": self._astrbot_version(),
            "enabled": bool(summary.get("enable")),
            "sources": dashboard_sources(self),
            "features": extra_feature_status(self),
            "providers": provider_capabilities(),
            "network": {
                "proxy": self._mask_proxy(summary.get("proxy")),
                "timeout": summary.get("timeout"),
                "cache_ttl": summary.get("cache_ttl"),
                "max_concurrent": summary.get("max_concurrent"),
            },
            "render": {
                "mode": summary.get("render_mode"),
                "quality": summary.get("card_quality"),
                "show_cover": bool(summary.get("card_show_cover")),
            },
            "tools": list(self._tool_names),
            "sessions": self.selection.active_count(),
            "session_ttl": summary.get("session_ttl"),
            "option_limit": summary.get("option_limit"),
            "cover_limit": summary.get("cover_limit"),
            "links": {
                "moegirl": "https://zh.moegirl.org.cn/",
                "bangumi": "https://bgm.tv/",
                "anilist": "https://anilist.co/",
                "trace_moe": "https://trace.moe/",
            },
        }

    def _register_web_views(self) -> None:
        """向 Dashboard 注册插件 Web API（旧版 AstrBot 不支持时静默跳过）。"""
        if self._views_registered:
            return
        register = getattr(self.context, "register_web_api", None)
        if not callable(register):
            return
        try:
            register(f"/{PLUGIN_NAME}/status", self.web_api_status, ["GET"], "插件状态概览")
            register(f"/{PLUGIN_NAME}/check", self.web_api_check, ["POST"], "测试数据源连通性")
            register(
                f"/{PLUGIN_NAME}/config",
                self.web_api_config,
                ["GET", "POST"],
                "读取 / 保存全部插件配置",
            )
            register(
                f"/{PLUGIN_NAME}/accounts",
                self.web_api_accounts,
                ["GET"],
                "已登录用户信息列表（不含令牌）",
            )
            register(
                f"/{PLUGIN_NAME}/accounts/action",
                self.web_api_account_action,
                ["POST"],
                "管理用户登录信息（绑定/退出/清除缓存/刷新收藏）",
            )
            register(
                f"/{PLUGIN_NAME}/subscriptions",
                self.web_api_subscriptions,
                ["GET"],
                "逐会话每日新番订阅列表（含已关闭记录）",
            )
            register(
                f"/{PLUGIN_NAME}/subscriptions/action",
                self.web_api_subscription_action,
                ["POST"],
                "保存/新增/移除逐会话订阅（开关与推送时间）",
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"{LOG_PREFIX} 注册插件 Web API 失败（旧版 AstrBot？）: {exc}")
            return
        self._views_registered = True

    def _unregister_web_views(self) -> None:
        """停用/重载时从宿主路由表移除本插件 Web API（4.30.5 无官方反注册接口）。"""
        apis = getattr(self.context, "registered_web_apis", None)
        if not isinstance(apis, list):
            return
        prefix = f"/{PLUGIN_NAME}/"
        try:
            apis[:] = [
                api
                for api in apis
                if not (isinstance(api, (tuple, list)) and api and str(api[0]).startswith(prefix))
            ]
            self._views_registered = False
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"{LOG_PREFIX} 移除插件 Web API 失败: {exc}")

    def _terminated_response(self) -> Any | None:
        """已 terminate 的旧实例即使仍被宿主路由引用也不再处理请求。"""
        if getattr(self, "_terminated", False):
            return _error_response("插件已停用或正在重载，请刷新页面后重试", status_code=503)
        return None

    @staticmethod
    def _web_method() -> str:
        """当前 Web API 请求的 HTTP 方法（离线单测/旧宿主无 request 时返回空串）。"""
        try:
            return to_text(getattr(_web_request, "method", "")).upper()
        except Exception:  # noqa: BLE001
            return ""

    @staticmethod
    async def _web_json_payload() -> dict[str, Any]:
        """读取当前请求的 JSON body；解析失败或无 request 上下文时返回空 dict。"""
        if _web_request is None:
            return {}
        try:
            payload = await _web_request.json(default={})
        except Exception:  # noqa: BLE001
            return {}
        return payload if isinstance(payload, dict) else {}

    async def web_api_status(self, **_kwargs: Any) -> Any:
        """GET status：Dashboard 面板首屏数据。"""
        dead = self._terminated_response()
        if dead is not None:
            return dead
        return _json_response(self.dashboard_status())

    async def web_api_check(self, **_kwargs: Any) -> Any:
        """POST check：对四个数据源各做一次轻量探测，返回耗时与结果。"""
        dead = self._terminated_response()
        if dead is not None:
            return dead

        async def probe(kind: str) -> dict[str, Any]:
            started = time.perf_counter()
            ok = False
            message = ""
            try:
                if kind == "bangumi":
                    if self.bangumi is None:
                        raise RuntimeError("未启用 Bangumi 查询")
                    rows = await self.bangumi.search("命运石之门", limit=1)
                    ok = bool(rows)
                    message = f"搜索成功，返回 {len(rows)} 条" if ok else "返回 0 条结果"
                elif kind == "moegirl":
                    if self.moegirl is None:
                        raise RuntimeError("未启用萌娘百科查询")
                    rows = await self.moegirl.search("御坂美琴", limit=1)
                    ok = bool(rows)
                    message = f"搜索成功，返回 {len(rows)} 条" if ok else "返回 0 条结果"
                elif kind == "anilist":
                    if self.anilist is None:
                        raise RuntimeError("未启用 AniList")
                    rows = await self.anilist.search("Steins;Gate", limit=1)
                    ok = bool(rows)
                    message = f"搜索成功，返回 {len(rows)} 条" if ok else "返回 0 条结果"
                else:
                    if self.tracemoe is None:
                        raise RuntimeError("未启用 trace.moe")
                    quota = await self.tracemoe.me()
                    total = quota.get("quota")
                    used = quota.get("quota_used") or 0
                    ok = total is not None
                    if total is not None:
                        message = f"配额 {max(0, int(total) - int(used))}/{int(total)}（24h）"
                    else:
                        message = "配额信息缺失"
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:240] or type(exc).__name__
            return {
                "ok": ok,
                "ms": int((time.perf_counter() - started) * 1000),
                "message": message,
            }

        probes = await asyncio.gather(*(probe(kind) for kind in PROVIDER_IDS))
        results = dict(zip(PROVIDER_IDS, probes, strict=True))
        return _json_response({"results": results})

    async def web_api_config(self, **_kwargs: Any) -> Any:
        """GET / POST config：读取全部配置表单（secret 不回传明文）或校验并保存。"""
        dead = self._terminated_response()
        if dead is not None:
            return dead
        from .core import console

        if self._web_method() == "POST":
            payload = await self._web_json_payload()
            ok, errors = await console.apply_config_updates(self, payload)
            if not ok:
                return _error_response("；".join(errors) or "保存配置失败", status_code=400)
            return _json_response(
                {
                    "ok": True,
                    "message": "配置已保存并生效",
                    "config": console.build_config_payload(self),
                }
            )
        return _json_response(console.build_config_payload(self))

    async def web_api_accounts(self, **_kwargs: Any) -> Any:
        """GET accounts：列出所有已登录用户的公开信息（永不含 access_token）。"""
        dead = self._terminated_response()
        if dead is not None:
            return dead
        from .core import console

        try:
            # 每次加载账号页：先从 Bangumi 拉取各用户最新收藏（远端为准）
            data = await console.list_accounts(self, refresh=True)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"{LOG_PREFIX} 读取用户登录信息失败：{type(exc).__name__}: {exc}")
            return _error_response("读取用户登录信息失败", status_code=500)
        return _json_response(data)

    async def web_api_account_action(self, **_kwargs: Any) -> Any:
        """POST accounts/action：绑定/更新令牌、退出登录、清除缓存、刷新收藏。"""
        dead = self._terminated_response()
        if dead is not None:
            return dead
        from .core import console

        payload = await self._web_json_payload()
        action = to_text(payload.get("action")).strip()
        user_key = to_text(payload.get("user_key")).strip()
        try:
            if action == "bind":
                token = to_text(payload.get("token")).strip()
                result = await console.bind_account(self, user_key, token)
            elif action == "logout":
                result = await console.logout_account(self, user_key)
            elif action == "clear_shelf":
                result = await console.clear_user_shelf(self, user_key)
            elif action == "sync":
                result = await console.sync_account(self, user_key)
            else:
                return _error_response("不支持的操作", status_code=400)
        except ValueError as exc:
            return _error_response(str(exc) or "请求参数错误", status_code=400)
        except Exception as exc:  # noqa: BLE001
            # 注意：绝不记录请求体（可能包含个人令牌）；bind 失败时日志也不带异常详情。
            detail = (
                type(exc).__name__
                if action == "bind"
                else f"{type(exc).__name__}: {str(exc)[:160]}"
            )
            logger.warning(f"{LOG_PREFIX} 用户登录信息操作失败（{action}）：{detail}")
            return _error_response(
                f"操作失败：{str(exc)[:240] or type(exc).__name__}",
                status_code=502 if action == "bind" else 400,
            )
        return _json_response({"ok": True, **result})

    async def web_api_subscriptions(self, **_kwargs: Any) -> Any:
        """GET subscriptions：逐会话订阅列表（含关闭记录、全局开关与默认时间）。"""
        dead = self._terminated_response()
        if dead is not None:
            return dead
        from .core import console

        try:
            data = await console.list_subscriptions(self)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"{LOG_PREFIX} 读取订阅列表失败：{type(exc).__name__}: {exc}")
            return _error_response("读取订阅列表失败", status_code=500)
        return _json_response(data)

    async def web_api_subscription_action(self, **_kwargs: Any) -> Any:
        """POST subscriptions/action：save（更新/新增）、delete（移除整条记录）。"""
        dead = self._terminated_response()
        if dead is not None:
            return dead
        from .core import console

        payload = await self._web_json_payload()
        action = to_text(payload.get("action")).strip()
        try:
            if action == "save":
                result = await console.save_subscription(self, payload)
            elif action == "delete":
                result = await console.delete_subscription(self, payload.get("scope"))
            else:
                return _error_response("不支持的操作", status_code=400)
        except ValueError as exc:
            return _error_response(str(exc) or "请求参数错误", status_code=400)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                f"{LOG_PREFIX} 订阅操作失败（{action}）：{type(exc).__name__}: {str(exc)[:160]}"
            )
            return _error_response(
                f"操作失败：{str(exc)[:240] or type(exc).__name__}", status_code=500
            )
        return _json_response({"ok": True, **result})
