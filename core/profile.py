"""Bangumi 个人资料卡：统计账号信息并生成可渲染的卡片数据 / 文本降级。

所有数据由调用方从 Bangumi 实时拉取（``/v0/me`` + 全部收藏）后传入，
这里只做纯统计与格式化，便于单元测试。
"""

from __future__ import annotations

import time
from collections import Counter
from typing import Any

from .bangumi import MAX_USER_COLLECTIONS
from .shelf import (
    STATUS_NAMES,
    STATUS_ORDER,
    SUBJECT_TYPE_LABELS,
    _safe_int,
    shelf_stats,
)

TYPE_ORDER = [2, 1, 4, 3, 5, 6]
PROFILE_TOP_WORKS = 12
PROFILE_RECENT_ITEMS = 10
TYPE_COLORS = {
    "动画": "#ff7a9c",
    "书籍": "#8b7cf6",
    "游戏": "#5fb7ff",
    "音乐": "#f6b04c",
    "三次元": "#62d3a6",
    "同人": "#c48cff",
    "其他": "#9aa4b2",
}
STATUS_COLORS = {
    "在看": "#ff6b8d",
    "想看": "#8b7cf6",
    "看过": "#4fc3a1",
    "搁置": "#f2b45e",
    "抛弃": "#a8aebd",
}


def _format_timestamp(value: Any, fmt: str = "%Y-%m-%d %H:%M") -> str:
    try:
        stamp = int(value)
    except (TypeError, ValueError):
        return ""
    if stamp <= 0:
        return ""
    try:
        return time.strftime(fmt, time.localtime(stamp))
    except (OverflowError, OSError, ValueError):
        return ""


def _date_only(value: Any) -> str:
    text = str(value or "").strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return text[:16]


def _pct(count: int, total: int) -> int:
    if total <= 0:
        return 0
    return max(0, min(100, round(count * 100 / total)))


def build_profile_stats(
    profile: dict[str, Any], shelf: dict[str, Any], *, now: int | None = None
) -> dict[str, Any]:
    """由 Bangumi 资料 + 收藏快照构建个人主页统计。"""
    items = [entry for entry in (shelf.get("items") or {}).values() if isinstance(entry, dict)]
    base = shelf_stats(shelf)
    by_status = {code: int(base["by_status"].get(code, 0)) for code in STATUS_ORDER}
    total = len(items)
    status_rows = [
        {
            "name": STATUS_NAMES[code],
            "count": by_status[code],
            "pct": _pct(by_status[code], total),
            "color": STATUS_COLORS.get(STATUS_NAMES[code], "#8b7cf6"),
        }
        for code in STATUS_ORDER
    ]

    type_counts: dict[int, int] = {}
    for entry in items:
        code = _safe_int(entry.get("subject_type"))
        type_counts[code] = type_counts.get(code, 0) + 1
    type_rows: list[dict[str, Any]] = []
    for code in TYPE_ORDER:
        count = type_counts.get(code, 0)
        if count <= 0:
            continue
        label = SUBJECT_TYPE_LABELS.get(code, "其他")
        type_rows.append(
            {
                "name": label,
                "count": count,
                "pct": _pct(count, total),
                "color": TYPE_COLORS.get(label, "#9aa4b2"),
            }
        )
    other = sum(count for code, count in type_counts.items() if code not in TYPE_ORDER)
    if other:
        type_rows.append(
            {
                "name": "其他",
                "count": other,
                "pct": _pct(other, total),
                "color": TYPE_COLORS["其他"],
            }
        )
    type_rows.sort(key=lambda row: -int(row["count"]))

    rated = [entry for entry in items if _safe_int(entry.get("rate")) > 0]
    comments = [entry for entry in items if str(entry.get("comment") or "").strip()]
    episode_total = sum(
        max(0, _safe_int(entry.get("ep_status")))
        for entry in items
        if _safe_int(entry.get("subject_type")) in (2, 5)
    )
    tag_counter: Counter[str] = Counter()
    for entry in items:
        for tag in entry.get("tags") or []:
            name = str(tag).strip()
            if name:
                tag_counter[name] += 1
    tag_rows = [{"name": name, "count": count} for name, count in tag_counter.most_common(10)]

    top_entries = sorted(
        rated,
        key=lambda entry: (
            -_safe_int(entry.get("rate")),
            -_safe_int(entry.get("ep_status")),
            str(entry.get("title") or ""),
        ),
    )[:PROFILE_TOP_WORKS]
    top_works = [
        {
            "title": str(entry.get("title") or "未命名"),
            "image": str(entry.get("image") or ""),
            "rate": _safe_int(entry.get("rate")),
            "type": SUBJECT_TYPE_LABELS.get(_safe_int(entry.get("subject_type")), ""),
        }
        for entry in top_entries
    ]

    recent_entries = sorted(
        items,
        key=lambda entry: (
            str(entry.get("remote_updated_at") or ""),
            _safe_int(entry.get("updated_at")),
        ),
        reverse=True,
    )[:PROFILE_RECENT_ITEMS]
    recent = [
        {
            "title": str(entry.get("title") or "未命名"),
            "status": STATUS_NAMES.get(_safe_int(entry.get("status")), "—"),
            "rate": _safe_int(entry.get("rate")),
            "type": SUBJECT_TYPE_LABELS.get(_safe_int(entry.get("subject_type")), ""),
            "updated": _date_only(entry.get("remote_updated_at")),
        }
        for entry in recent_entries
    ]

    stamp = int(now if now is not None else time.time())
    nickname = str(profile.get("nickname") or profile.get("username") or "Bangumi 用户")
    collection_limit = _safe_int(shelf.get("limit")) or MAX_USER_COLLECTIONS
    truncated = bool(shelf.get("truncated"))
    truncated_note = (
        f"收藏超过 {collection_limit} 条，仅统计前 {collection_limit} 条" if truncated else ""
    )
    return {
        "nickname": nickname,
        "username": str(profile.get("username") or ""),
        "user_id": _safe_int(profile.get("id") or profile.get("user_id")),
        "avatar": str(profile.get("avatar_large") or profile.get("avatar") or ""),
        "sign": str(profile.get("sign") or "").strip(),
        "reg_time": _date_only(profile.get("reg_time")),
        "total": total,
        "by_status": by_status,
        "status_rows": status_rows,
        "type_rows": type_rows,
        "rated_count": len(rated),
        "avg_score": round(float(base.get("avg_score") or 0.0), 2),
        "episode_total": episode_total,
        "comment_count": len(comments),
        "tag_rows": tag_rows,
        "top_works": top_works,
        "recent": recent,
        "updated_at": stamp,
        "updated_label": _format_timestamp(stamp),
        "remote_total": _safe_int(shelf.get("remote_total")) or total,
        "truncated": truncated,
        "truncated_note": truncated_note,
        "collection_limit": collection_limit,
    }


def compose_profile_text(profile: dict[str, Any], stats: dict[str, Any]) -> str:
    """个人主页卡的文本降级（图片失败或纯文本偏好）。"""
    nickname = str(stats.get("nickname") or profile.get("nickname") or "Bangumi 用户")
    username = str(stats.get("username") or profile.get("username") or "")
    lines = [f"🎀 {nickname} 的 Bangumi 个人主页"]
    meta = [
        part for part in (f"@{username}" if username else "", f"UID {stats.get('user_id')}") if part
    ]
    if stats.get("reg_time"):
        meta.append(f"注册于 {stats['reg_time']}")
    if meta:
        lines.append(" · ".join(meta))
    sign = str(stats.get("sign") or "").strip()
    if sign:
        lines.append(f"签名：{sign}")
    lines.append("─" * 18)
    lines.append(
        f"收藏总数 {stats.get('total', 0)} ｜ 已评分 {stats.get('rated_count', 0)}"
        f" ｜ 平均分 {stats.get('avg_score', 0):.2f} ｜ 追番 {stats.get('episode_total', 0)} 集"
    )
    lines.append(
        "状态："
        + " ｜ ".join(f"{row['name']} {row['count']}" for row in stats.get("status_rows", []))
    )
    if stats.get("type_rows"):
        lines.append(
            "类型：" + " ｜ ".join(f"{row['name']} {row['count']}" for row in stats["type_rows"])
        )
    if stats.get("tag_rows"):
        lines.append(
            "常用标签："
            + " ｜ ".join(f"{row['name']}×{row['count']}" for row in stats["tag_rows"][:8])
        )
    if stats.get("top_works"):
        lines.append(
            "最高分："
            + " ｜ ".join(f"《{work['title']}》★{work['rate']}" for work in stats["top_works"])
        )
    if stats.get("recent"):
        lines.append(
            "最近更新："
            + " ｜ ".join(f"《{item['title']}》{item['status']}" for item in stats["recent"])
        )
    note = "数据来自 Bangumi 实时拉取"
    if stats.get("truncated_note"):
        note += f"（{stats['truncated_note']}）"
    if stats.get("updated_label"):
        note += f" · {stats['updated_label']}"
    lines.append(note)
    return "\n".join(lines)


__all__ = ["build_profile_stats", "compose_profile_text"]
