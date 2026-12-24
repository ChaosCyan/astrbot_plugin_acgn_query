"""个人 ACGN 书架 + Bangumi 账号登录 + 双向同步。

存储模型（``context.storage``，键值均 JSON）：
- ``bangumi:account:v1:{平台}:{发送者ID}`` → 该用户的 Bangumi 个人令牌与账号信息；
- ``shelf:v1:{平台}:{发送者ID}`` → 该用户的书架（按 subject_id 索引）。

同步策略（last-write-wins + dirty 优先，避免静默覆盖）：
1. 本地修改先落盘并标 ``dirty``；在线时立即 push 到 Bangumi，失败保留 dirty；
2. ``/冻鳗 同步`` 先拉取远端全部收藏：
   - 本地非 dirty 条目以远端为准（远端删除则本地移除）；
   - 本地 dirty 条目保留并在第二步推送到 Bangumi；
   - 远端没有、本地 dirty 的新条目会创建；
3. 剧集进度（动画/三次元）通过 Bangumi 剧集收藏接口同步；书籍进度走 ep_status/vol_status。

所有 Bangumi 写操作都要求用户已用**自己的个人令牌**登录；不同 AstrBot 用户的数据完全隔离。
"""

from __future__ import annotations

import re
import time
from typing import Any

from .bangumi import BangumiClient
from .http import HttpError
from .utils import clamp, to_text

SHELF_VERSION = 1
ACCOUNT_PREFIX = "bangumi:account:v1:"
SHELF_PREFIX = "shelf:v1:"
DIGEST_PREFIX = "digest:v1:"  # 供订阅/日报模块共用

STATUS_NAMES = {1: "想看", 2: "看过", 3: "在看", 4: "搁置", 5: "抛弃"}
STATUS_ALIASES = {
    "想看": 1,
    "wish": 1,
    "wishlist": 1,
    "在看": 3,
    "doing": 3,
    "看过": 2,
    "done": 2,
    "completed": 2,
    "搁置": 4,
    "onhold": 4,
    "on_hold": 4,
    "hold": 4,
    "抛弃": 5,
    "dropped": 5,
    "drop": 5,
}
STATUS_ORDER = [3, 1, 2, 4, 5]

SUBJECT_TYPE_LABELS = {1: "书籍", 2: "动画", 3: "音乐", 4: "游戏", 5: "三次元", 6: "同人"}
TYPE_NAME_TO_ID = {
    "书籍": 1,
    "book": 1,
    "动画": 2,
    "番剧": 2,
    "anime": 2,
    "音乐": 3,
    "music": 3,
    "游戏": 4,
    "game": 4,
    "真人剧": 5,
    "三次元": 5,
    "真人": 5,
    "real": 5,
    "同人": 6,
}
SYNC_FIELDS = (
    "status",
    "rate",
    "comment",
    "tags",
    "ep_status",
    "vol_status",
    "title",
    "original",
    "image",
    "eps",
    "date",
    "score",
    "subject_type",
)


def parse_status(value: Any) -> int | None:
    """把中文状态 / 英文别名 / 数字解析为 Bangumi 收藏类型 1-5。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value in STATUS_NAMES else None
    text = to_text(value).strip()
    if text.isdigit():
        number = int(text)
        return number if number in STATUS_NAMES else None
    return STATUS_ALIASES.get(text.lower()) or STATUS_ALIASES.get(text)


def user_key_from_event(event: Any) -> str:
    """AstrBot 用户身份键：平台 + 发送者 ID（跨群/私聊同一用户共享书架）。"""
    platform = ""
    sender = ""
    try:
        platform = to_text(event.get_platform_name()).strip()
    except Exception:  # noqa: BLE001
        platform = ""
    try:
        sender = to_text(event.get_sender_id()).strip()
    except Exception:  # noqa: BLE001
        sender = ""
    if not sender:
        sender = to_text(getattr(event, "unified_msg_origin", "")).strip() or "unknown"
    return f"{platform or 'unknown'}:{sender}"


def default_shelf() -> dict[str, Any]:
    return {"version": SHELF_VERSION, "items": {}}


class UserDataStore:
    """基于 context.storage 的用户账号 / 书架存储。"""

    def __init__(self, storage: Any = None) -> None:
        self.storage = storage

    @property
    def available(self) -> bool:
        return self.storage is not None

    async def _get(self, key: str, default: Any = None) -> Any:
        if self.storage is None:
            return default
        try:
            value = await self.storage.get(key, default)
        except Exception:  # noqa: BLE001
            return default
        return default if value is None else value

    async def _set(self, key: str, value: Any) -> bool:
        if self.storage is None:
            return False
        try:
            await self.storage.set(key, value)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def _delete(self, key: str) -> bool:
        if self.storage is None:
            return False
        try:
            await self.storage.delete(key)
            return True
        except Exception:  # noqa: BLE001
            return False

    # ------------------------------------------------------------ 账号
    async def get_account(self, user_key: str) -> dict[str, Any] | None:
        value = await self._get(ACCOUNT_PREFIX + user_key)
        return value if isinstance(value, dict) and value.get("access_token") else None

    async def save_account(self, user_key: str, account: dict[str, Any]) -> bool:
        return await self._set(ACCOUNT_PREFIX + user_key, dict(account))

    async def clear_account(self, user_key: str) -> bool:
        return await self._delete(ACCOUNT_PREFIX + user_key)

    async def list_account_keys(self) -> list[str]:
        if self.storage is None:
            return []
        try:
            keys = await self.storage.keys()
        except Exception:  # noqa: BLE001
            return []
        return [
            key[len(ACCOUNT_PREFIX) :]
            for key in keys or []
            if isinstance(key, str) and key.startswith(ACCOUNT_PREFIX)
        ]

    async def account_count(self) -> int:
        return len(await self.list_account_keys())

    # ------------------------------------------------------------ 书架
    async def get_shelf(self, user_key: str) -> dict[str, Any]:
        value = await self._get(SHELF_PREFIX + user_key)
        if not isinstance(value, dict) or not isinstance(value.get("items"), dict):
            return default_shelf()
        value.setdefault("version", SHELF_VERSION)
        return value

    async def save_shelf(self, user_key: str, shelf: dict[str, Any]) -> bool:
        return await self._set(SHELF_PREFIX + user_key, shelf)

    async def clear_shelf(self, user_key: str) -> bool:
        return await self._delete(SHELF_PREFIX + user_key)

    async def shelf_keys(self) -> list[str]:
        if self.storage is None:
            return []
        try:
            keys = await self.storage.keys()
        except Exception:  # noqa: BLE001
            return []
        return [
            key[len(SHELF_PREFIX) :]
            for key in keys or []
            if isinstance(key, str) and key.startswith(SHELF_PREFIX)
        ]

    async def shelf_entry_total(self) -> int:
        total = 0
        for user_key in await self.shelf_keys():
            shelf = await self.get_shelf(user_key)
            total += len(shelf.get("items") or {})
        return total


def _parse_score(value: Any, rating_text: Any = None) -> float | None:
    try:
        if value is not None and not isinstance(value, bool):
            return round(float(value), 1)
    except (TypeError, ValueError):
        pass
    match = re.search(r"\d+(?:\.\d+)?", to_text(rating_text))
    if match:
        try:
            return round(float(match.group()), 1)
        except ValueError:
            return None
    return None


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def entry_from_subject(subject: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    """从 Bangumi brief（get_subject / browse_subjects）构造书架条目。"""
    subject_id = _safe_int(
        overrides.pop("subject_id", None) or subject.get("subject_id") or subject.get("id")
    )
    raw_type = overrides.pop("subject_type", None) or subject.get("subject_type")
    if raw_type is None:
        raw_type = TYPE_NAME_TO_ID.get(to_text(subject.get("type")).strip(), 0)
    try:
        subject_type = int(raw_type or 0)
    except (TypeError, ValueError):
        subject_type = 0
    original = to_text(subject.get("original")) or to_text(subject.get("name"))
    title = to_text(subject.get("title")) or to_text(subject.get("name_cn")) or original
    image = to_text(subject.get("image"))
    if not image and isinstance(subject.get("images"), dict):
        images = subject["images"]
        image = to_text(images.get("common") or images.get("medium") or images.get("large"))
    entry = {
        "subject_id": subject_id,
        "subject_type": subject_type,
        "title": title or f"ID {subject_id}",
        "original": original,
        "image": image,
        "eps": _safe_int(subject.get("eps_count") or subject.get("eps") or 0),
        "date": to_text(subject.get("date")),
        "score": _parse_score(subject.get("score"), subject.get("rating")),
        "status": 0,
        "rate": 0,
        "comment": "",
        "tags": [],
        "ep_status": 0,
        "vol_status": 0,
        "dirty": True,
        "progress_dirty": False,
        "updated_at": int(time.time()),
        "remote_updated_at": "",
    }
    entry.update(overrides)
    entry["subject_type"] = subject_type
    entry["status"] = _safe_int(entry.get("status"))
    entry["rate"] = clamp(_safe_int(entry.get("rate")), 0, 10, 0)
    entry["ep_status"] = max(0, _safe_int(entry.get("ep_status")))
    entry["vol_status"] = max(0, _safe_int(entry.get("vol_status")))
    entry["comment"] = to_text(entry.get("comment"))
    entry["tags"] = [to_text(tag) for tag in (entry.get("tags") or []) if to_text(tag)]
    entry["dirty"] = bool(entry.get("dirty", True))
    entry["progress_dirty"] = bool(entry.get("progress_dirty", False))
    entry["updated_at"] = _safe_int(entry.get("updated_at"), int(time.time()))
    return entry


def normalize_remote_collection(item: dict[str, Any]) -> dict[str, Any] | None:
    """把 Bangumi ``UserSubjectCollection`` 转成书架条目（dirty=False）。"""
    if not isinstance(item, dict):
        return None
    subject_id = _safe_int(item.get("subject_id"))
    if not subject_id:
        return None
    subject = item.get("subject") if isinstance(item.get("subject"), dict) else {}
    subject_type = _safe_int(item.get("subject_type") or subject.get("type"))
    title = to_text(subject.get("name_cn")) or to_text(subject.get("name")) or f"ID {subject_id}"
    original = to_text(subject.get("name"))
    images = subject.get("images") if isinstance(subject.get("images"), dict) else {}
    image = to_text(images.get("common") or images.get("medium") or images.get("large"))
    tags = [to_text(tag) for tag in (item.get("tags") or []) if to_text(tag)]
    return {
        "subject_id": subject_id,
        "subject_type": subject_type,
        "title": title,
        "original": original,
        "image": image,
        "eps": _safe_int(subject.get("eps")),
        "date": to_text(subject.get("date")),
        "score": _parse_score(subject.get("score"), subject.get("score")),
        "status": _safe_int(item.get("type")),
        "rate": clamp(_safe_int(item.get("rate")), 0, 10, 0),
        "comment": to_text(item.get("comment")),
        "tags": tags,
        "ep_status": max(0, _safe_int(item.get("ep_status"))),
        "vol_status": max(0, _safe_int(item.get("vol_status"))),
        "dirty": False,
        "progress_dirty": False,
        "updated_at": int(time.time()),
        "remote_updated_at": to_text(item.get("updated_at")),
    }


def collection_payload(entry: dict[str, Any]) -> dict[str, Any]:
    """本地书架条目 → Bangumi 收藏写接口 payload。"""
    payload: dict[str, Any] = {
        "type": _safe_int(entry.get("status")) or 1,
        "rate": clamp(_safe_int(entry.get("rate")), 0, 10, 0),
        "comment": to_text(entry.get("comment")),
    }
    tags = [to_text(tag) for tag in (entry.get("tags") or []) if to_text(tag)]
    payload["tags"] = tags
    if _safe_int(entry.get("subject_type")) == 1:
        # Bangumi 只允许通过条目收藏接口修改书籍的 ep_status / vol_status
        payload["ep_status"] = max(0, _safe_int(entry.get("ep_status")))
        payload["vol_status"] = max(0, _safe_int(entry.get("vol_status")))
    return payload


async def push_episode_progress(
    bgm: BangumiClient, access_token: str, entry: dict[str, Any]
) -> None:
    """把「看到第 N 集」同步到 Bangumi 的章节收藏（仅动画/三次元）。"""
    subject_id = _safe_int(entry.get("subject_id"))
    if not subject_id:
        return
    episodes = await bgm.get_all_episodes(subject_id)
    if not episodes:
        return
    main = [ep for ep in episodes if ep.get("type") in (0, None)] or episodes
    main.sort(key=lambda ep: (_safe_int(ep.get("sort")), _safe_int(ep.get("id"))))
    progress = clamp(_safe_int(entry.get("ep_status")), 0, len(main), 0)
    watched = [_safe_int(ep.get("id")) for ep in main[:progress] if _safe_int(ep.get("id"))]
    unwatched = [_safe_int(ep.get("id")) for ep in main[progress:] if _safe_int(ep.get("id"))]
    if watched:
        await bgm.patch_subject_episode_collection(subject_id, watched, 2, access_token)
    if unwatched:
        await bgm.patch_subject_episode_collection(subject_id, unwatched, 0, access_token)


async def push_shelf_entry(bgm: BangumiClient, access_token: str, entry: dict[str, Any]) -> None:
    """把一个本地条目写入 Bangumi（收藏状态/评分/短评 + 动画剧集进度）。"""
    subject_id = _safe_int(entry.get("subject_id"))
    if not subject_id:
        raise HttpError("书架条目不合法（缺少 Bangumi ID）")
    await bgm.post_user_collection(subject_id, collection_payload(entry), access_token)
    if entry.get("progress_dirty") and _safe_int(entry.get("subject_type")) in (2, 5):
        await push_episode_progress(bgm, access_token, entry)


async def sync_shelf(
    bgm: BangumiClient,
    account: dict[str, Any],
    shelf: dict[str, Any],
    *,
    max_items: int = 500,
) -> dict[str, Any]:
    """双向同步：拉远端 → 合并 → 推送本地 dirty 条目（原地修改 shelf）。"""
    username = to_text(account.get("username"))
    token = to_text(account.get("access_token"))
    if not username or not token:
        raise HttpError("尚未登录 Bangumi 账号")
    local: dict[str, dict[str, Any]] = shelf.setdefault("items", {})
    remote_rows = await bgm.fetch_all_user_collections(
        username, token, max_items=max_items, page_size=50
    )
    complete = len(remote_rows) < max_items
    remote: dict[str, dict[str, Any]] = {}
    for row in remote_rows:
        entry = normalize_remote_collection(row)
        if entry is not None:
            remote[str(entry["subject_id"])] = entry

    pulled = 0
    conflicts = 0
    # 1) 远端 → 本地（本地 dirty 优先，稍后推送）
    for sid, remote_entry in remote.items():
        loc = local.get(sid)
        if loc is None:
            local[sid] = remote_entry
            pulled += 1
        elif loc.get("dirty"):
            conflicts += 1
        else:
            changed = any(loc.get(field) != remote_entry.get(field) for field in SYNC_FIELDS)
            local[sid] = remote_entry
            if changed:
                pulled += 1
    # 远端已删除（且本地非 dirty）→ 本地移除；远端结果被截断时不做删除判断，避免误删
    removed = 0
    if complete:
        for sid in list(local):
            if sid not in remote and not local[sid].get("dirty"):
                local.pop(sid, None)
                removed += 1

    # 2) 本地 dirty → Bangumi
    pushed = 0
    errors: list[str] = []
    for entry in local.values():
        if not entry.get("dirty") and not entry.get("progress_dirty"):
            continue
        try:
            await push_shelf_entry(bgm, token, entry)
        except Exception as exc:  # noqa: BLE001 - 保留 dirty，下次同步重试
            errors.append(str(exc))
            break
        entry["dirty"] = False
        entry["progress_dirty"] = False
        entry["updated_at"] = int(time.time())
        pushed += 1

    shelf["version"] = SHELF_VERSION
    shelf["updated_at"] = int(time.time())
    return {
        "pulled": pulled,
        "removed": removed,
        "pushed": pushed,
        "conflicts": conflicts,
        "remote_total": len(remote),
        "truncated": not complete,
        "errors": errors,
    }


def shelf_stats(shelf: dict[str, Any]) -> dict[str, Any]:
    """书架统计：按状态/类型计数、评分数与平均分。"""
    items = list((shelf.get("items") or {}).values())
    by_status = dict.fromkeys(STATUS_NAMES, 0)
    by_type: dict[str, int] = {}
    rated: list[float] = []
    for entry in items:
        status = _safe_int(entry.get("status"))
        if status in by_status:
            by_status[status] += 1
        type_name = SUBJECT_TYPE_LABELS.get(_safe_int(entry.get("subject_type")), "其他")
        by_type[type_name] = by_type.get(type_name, 0) + 1
        rate = _safe_int(entry.get("rate"))
        if rate > 0:
            rated.append(float(rate))
    return {
        "total": len(items),
        "by_status": by_status,
        "by_type": by_type,
        "rated_count": len(rated),
        "avg_score": round(sum(rated) / len(rated), 2) if rated else 0.0,
    }


def format_shelf_stats(stats: dict[str, Any], *, nickname: str = "") -> str:
    by_status = stats.get("by_status") or {}
    by_type = stats.get("by_type") or {}
    parts = [f"{STATUS_NAMES.get(code, code)} {by_status.get(code, 0)}" for code in STATUS_ORDER]
    lines = []
    if nickname:
        lines.append(f"📚 {nickname} 的 ACGN 书架统计")
    else:
        lines.append("📚 ACGN 书架统计")
    lines.append("收藏总数：" + str(stats.get("total", 0)))
    lines.append("状态分布：" + " ｜ ".join(parts))
    if by_type:
        lines.append("类型分布：" + " ｜ ".join(f"{k} {v}" for k, v in by_type.items()))
    if stats.get("rated_count"):
        lines.append(f"已评分：{stats['rated_count']} 部 ｜ 平均分：{stats['avg_score']}")
    return "\n".join(lines)


def format_shelf_text(entries: list[dict[str, Any]], *, status_label: str = "全部") -> str:
    """书架纯文本列表（用于卡片回退 / 轻量输出）。"""
    if not entries:
        return f"书架（{status_label}）还是空的。搜索条目后发送 /冻鳗 想看 加入吧。"
    lines = [f"📚 我的书架（{status_label}，共 {len(entries)} 部）"]
    for index, entry in enumerate(entries[:30], start=1):
        status = STATUS_NAMES.get(_safe_int(entry.get("status")), "—")
        extras = []
        if _safe_int(entry.get("rate")):
            extras.append(f"★{_safe_int(entry.get('rate'))}")
        if _safe_int(entry.get("ep_status")):
            extras.append(f"进度 {_safe_int(entry.get('ep_status'))}")
        if entry.get("dirty"):
            extras.append("待同步")
        suffix = f"（{'，'.join(extras)}）" if extras else ""
        lines.append(f"{index}. [{status}] {entry.get('title', '')} {suffix}".rstrip())
    if len(entries) > 30:
        lines.append(f"…… 还有 {len(entries) - 30} 部未显示")
    return "\n".join(lines)


def sorted_shelf_entries(shelf: dict[str, Any], status: int | None = None) -> list[dict[str, Any]]:
    entries = list((shelf.get("items") or {}).values())
    if status in STATUS_NAMES:
        entries = [entry for entry in entries if _safe_int(entry.get("status")) == status]
    entries.sort(
        key=lambda entry: (
            STATUS_ORDER.index(_safe_int(entry.get("status")))
            if _safe_int(entry.get("status")) in STATUS_ORDER
            else 99,
            -_safe_int(entry.get("updated_at")),
        )
    )
    return entries


__all__ = [
    "ACCOUNT_PREFIX",
    "DIGEST_PREFIX",
    "SHELF_PREFIX",
    "SHELF_VERSION",
    "STATUS_ALIASES",
    "STATUS_NAMES",
    "STATUS_ORDER",
    "SUBJECT_TYPE_LABELS",
    "SYNC_FIELDS",
    "TYPE_NAME_TO_ID",
    "UserDataStore",
    "collection_payload",
    "default_shelf",
    "entry_from_subject",
    "format_shelf_stats",
    "format_shelf_text",
    "normalize_remote_collection",
    "parse_status",
    "push_episode_progress",
    "push_shelf_entry",
    "shelf_stats",
    "sorted_shelf_entries",
    "sync_shelf",
    "user_key_from_event",
]
