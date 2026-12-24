"""每会话渲染偏好（picture / auto / text）与持久化逻辑。"""

from __future__ import annotations

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from .constants import LOG_PREFIX
from .core.utils import to_text


class PrefsMixin:
    """偏好读取、生效与持久化（依赖 self.context.storage 与 self._prefs）。"""

    @staticmethod
    def _pref_key(scope: str) -> str:
        return f"pref:render_mode:{scope}"

    async def _load_prefs(self) -> None:
        """从 AstrBot 插件 KV 存储（context.storage）恢复每会话渲染偏好。"""
        storage = getattr(self, "storage", None) or getattr(self.context, "storage", None)
        if storage is None:
            return
        try:
            keys = await storage.keys()
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"{LOG_PREFIX} 读取偏好失败: {exc}")
            return
        prefix = "pref:render_mode:"
        for key in keys or []:
            if not isinstance(key, str) or not key.startswith(prefix):
                continue
            try:
                value = to_text(await storage.get(key, ""))
            except Exception:  # noqa: BLE001
                continue
            if value in ("图片卡片", "自动", "纯文本"):
                self._prefs[key[len(prefix) :]] = value

    def _render_mode_for(self, event: AstrMessageEvent) -> str:
        """当前会话生效的输出形式：会话偏好优先于全局配置。"""
        try:
            scope = self._scope(event)
        except Exception:  # noqa: BLE001
            scope = ""
        override = self._prefs.get(scope)
        if override in ("图片卡片", "自动", "纯文本"):
            return override
        return self._render_mode

    async def _set_render_pref(self, event: AstrMessageEvent, mode: str) -> bool:
        """设置（或清除，mode 为空）本会话的输出偏好；返回是否已持久化。"""
        scope = self._scope(event)
        key = self._pref_key(scope)
        storage = getattr(self, "storage", None) or getattr(self.context, "storage", None)
        if mode in ("", "默认"):
            self._prefs.pop(scope, None)
            if storage is None:
                return False
            try:
                await storage.delete(key)
                return True
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"{LOG_PREFIX} 清除偏好失败: {exc}")
                return False
        if mode not in ("图片卡片", "自动", "纯文本"):
            raise ValueError(f"不支持的输出形式: {mode}")
        self._prefs[scope] = mode
        if storage is None:
            return False
        try:
            await storage.set(key, mode)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"{LOG_PREFIX} 保存偏好失败: {exc}")
            return False
