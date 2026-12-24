"""每日新番简报：订阅存储 + 到期判断 + 今日新番内容生成。

订阅按会话保存：``digest:v1:{scope}`` →
``{session: unified_msg_origin, time: "08:30", enabled: true, last_date: "YYYY-MM-DD", owner: 用户键, updated_at}``。
每个会话独立设置是否开启与推送时间；关闭时保留记录（``enabled: false``），可随时重新开启或改时间。

推送内容只包含**当日更新（Bangumi 放送表）的新番**：名称 + 封面渲染成一张图片；
文本 ``compose_digest`` 在渲染不可用时作为降级。调度器通过 ``context.send_message`` 主动发送，
调度循环位于 ``CommandsMixin``（真实 AstrBot 宿主才启动）。
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from .shelf import DIGEST_PREFIX
from .utils import to_text

_TIME_RE = re.compile(r"^\s*(\d{1,2})(?:\s*[:：]\s*(\d{0,2}))?\s*$")
WEEKDAY_NAMES_CN = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
MAX_DIGEST_ITEMS = 24


def parse_digest_time(value: Any, default: str = "") -> str | None:
    """解析 8 / 8:30 / 08：30 / 20:05 → HH:MM；非法返回 None。"""
    text = to_text(value).strip()
    if not text:
        return default or None
    match = _TIME_RE.match(text)
    if not match:
        return None
    hour = int(match.group(1))
    minute_text = match.group(2)
    minute = int(minute_text) if minute_text else 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


class SubscriptionStore:
    """按会话保存订阅记录（context.storage）。"""

    def __init__(self, storage: Any = None) -> None:
        self.storage = storage

    async def get(self, scope: str) -> dict[str, Any] | None:
        if self.storage is None:
            return None
        try:
            value = await self.storage.get(DIGEST_PREFIX + scope, None)
        except Exception:  # noqa: BLE001
            return None
        return value if isinstance(value, dict) else None

    async def save(self, scope: str, record: dict[str, Any]) -> bool:
        if self.storage is None:
            return False
        try:
            await self.storage.set(DIGEST_PREFIX + scope, dict(record))
            return True
        except Exception:  # noqa: BLE001
            return False

    async def delete(self, scope: str) -> bool:
        if self.storage is None:
            return False
        try:
            await self.storage.delete(DIGEST_PREFIX + scope)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def list_all(self, *, include_disabled: bool = False) -> list[tuple[str, dict[str, Any]]]:
        """列出订阅记录；默认只返回已开启的（调度/计数用）。"""
        if self.storage is None:
            return []
        try:
            keys = await self.storage.keys()
        except Exception:  # noqa: BLE001
            return []
        result: list[tuple[str, dict[str, Any]]] = []
        for key in keys or []:
            if not isinstance(key, str) or not key.startswith(DIGEST_PREFIX):
                continue
            try:
                value = await self.storage.get(key, None)
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(value, dict):
                continue
            if include_disabled or value.get("enabled", True):
                result.append((key[len(DIGEST_PREFIX) :], value))
        return result

    async def count(self) -> int:
        return len(await self.list_all())

    async def count_all(self) -> int:
        return len(await self.list_all(include_disabled=True))


def is_due(record: dict[str, Any], now: dt.datetime | None = None) -> bool:
    """当前是否应发送：记录开启、今天没发过、且已到设定时间（重启后补发）。"""
    if not isinstance(record, dict) or not record.get("enabled", True):
        return False
    moment = now or dt.datetime.now()
    if record.get("last_date") == moment.date().isoformat():
        return False
    target = parse_digest_time(record.get("time"))
    if not target:
        return False
    return moment.strftime("%H:%M") >= target


def _short_date(moment: dt.datetime) -> str:
    return f"{moment.strftime('%Y-%m-%d')}（{WEEKDAY_NAMES_CN[moment.weekday()]}）"


def select_today_items(
    calendar_days: list[dict[str, Any]] | None, now: dt.datetime | None = None
) -> list[dict[str, Any]]:
    """从 Bangumi 放送表中取出「今天」这一天的条目（纯函数）。"""
    moment = now or dt.datetime.now()
    weekday_id = moment.isoweekday()
    weekday_name = WEEKDAY_NAMES_CN[moment.weekday()]
    for day in calendar_days or []:
        if not isinstance(day, dict):
            continue
        day_id: int | None = None
        try:
            day_id = int(day.get("weekday_id"))
        except (TypeError, ValueError):
            day_id = None
        matches_id = day_id == weekday_id
        matches_name = not day.get("weekday_id") and to_text(day.get("weekday")) == weekday_name
        if matches_id or matches_name:
            return [item for item in day.get("items") or [] if isinstance(item, dict)]
    return []


async def build_digest_payload(plugin: Any, *, now: dt.datetime | None = None) -> dict[str, Any]:
    """抓取 Bangumi 放送表并整理出今日新番（用于图片卡片与文本）。"""
    moment = now or dt.datetime.now()
    calendar_days: list[dict[str, Any]] = []
    calendar_error = ""
    bgm = getattr(plugin, "bangumi", None)
    if bgm is None:
        calendar_error = "Bangumi 查询已在插件配置中关闭"
    else:
        try:
            calendar_days = await bgm.get_calendar()
        except Exception as exc:  # noqa: BLE001
            calendar_error = str(exc)[:160]
    items = select_today_items(calendar_days, moment)
    return {
        "now": moment,
        "date_label": moment.strftime("%Y-%m-%d"),
        "weekday_label": WEEKDAY_NAMES_CN[moment.weekday()],
        "items": items,
        "total": len(items),
        "calendar_days": calendar_days,
        "calendar_error": calendar_error,
    }


def compose_digest(
    calendar_days: list[dict[str, Any]] | None,
    shelf: dict[str, Any] | None = None,
    nickname: str = "",
    *,
    now: dt.datetime | None = None,
    calendar_error: str = "",
    max_items: int = MAX_DIGEST_ITEMS,
) -> str:
    """合成今日新番的纯文本（渲染不可用时的降级；仅包含今日放送新番）。

    ``shelf`` / ``nickname`` 为旧版兼容参数，现已不参与内容生成。
    """
    moment = now or dt.datetime.now()
    items = select_today_items(calendar_days, moment)
    lines = [f"📺 今日新番 · {_short_date(moment)}"]

    if calendar_error:
        lines.append("今日新番数据暂时获取失败，稍后重试即可。")
    elif not items:
        lines.append("今日 Bangumi 放送表暂无可展示的新番。")
    else:
        limit = max(1, int(max_items or MAX_DIGEST_ITEMS))
        shown = items[:limit]
        lines.append(
            f"今日共 {len(items)} 部新番"
            + (f"（展示前 {len(shown)} 部）" if len(items) > limit else "")
            + "："
        )
        for item in shown:
            meta = []
            if item.get("air_date"):
                meta.append(to_text(item["air_date"]))
            if item.get("rating"):
                meta.append(to_text(item["rating"]))
            suffix = f"（{'，'.join(meta)}）" if meta else ""
            lines.append(
                f"  - {to_text(item.get('name')) or '未命名'}（ID {item.get('id')}）{suffix}"
            )
        if len(items) > len(shown):
            lines.append(f"  …… 还有 {len(items) - len(shown)} 部")

    lines.extend(
        [
            "",
            "发送 /冻鳗 订阅 HH:MM 可每天自动收到这张新番图；/冻鳗 今日新番 可随时手动查看。",
            "回复 /冻鳗 订阅 关闭 可关闭本会话推送；数据来自 Bangumi 放送表。",
        ]
    )
    return "\n".join(lines).strip()


async def build_digest(
    plugin: Any, record: dict[str, Any] | None = None, *, now: dt.datetime | None = None
) -> str:
    """根据当前放送表生成今日新番纯文本（网络失败时仍返回可读降级文本）。

    ``record`` 仅为兼容旧调用保留；内容不再依赖个人书架或订阅者信息。
    """
    payload = await build_digest_payload(plugin, now=now)
    return compose_digest(
        payload["calendar_days"],
        now=payload["now"],
        calendar_error=payload["calendar_error"],
    )


__all__ = [
    "DIGEST_PREFIX",
    "MAX_DIGEST_ITEMS",
    "WEEKDAY_NAMES_CN",
    "SubscriptionStore",
    "build_digest",
    "build_digest_payload",
    "compose_digest",
    "is_due",
    "parse_digest_time",
    "select_today_items",
]
