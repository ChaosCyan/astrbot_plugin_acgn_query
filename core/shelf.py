"""个人 ACGN 书架 + Bangumi 账号登录 + **远端为准（remote-first）** 收藏管理。

存储模型（``self.storage``，键值均 JSON）：
- ``bangumi:account:v1:{平台}:{发送者ID}`` → 该用户的 Bangumi 个人令牌与账号信息；
- ``shelf:v1:{平台}:{发送者ID}`` → **Bangumi 远端收藏的本地缓存快照**（按 subject_id 索引）。

策略（v1.4.5 起取消双向同步）：
1. 所有修改都**直接写 Bangumi**：``/冻鳗 想看|在看|看过|搁置|抛弃``、评分、短评、进度先读取
   远端当前收藏（保留已有评分/短评/标签），合并改动后 POST 到 Bangumi；写入失败不会假装成功，
   也不会留下待推送的「本地脏数据」；
2. 每次需要书架/统计/个人资料时，**先调用 ``fetch_remote_shelf`` 从 Bangumi 重新拉取全部收藏**，
   覆盖本地缓存快照后再展示；
3. 本地只有缓存价值：``/冻鳗 同步``（别名 ``刷新``）= 重新拉取远端；不再推送本地修改，
   也不再有 dirty / 冲突合并；
4. 剧集进度（动画/三次元）通过 Bangumi 剧集收藏接口写入；书籍进度走 ep_status/vol_status。

所有 Bangumi 写操作都要求用户已用**自己的个人令牌**登录；不同 AstrBot 用户的数据完全隔离。
"""

from __future__ import annotations

import re
import time
from typing import Any

from .bangumi import MAX_USER_COLLECTIONS, BangumiClient
from .http import HttpError
from .utils import clamp, parse_ascii_int, to_text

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


def parse_status(value: Any) -> int | None:
    """把中文状态 / 英文别名 / 数字解析为 Bangumi 收藏类型 1-5。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value in STATUS_NAMES else None
    text = to_text(value).strip()
    number = parse_ascii_int(text)
    if number is not None:
        return number if number in STATUS_NAMES else None
    return STATUS_ALIASES.get(text.lower()) or STATUS_ALIASES.get(text)


def parse_subject_type(value: Any) -> int:
    """解析条目类型：兼容真实 v0 的整数 ``type``、字符串数字、中文/英文名称。"""
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return value if value in SUBJECT_TYPE_LABELS else 0
    if isinstance(value, float) and value.is_integer():
        number = int(value)
        return number if number in SUBJECT_TYPE_LABELS else 0
    text = to_text(value).strip()
    number = parse_ascii_int(text)
    if number is not None:
        return number if number in SUBJECT_TYPE_LABELS else 0
    return TYPE_NAME_TO_ID.get(text.lower()) or TYPE_NAME_TO_ID.get(text) or 0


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
    if isinstance(rating_text, dict):
        # 真实 /v0/subjects/{id} 的 rating 是对象 {"score": 8.8, ...}
        try:
            score = rating_text.get("score")
            return round(float(score), 1) if score is not None else None
        except (TypeError, ValueError):
            return None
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
    raw_type = overrides.pop("subject_type", None)
    if raw_type is None:
        raw_type = subject.get("subject_type")
    if raw_type is None:
        raw_type = subject.get("type")
    subject_type = parse_subject_type(raw_type)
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
        "private": False,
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
    entry["updated_at"] = _safe_int(entry.get("updated_at"), int(time.time()))
    return entry


def normalize_remote_collection(item: dict[str, Any]) -> dict[str, Any] | None:
    """把 Bangumi ``UserSubjectCollection`` 转成缓存条目。"""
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
        "private": bool(item.get("private")),
        "updated_at": int(time.time()),
        "remote_updated_at": to_text(item.get("updated_at")),
    }


def collection_payload(entry: dict[str, Any]) -> dict[str, Any]:
    """收藏条目 → Bangumi 收藏写接口 payload（保留评分/短评/标签/进度）。"""
    payload: dict[str, Any] = {
        "type": _safe_int(entry.get("status")) or 1,
        "rate": clamp(_safe_int(entry.get("rate")), 0, 10, 0),
        "comment": to_text(entry.get("comment")),
    }
    tags = [to_text(tag) for tag in (entry.get("tags") or []) if to_text(tag)]
    payload["tags"] = tags
    # 保留条目的私密标记，避免直接写评分/进度时把私密收藏意外公开
    payload["private"] = bool(entry.get("private"))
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


async def fetch_remote_shelf(
    bgm: BangumiClient,
    account: dict[str, Any],
    *,
    max_items: int = MAX_USER_COLLECTIONS,
    page_size: int = 50,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """从 Bangumi 拉取全部收藏并构造全新的缓存快照（绝不读旧本地内容）。"""
    username = to_text(account.get("username"))
    token = to_text(account.get("access_token"))
    if not username or not token:
        raise HttpError("尚未登录 Bangumi 账号")
    total_fetcher = getattr(bgm, "fetch_all_user_collections_with_total", None)
    total_known = callable(total_fetcher)
    if callable(total_fetcher):
        rows, remote_total = await total_fetcher(
            username, token, max_items=max_items, page_size=page_size
        )
        remote_total = max(int(remote_total or 0), len(rows))
    else:
        rows = await bgm.fetch_all_user_collections(
            username, token, max_items=max_items, page_size=page_size
        )
        remote_total = len(rows)
    items: dict[str, dict[str, Any]] = {}
    for row in rows:
        entry = normalize_remote_collection(row)
        if entry is not None:
            items[str(entry["subject_id"])] = entry
    now = int(time.time())
    truncated = remote_total > max_items or (not total_known and len(rows) >= max_items)
    shelf = {
        "version": SHELF_VERSION,
        "items": items,
        "updated_at": now,
        "remote_total": remote_total,
        "truncated": truncated,
        "limit": max_items,
    }
    return shelf, {
        "remote_total": remote_total,
        "truncated": truncated,
        "fetched_at": now,
        "limit": max_items,
    }


def _merge_subject_metadata(entry: dict[str, Any], subject: dict[str, Any]) -> dict[str, Any]:
    base = entry_from_subject(subject)
    for key in ("subject_type", "title", "original", "image", "eps", "date", "score"):
        if not entry.get(key):
            entry[key] = base.get(key)
    return entry


async def update_remote_collection(
    bgm: BangumiClient,
    account: dict[str, Any],
    subject: dict[str, Any],
    *,
    status: int | None = None,
    rate: int | None = None,
    comment: str | None = None,
    ep_status: int | None = None,
    default_status: int = 2,
    auto_doing: bool = False,
    push_episodes: bool = False,
) -> dict[str, Any]:
    """远端为准的单条写入：先读 Bangumi 当前收藏（保留已有字段）→ 合并 → POST。

    返回写入后从 Bangumi 重新读取到的最新条目（读回失败时返回本次合并的条目）。
    """
    username = to_text(account.get("username"))
    token = to_text(account.get("access_token"))
    subject_id = _safe_int(subject.get("id") or subject.get("subject_id"))
    if not username or not token:
        raise HttpError("尚未登录 Bangumi 账号")
    if not subject_id:
        raise HttpError("条目缺少 Bangumi ID")
    row = await bgm.get_user_collection(username, subject_id, token)
    entry = normalize_remote_collection(row) if row else None
    if entry is None:
        entry = entry_from_subject(subject, subject_id=subject_id, status=default_status)
    else:
        _merge_subject_metadata(entry, subject)
    subject_type = _safe_int(entry.get("subject_type"))
    if status is not None:
        parsed = _safe_int(status)
        if parsed not in STATUS_NAMES:
            raise ValueError(f"不支持的收藏状态：{status}")
        entry["status"] = parsed
    elif row is None:
        entry["status"] = default_status
    elif auto_doing and _safe_int(entry.get("status")) in (0, 1):
        entry["status"] = 3
    if rate is not None:
        entry["rate"] = clamp(_safe_int(rate), 0, 10, 0)
    if comment is not None:
        entry["comment"] = to_text(comment)
    if ep_status is not None:
        entry["ep_status"] = max(0, _safe_int(ep_status))
    await bgm.post_user_collection(subject_id, collection_payload(entry), token)
    if push_episodes and subject_type in (2, 5) and ep_status is not None:
        await push_episode_progress(bgm, token, entry)
    entry["subject_id"] = subject_id
    entry["subject_type"] = subject_type
    entry["updated_at"] = int(time.time())
    try:
        fresh_row = await bgm.get_user_collection(username, subject_id, token)
    except Exception:  # noqa: BLE001 - 写已成功；读回失败时用合并条目
        fresh_row = None
    fresh = normalize_remote_collection(fresh_row) if fresh_row else None
    if fresh is None:
        return entry
    # 以刚写入的字段为准（Bangumi 的章节进度可能异步更新）
    for key in ("status", "rate", "comment", "tags", "ep_status", "vol_status"):
        fresh[key] = entry.get(key)
    for key in ("title", "original", "image", "eps", "date", "score", "subject_type"):
        if not fresh.get(key):
            fresh[key] = entry.get(key)
    return fresh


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
    "TYPE_NAME_TO_ID",
    "UserDataStore",
    "collection_payload",
    "default_shelf",
    "entry_from_subject",
    "fetch_remote_shelf",
    "format_shelf_stats",
    "format_shelf_text",
    "normalize_remote_collection",
    "parse_status",
    "parse_subject_type",
    "push_episode_progress",
    "shelf_stats",
    "sorted_shelf_entries",
    "update_remote_collection",
    "user_key_from_event",
]
