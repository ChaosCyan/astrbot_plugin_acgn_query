"""Dashboard 插件页 Web API（状态概览 / 连通性检查）。

旧版 AstrBot 没有 ``register_web_api`` 时自动跳过；数据中不包含任何密钥。
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from astrbot.api import logger

from .constants import LOG_PREFIX, PLUGIN_DISPLAY_NAME, PLUGIN_NAME, PLUGIN_VERSION
from .core.utils import to_text

try:  # AstrBot >= 4.30 插件 Web API
    from astrbot.api.web import json_response as _json_response
except Exception:  # 旧版本没有 Web API：handler 可以直接返回 dict

    def _json_response(data: Any, status_code: int = 200) -> Any:  # type: ignore[misc]
        return data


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
            "sources": [
                {
                    "id": "bangumi",
                    "name": "Bangumi",
                    "enabled": bool(summary.get("bangumi_enabled")),
                    "detail": f"重试 {summary.get('bangumi_retry', 2)} 次"
                    + ("，备用 API 已配置" if summary.get("bangumi_fallback") else "")
                    + ("，Access Token 已配置" if summary.get("bangumi_token") else ""),
                },
                {
                    "id": "moegirl",
                    "name": "萌娘百科",
                    "enabled": bool(summary.get("moegirl_enabled")),
                    "detail": "匿名只读 · 标题前缀匹配",
                },
            ],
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
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"{LOG_PREFIX} 注册插件 Web API 失败（旧版 AstrBot？）: {exc}")
            return
        self._views_registered = True

    async def web_api_status(self, **_kwargs: Any) -> Any:
        """GET status：Dashboard 面板首屏数据。"""
        return _json_response(self.dashboard_status())

    async def web_api_check(self, **_kwargs: Any) -> Any:
        """POST check：对各数据源做一次轻量搜索，返回耗时与结果。"""

        async def probe(kind: str) -> dict[str, Any]:
            started = time.perf_counter()
            ok = False
            message = ""
            try:
                if kind == "bangumi":
                    if self.bangumi is None:
                        raise RuntimeError("未启用 Bangumi 查询")
                    rows = await self.bangumi.search("命运石之门", limit=1)
                else:
                    if self.moegirl is None:
                        raise RuntimeError("未启用萌娘百科查询")
                    rows = await self.moegirl.search("御坂美琴", limit=1)
                ok = bool(rows)
                message = f"搜索成功，返回 {len(rows)} 条" if ok else "返回 0 条结果"
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:240] or type(exc).__name__
            return {
                "ok": ok,
                "ms": int((time.perf_counter() - started) * 1000),
                "message": message,
            }

        bangumi, moegirl = await asyncio.gather(probe("bangumi"), probe("moegirl"))
        return _json_response({"results": {"bangumi": bangumi, "moegirl": moegirl}})
