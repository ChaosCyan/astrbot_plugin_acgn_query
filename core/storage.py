"""插件存储兼容层：新版 ``context.storage`` 与 AstrBot 4.30.5 的 KV API。

AstrBot 4.30.5 的 ``Context`` 没有 ``storage`` 属性；插件通过 Star 继承的
``get_kv_data`` / ``put_kv_data`` / ``delete_kv_data``（``PluginKVStoreMixin``）读写
持久化键值（底层与新版 ``context.storage`` 共用同一份数据）。

本模块提供 ``resolve_storage(plugin, context)``：
- 新版宿主有完整 ``context.storage``（get/set/delete/keys）→ 直接使用；
- 否则若插件提供 KV 三方法 → 返回 ``PluginKVStorage`` 适配器（带 key 索引以支持
  ``keys()`` 枚举，用于多用户账号/书架/逐会话订阅列表）；
- 都没有 → None（旧宿主/纯内存测试则按原逻辑降级）。
"""

from __future__ import annotations

import asyncio
from typing import Any

_INDEX_KEY = "__acgn_storage_index_v1"


class PluginKVStorage:
    """把 AstrBot 4.30.5 的插件 KV API 适配成 ``get/set/delete/keys``。"""

    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin
        self._index: set[str] | None = None
        self._lock: asyncio.Lock | None = None
        self._lock_loop: Any = None

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    async def _load_index(self) -> set[str]:
        if self._index is not None:
            return self._index
        # 读失败必须向上抛：否则会把空集缓存下来，下一次 set 用「只有新键」的索引
        # 覆盖旧索引，导致账号/书架/订阅等旧键永久无法被 keys() 枚举。
        raw = await self.plugin.get_kv_data(_INDEX_KEY, [])
        keys = {key for key in raw if isinstance(key, str)} if isinstance(raw, list) else set()
        self._index = keys
        return keys

    async def _save_index(self, keys: set[str]) -> None:
        # 先更新内存索引再写：写失败时向上抛给调用方，同时后续 set/delete/keys
        # 会带着完整内存索引再次尝试落盘（自愈），不会静默丢失旧键。
        self._index = set(keys)
        await self.plugin.put_kv_data(_INDEX_KEY, sorted(keys))

    async def get(self, key: str, default: Any = None) -> Any:
        try:
            value = await self.plugin.get_kv_data(key, default)
        except Exception:  # noqa: BLE001
            return default
        return default if value is None else value

    async def set(self, key: str, value: Any) -> None:
        async with self._get_lock():
            keys = set(await self._load_index())
            await self.plugin.put_kv_data(key, value)
            keys.add(key)
            # 总是写索引：若上一次索引写失败，本次会自动补写完整索引
            await self._save_index(keys)

    async def delete(self, key: str) -> None:
        async with self._get_lock():
            keys = set(await self._load_index())
            await self.plugin.delete_kv_data(key)
            keys.discard(key)
            await self._save_index(keys)

    async def keys(self) -> list[str]:
        async with self._get_lock():
            return sorted(await self._load_index())


def resolve_storage(plugin: Any, context: Any = None) -> Any:
    """选择当前宿主可用的插件持久化存储（优先 context.storage，其次 Star KV）。"""
    ctx = context if context is not None else getattr(plugin, "context", None)
    storage = getattr(ctx, "storage", None)
    if storage is not None and all(
        callable(getattr(storage, method, None)) for method in ("get", "set", "delete", "keys")
    ):
        return storage
    if all(
        callable(getattr(plugin, method, None))
        for method in ("get_kv_data", "put_kv_data", "delete_kv_data")
    ):
        return PluginKVStorage(plugin)
    return None


__all__ = ["PluginKVStorage", "resolve_storage"]
