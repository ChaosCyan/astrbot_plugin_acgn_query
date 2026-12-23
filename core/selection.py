"""多候选结果的选择状态管理。

使用场景：以关键词搜索时常常命中多个条目。插件先列出候选并缓存，
用户再用 ``/acgn select <序号>`` 选择，之后才展示该条目的详细信息。

状态按会话隔离（同一群/同一私聊内共享，不同群互不影响），并带 TTL 过期，
避免内存无限增长。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

# 候选列表的种类
KIND_BANGUMI_SUBJECT = "bangumi_subject"
KIND_MOEGIRL_PAGE = "moegirl_page"


@dataclass
class SelectionItem:
    """一个候选条目。"""

    id: Any = None
    """Bangumi 条目 ID / 萌百 pageid，可能为空。"""

    title: str = ""
    """展示用标题（中文名优先）。"""

    subtitle: str = ""
    """副标题，例如原名、类型、日期、评分。"""

    kind: str = KIND_BANGUMI_SUBJECT
    source: str = ""
    """来源标签：Bangumi / 萌娘百科。"""

    image: str = ""
    """封面图 URL（Bangumi 提供，萌百通常为空）。"""

    def display(self) -> str:
        parts = [self.title or "（无标题）"]
        if self.subtitle:
            parts.append(self.subtitle)
        return " ｜ ".join(parts)


@dataclass
class SessionState:
    """某个会话的最近一次搜索与当前选择。"""

    items: list[SelectionItem] = field(default_factory=list)
    source: str = ""
    keyword: str = ""
    current_index: int = 0
    """1-based；0 表示尚未选择。"""
    current: SelectionItem | None = None
    updated_at: float = field(default_factory=time.monotonic)


class SelectionStore:
    """按会话保存候选列表的内存存储。"""

    def __init__(self, ttl: int = 900, max_sessions: int = 512) -> None:
        self.ttl = max(60, int(ttl))
        # 不要在这里抬高上限，否则调用方传入的小值会被静默忽略
        self.max_sessions = max(1, int(max_sessions))
        self._states: dict[str, SessionState] = {}

    # ------------------------------------------------------------- 内部维护
    def _expired(self, state: SessionState) -> bool:
        return time.monotonic() - state.updated_at > self.ttl

    def _enforce_limit(self) -> None:
        """超出上限时按最近使用时间淘汰最旧的会话。"""
        while len(self._states) > self.max_sessions:
            oldest = min(self._states.items(), key=lambda kv: kv[1].updated_at)[0]
            self._states.pop(oldest, None)

    def _prune(self) -> None:
        now = time.monotonic()
        expired = [key for key, state in self._states.items() if now - state.updated_at > self.ttl]
        for key in expired:
            self._states.pop(key, None)
        self._enforce_limit()

    def _state(self, scope: str, *, create: bool = False) -> SessionState | None:
        state = self._states.get(scope)
        if state is not None:
            if self._expired(state):
                self._states.pop(scope, None)
                state = None
            else:
                return state

        if not create:
            self._prune()
            return None

        state = SessionState()
        self._states[scope] = state
        self._enforce_limit()
        return state

    # ------------------------------------------------------------- 对外接口
    def remember(
        self, scope: str, items: list[SelectionItem], *, source: str = "", keyword: str = ""
    ) -> SessionState:
        """记录一次搜索的候选列表。"""
        state = self._state(scope, create=True)
        assert state is not None
        state.items = list(items)
        state.source = source
        state.keyword = keyword
        state.current_index = 0
        state.current = None
        state.updated_at = time.monotonic()
        return state

    def get(self, scope: str) -> SessionState | None:
        """取当前会话状态（不创建）。"""
        return self._state(scope)

    def select(self, scope: str, index: int) -> SelectionItem | None:
        """按 1-based 序号选择候选。"""
        state = self._state(scope)
        if state is None or not state.items:
            return None
        if index < 1 or index > len(state.items):
            return None
        item = state.items[index - 1]
        state.current = item
        state.current_index = index
        state.updated_at = time.monotonic()
        return item

    def set_current(self, scope: str, item: SelectionItem) -> SessionState:
        """直接设定当前条目（例如用户显式给出了 ID）。"""
        state = self._state(scope, create=True)
        assert state is not None
        state.current = item
        state.current_index = 0
        state.updated_at = time.monotonic()
        return state

    def clear(self, scope: str) -> None:
        self._states.pop(scope, None)

    @property
    def size(self) -> int:
        return len(self._states)

    def active_count(self) -> int:
        """清理过期状态后，当前有效的会话数量（供 WebUI 面板展示）。"""
        self._prune()
        return len(self._states)


def format_option_list(
    items: list[SelectionItem],
    *,
    keyword: str,
    source: str,
    max_items: int = 10,
) -> str:
    """把候选列表渲染成给用户看的编号清单。"""
    if not items:
        return f"没有找到与「{keyword}」相关的条目。"

    shown = items[:max_items]
    lines = [
        f"「{keyword}」匹配到 {len(items)} 个条目" + (f"（{source}）" if source else "") + "：",
        "",
    ]
    for index, item in enumerate(shown, start=1):
        line = f"{index}. {item.title or '（无标题）'}"
        if item.subtitle:
            line += f"\n    {item.subtitle}"
        lines.append(line)
    if len(items) > len(shown):
        lines.append(f"... 还有 {len(items) - len(shown)} 条未显示")
    lines.append("")
    lines.append("请回复  /acgn select <序号>  查看该条目的详细信息（例如 /acgn select 1）")
    lines.append("也可以直接用 ID 查询，例如  /acgn subject 10380")
    return "\n".join(lines)


__all__ = [
    "KIND_BANGUMI_SUBJECT",
    "KIND_MOEGIRL_PAGE",
    "SelectionItem",
    "SelectionStore",
    "SessionState",
    "format_option_list",
]
