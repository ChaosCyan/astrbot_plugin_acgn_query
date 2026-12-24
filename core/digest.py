"""每日 ACGN 简报：订阅存储 + 到期判断 + 内容生成。

订阅按会话保存：``digest:v1:{scope}`` →
``{session: unified_msg_origin, time: "08:30", enabled: true, last_date: "YYYY-MM-DD", owner: 用户键}``。

调度器位于 ``CommandsMixin``（仅在真实 AstrBot 宿主下启动；离线测试用桩时不启动），
通过 ``context.send_message`` 主动推送到订阅会话。
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from .shelf import DIGEST_PREFIX, STATUS_NAMES, UserDataStore
from .utils import to_text

_TIME_RE = re.compile(r"^\s*(\d{1,2})(?:\s*[:：]\s*(\d{0,2}))?\s*$")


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

    async def list_all(self) -> list[tuple[str, dict[str, Any]]]:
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
            if isinstance(value, dict) and value.get("enabled", True):
                result.append((key[len(DIGEST_PREFIX) :], value))
        return result

    async def count(self) -> int:
        return len(await self.list_all())


def is_due(record: dict[str, Any], now: dt.datetime | None = None) -> bool:
    """当前分钟是否应发送：日期未发过且已到设定时间（允许启动后补发）。"""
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
    weekdays = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
    return f"{moment.strftime('%Y-%m-%d')}（{weekdays[moment.weekday()]}）"


def compose_digest(
    calendar_days: list[dict[str, Any]] | None,
    shelf: dict[str, Any] | None,
    nickname: str = "",
    *,
    now: dt.datetime | None = None,
    calendar_error: str = "",
) -> str:
    """合成每日简报文本（纯函数，便于离线测试）。"""
    moment = now or dt.datetime.now()
    weekday_id = moment.isoweekday()
    lines = [f"📺 ACGN 每日简报 · {_short_date(moment)}"]

    entries = list((shelf or {}).get("items", {}).values()) if isinstance(shelf, dict) else []
    watching = [entry for entry in entries if int(entry.get("status") or 0) == 3]
    today_items: list[dict[str, Any]] = []
    for day in calendar_days or []:
        if isinstance(day, dict) and day.get("weekday_id") == weekday_id:
            today_items = [item for item in day.get("items") or [] if isinstance(item, dict)]
            break
    today_ids = {item.get("id") for item in today_items}

    if nickname:
        lines.append(f"👤 {nickname} 的追番：在看 {len(watching)} 部")
        airing_watch = [
            entry for entry in watching if int(entry.get("subject_id") or 0) in today_ids
        ]
        if airing_watch:
            lines.append("🔥 今日更新（你的追番）：")
            for entry in airing_watch:
                progress = int(entry.get("ep_status") or 0)
                progress_text = f"（已看 {progress} 集）" if progress else ""
                lines.append(f"  - 《{entry.get('title', '')}》{progress_text}")
        elif watching:
            lines.append("今天你的在看列表没有 Bangumi 放送匹配。")
        else:
            lines.append("还没有「在看」的条目：搜索后用 /冻鳗 在看 加入书架吧。")

    if calendar_error:
        lines.append("今日放送数据暂时获取失败，稍后重试即可。")
    elif not today_items:
        lines.append("今日 Bangumi 放送表暂无可展示条目。")
    else:
        lines.append(f"📅 今日放送（Bangumi · 共 {len(today_items)} 部，显示前 15 部）：")
        for item in today_items[:15]:
            meta = []
            if item.get("air_date"):
                meta.append(to_text(item["air_date"]))
            if item.get("rating"):
                meta.append(to_text(item["rating"]))
            suffix = f"（{'，'.join(meta)}）" if meta else ""
            lines.append(f"  - {item.get('name', '')}（ID {item.get('id')}）{suffix}")
        if len(today_items) > 15:
            lines.append(f"  …… 还有 {len(today_items) - 15} 部")

    lines.append("")
    lines.append("回复 /冻鳗 订阅 关闭 可退订；数据来自 Bangumi / 萌娘百科")
    return "\n".join(lines).strip()


async def build_digest(
    plugin: Any, record: dict[str, Any], *, now: dt.datetime | None = None
) -> str:
    """根据订阅记录抓取数据并生成简报（网络失败时仍返回可读降级文本）。"""
    moment = now or dt.datetime.now()
    calendar_days: list[dict[str, Any]] = []
    calendar_error = ""
    bgm = getattr(plugin, "bangumi", None)
    if bgm is not None:
        try:
            calendar_days = await bgm.get_calendar()
        except Exception as exc:  # noqa: BLE001
            calendar_error = str(exc)

    shelf: dict[str, Any] | None = None
    nickname = ""
    owner = to_text(record.get("owner"))
    userdata: UserDataStore | None = getattr(plugin, "userdata", None)
    if owner and userdata is not None:
        account = await userdata.get_account(owner)
        if account:
            shelf = await userdata.get_shelf(owner)
            nickname = to_text(account.get("nickname")) or to_text(account.get("username"))
    return compose_digest(
        calendar_days,
        shelf,
        nickname,
        now=moment,
        calendar_error=calendar_error,
    )


__all__ = [
    "DIGEST_PREFIX",
    "STATUS_NAMES",
    "SubscriptionStore",
    "build_digest",
    "compose_digest",
    "is_due",
    "parse_digest_time",
]
