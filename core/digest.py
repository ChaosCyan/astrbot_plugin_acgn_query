"""每日新番简报：订阅存储 + 到期判断 + 今日新番内容生成。

订阅按会话保存：``digest:v1:{scope}`` →
``{session: unified_msg_origin, time: "08:30", enabled: true, last_date: "YYYY-MM-DD", owner: 用户键, updated_at}``。
每个会话独立设置是否开启与推送时间；关闭时保留记录（``enabled: false``），可随时重新开启或改时间。

推送内容只包含**当日更新（Bangumi 放送表）的新番**：名称 + 封面渲染成一张图片；
文本 ``compose_digest`` 在渲染不可用时作为降级。调度器通过 ``context.send_message`` 主动发送，
调度循环位于 ``CommandsMixin``（真实 AstrBot 宿主才启动）。
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
from typing import Any

from .shelf import DIGEST_PREFIX
from .utils import to_text

_TIME_RE = re.compile(r"^\s*(\d{1,2})(?:\s*[:：]\s*(\d{0,2}))?\s*$")
_KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
WEEKDAY_NAMES_CN = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
MAX_DIGEST_ITEMS = 24

# AstrBot unique_session 开启后，群聊 session_id 会改写为「发送者_群号」/「发送者%群号」。
# 这些平台在按 UMO 反推群 scope 时需要剥掉隔离后缀（misskey 等未验证平台保持原样）。
_UNIQUE_GROUP_SEPARATORS = {
    "aiocqhttp": "_",
    "slack": "_",
    "matrix": "_",
    "qq_official": "_",
    "lark": "%",
}
_MESSAGE_TYPES = {"GroupMessage", "FriendMessage", "OtherMessage"}


def is_valid_session_umo(session: Any) -> bool:
    """校验 unified_msg_origin 形状：``平台id:消息类型:会话id``。"""
    raw = to_text(session).strip()
    parts = raw.split(":", 2)
    return (
        len(parts) == 3
        and bool(parts[0].strip())
        and parts[1] in _MESSAGE_TYPES
        and bool(parts[2].strip())
    )


def canonical_scope_for_session(session: Any) -> str:
    """由 UMO/会话串推导规范 scope：群聊 → ``group:{平台实例id}:{群号}``。

    平台实例 id 是 UMO 第一段（也是 ``event.get_platform_id()`` 的返回值，默认常为
    ``default``，并非平台类型 ``aiocqhttp``）；群号按平台剥离 unique_session 前缀。
    私聊返回原 UMO；已是 scope 的字符串原样返回。
    """
    raw = to_text(session).strip()
    if not raw:
        return ""
    if raw.startswith(("group:", "private:", "friend:")):
        return raw
    parts = raw.split(":", 2)
    if len(parts) != 3:
        return raw
    platform_id, message_type, session_id = parts
    if "group" not in message_type.lower() or not platform_id or not session_id:
        return raw
    group_id = session_id
    if "%" in group_id:
        # lark unique_session 形如 sender%group_id（即使平台实例 id 不是 "lark"）
        candidate = group_id.rsplit("%", 1)[-1]
        if candidate:
            group_id = candidate
    elif "_" in group_id:
        prefix, suffix = group_id.rsplit("_", 1)
        separator = _UNIQUE_GROUP_SEPARATORS.get(platform_id)
        # 平台实例 id 不一定是类型名（常见 default）：QQ 群号纯数字，
        # Slack 的 Uxxx_Cxxx、Matrix 的 @user_xxx_!room_xxx 也可识别。
        looks_unique = bool(suffix) and (
            separator == "_"
            or suffix.isdigit()
            or (prefix[:1] in ("U", "W", "@") and suffix[:1] in ("C", "G", "D", "!"))
        )
        if looks_unique:
            group_id = suffix
    return f"group:{platform_id}:{group_id}"


async def migrate_subscription_scopes(store: Any) -> int:
    """把旧版按平台类型/隔离后缀生成的重复订阅合并到规范 scope。

    同一 canonical scope 若有多条记录（旧命令侧 + WebUI 侧），以 ``updated_at``
    最新的一条为准（关闭/改时间以最后一次操作为准）；保留较新的 ``last_date``；
    迁移成功后删除旧键。返回变更条数；幂等，可重复调用。
    """
    entries = await store.list_all(include_disabled=True)
    pending: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for scope, record in entries:
        if not isinstance(record, dict):
            continue
        session = record.get("session")
        canonical = canonical_scope_for_session(session)
        if not canonical or canonical == scope:
            continue
        pending.setdefault(canonical, []).append((scope, record))
    changed = 0
    for canonical, items in pending.items():
        existing = await store.get(canonical)
        group = list(items)
        if isinstance(existing, dict):
            group.append((canonical, existing))
        group.sort(key=lambda pair: int(pair[1].get("updated_at") or 0))
        _newest_scope, winner = group[-1]
        merged = dict(winner)
        merged["last_date"] = max(
            (to_text(rec.get("last_date")) for _scope, rec in group), default=""
        )
        if not to_text(merged.get("owner")):
            merged["owner"] = next(
                (
                    to_text(rec.get("owner"))
                    for _scope, rec in reversed(group)
                    if to_text(rec.get("owner"))
                ),
                "",
            )
        if not await store.save(canonical, merged):
            continue
        changed += 1
        old_scopes = {scope for scope, _rec in items if scope != canonical}
        for old_scope in old_scopes:
            await store.delete(old_scope)
            changed += 1
    return changed


# 「日漫」筛选：Bangumi 条目的 meta_tags / tags / 国家地区 infobox 里常见的国家标识。
_JP_TOKENS = {"日本", "日漫", "日本动画", "日番", "日本动漫", "日系"}
_NON_JP_HINTS = (
    "中国",
    "国产",
    "国漫",
    "大陆",
    "美国",
    "欧美",
    "美漫",
    "韩国",
    "法国",
    "英国",
    "德国",
    "加拿大",
    "澳大利亚",
    "阿根廷",
    "西班牙",
    "意大利",
    "俄罗斯",
    "泰国",
    "印度",
    "巴西",
    "墨西哥",
    "港漫",
    "台漫",
)
_JP_EVIDENCE_HINTS = (
    "tokyo mx",
    "bsフジ",
    "tbs",
    "mbs",
    "at-x",
    "animax",
    "nhk",
    "日本テレビ",
    "テレビ東京",
    "フジテレビ",
    "テレビ朝日",
    "tv asahi",
)
_COUNTRY_KEYS = ("国家/地区", "国家", "地区", "制片国家/地区", "制片国家", "国籍")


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
    today = moment.date().isoformat()
    if record.get("last_date") == today:
        return False
    # 当天连续发送失败 3 次后停止重试，避免给不支持的平台每 30 秒刷日志；
    # 不写 last_date，次日仍会正常重试/补发。
    if record.get("retry_suppressed_date") == today:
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


def _token_names(values: Any) -> set[str]:
    """把 Bangumi meta_tags / tags 归一化成小写字符串集合。"""
    result: set[str] = set()
    for value in values or []:
        if isinstance(value, dict):
            value = value.get("name") or value.get("v") or ""
        text = to_text(value).strip().lower()
        if text:
            result.add(text)
    return result


def _infobox_text(detail: dict[str, Any], *, country_only: bool) -> str:
    """提取 infobox 里的国家/地区字段（country_only）或日文证据字段。"""
    pieces: list[str] = []
    for box in detail.get("infobox") or []:
        if not isinstance(box, dict):
            continue
        key = to_text(box.get("key")).strip()
        if country_only:
            if key not in _COUNTRY_KEYS:
                continue
        elif key not in ("原作", "动画制作", "制作", "播放电视台", "官方网站", "出品", "放送开始"):
            continue
        value = box.get("value")
        if isinstance(value, list):
            parts: list[str] = []
            for item in value:
                if isinstance(item, dict):
                    parts.append(to_text(item.get("v") or item.get("value")))
                else:
                    parts.append(to_text(item))
            value = " ".join(parts)
        pieces.append(to_text(value))
    return " ".join(piece for piece in pieces if piece)


def classify_anime_origin(detail: Any) -> str:
    """判断 Bangumi 条目是否为日漫：返回 ``"jp"`` / ``"non_jp"`` / ``"unknown"``。

    依据优先级：meta_tags（最可靠）→ tags → infobox 国家/地区 → 日文假名/日本电视台/官网域名。
    对同时带日本与他国标签的合拍作品按「非日漫」处理（新番日报只保留日漫）。
    """
    if not isinstance(detail, dict):
        return "unknown"
    meta = _token_names(detail.get("meta_tags") or [])
    tags = _token_names(detail.get("tags") or [])

    def _jp(tokens: set[str]) -> bool:
        return any(
            token in _JP_TOKENS or "日漫" in token or "日本动画" in token for token in tokens
        )

    def _non_jp(tokens: set[str]) -> bool:
        return any(any(hint in token for hint in _NON_JP_HINTS) for token in tokens)

    if meta:
        jp, non = _jp(meta), _non_jp(meta)
        if jp and not non:
            return "jp"
        if non:
            return "non_jp"
    if tags:
        jp, non = _jp(tags), _non_jp(tags)
        if jp and not non:
            return "jp"
        if non:
            return "non_jp"

    country = _infobox_text(detail, country_only=True)
    if country:
        if "日本" in country and not any(hint in country for hint in _NON_JP_HINTS):
            return "jp"
        if any(hint in country for hint in _NON_JP_HINTS) or "日本" in country:
            return "non_jp"

    evidence = " ".join(
        [
            to_text(detail.get("name")),
            to_text(detail.get("name_original")),
            _infobox_text(detail, country_only=False),
        ]
    ).lower()
    if (
        _KANA_RE.search(evidence)
        or ".jp" in evidence
        or any(hint in evidence for hint in _JP_EVIDENCE_HINTS)
    ):
        return "jp"
    return "unknown"


def is_japanese_anime(detail: Any) -> bool:
    """纯函数：Bangumi 条目详情是否为日漫（严格判定，未知返回 False）。"""
    return classify_anime_origin(detail) == "jp"


async def filter_japanese_items(
    bgm: Any, items: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """筛选出当日放送表中的日漫（仅对当日条目按需请求详情，结果由 HTTP 缓存复用）。"""
    source = [item for item in items or [] if isinstance(item, dict)]
    if not source:
        return []

    async def _keep(item: dict[str, Any]) -> bool:
        detail: dict[str, Any] | None = None
        if item.get("meta_tags") is not None or item.get("tags"):
            detail = item
        elif bgm is not None and item.get("id") is not None:
            try:
                fetched = await bgm.get_subject(int(item["id"]))
                if isinstance(fetched, dict):
                    detail = {**item, **fetched}
            except Exception:  # noqa: BLE001 - 单条详情失败不拖垮整期日报
                detail = None
        if isinstance(detail, dict):
            verdict = classify_anime_origin(detail)
            if verdict == "jp":
                return True
            if verdict == "non_jp":
                return False
        # 详情缺失时仅用标题假名做保守回退；无证据则不收（只要日漫）。
        return bool(
            _KANA_RE.search(to_text(item.get("name_original")) + " " + to_text(item.get("name")))
        )

    verdicts = await asyncio.gather(*(_keep(item) for item in source), return_exceptions=True)
    return [item for item, keep in zip(source, verdicts, strict=True) if keep is True]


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
    raw_items = select_today_items(calendar_days, moment)
    items = await filter_japanese_items(bgm, raw_items) if raw_items else []
    return {
        "now": moment,
        "date_label": moment.strftime("%Y-%m-%d"),
        "weekday_label": WEEKDAY_NAMES_CN[moment.weekday()],
        "items": items,
        "total": len(items),
        "raw_total": len(raw_items),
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
    items: list[dict[str, Any]] | None = None,
) -> str:
    """合成今日日漫的纯文本（渲染不可用时的降级；仅包含当日放送的日漫）。

    ``shelf`` / ``nickname`` 为旧版兼容参数，现已不参与内容生成；
    ``items`` 可传入已筛选好的日漫列表（``build_digest_payload`` 的结果），
    不传时退化为按星期取全部条目（仅用于纯函数单测/兼容旧调用）。
    """
    moment = now or dt.datetime.now()
    selected = items if items is not None else select_today_items(calendar_days, moment)
    lines = [f"📺 今日新番（日漫） · {_short_date(moment)}"]

    if calendar_error:
        lines.append("今日日漫新番数据暂时获取失败，稍后重试即可。")
    elif not selected:
        lines.append("今日 Bangumi 放送表暂无可展示的日漫新番。")
    else:
        limit = max(1, int(max_items or MAX_DIGEST_ITEMS))
        shown = selected[:limit]
        lines.append(
            f"今日共 {len(selected)} 部日漫"
            + (f"（展示前 {len(shown)} 部）" if len(selected) > limit else "")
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
        if len(selected) > len(shown):
            lines.append(f"  …… 还有 {len(selected) - len(shown)} 部")

    lines.extend(
        [
            "",
            "仅统计日漫（已过滤国产 / 欧美等非日漫条目）。",
            "发送 /冻鳗 订阅 HH:MM 可每天自动收到这张日漫图；/冻鳗 今日新番 可随时手动查看。",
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
        items=payload["items"],
    )


__all__ = [
    "DIGEST_PREFIX",
    "MAX_DIGEST_ITEMS",
    "WEEKDAY_NAMES_CN",
    "SubscriptionStore",
    "build_digest",
    "build_digest_payload",
    "classify_anime_origin",
    "compose_digest",
    "filter_japanese_items",
    "is_due",
    "is_japanese_anime",
    "parse_digest_time",
    "select_today_items",
]
