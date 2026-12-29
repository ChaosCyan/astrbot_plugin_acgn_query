"""v1.4 新增指令与后台能力（FeatureCommandsMixin）。

包含：
- AniList：多站评分对比、本季新番、相似推荐；
- Bangumi 个人令牌登录（多用户隔离）、**远端为准**的收藏管理、个人主页图卡；
- trace.moe 以图搜番；
- 订阅每日 ACGN 简报（后台循环 + ``context.send_message`` 主动推送）；
- 猜番互动小游戏与随机盲盒。

指令注册壳仍在 ``main.py``；本模块只提供实现体（``_impl_cmd_*``）与辅助方法。
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import datetime as dt
import random
import re
import time
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent
from astrbot.core.star.filter.command import GreedyStr

from .constants import LOG_PREFIX
from .core import bangumi as bgm_fmt
from .core import cards as card_data
from .core.anilist import pick_best_media
from .core.bangumi import MAX_USER_COLLECTIONS
from .core.digest import (
    MAX_DIGEST_ITEMS,
    SubscriptionStore,
    build_digest_payload,
    compose_digest,
    is_due,
    migrate_subscription_scopes,
    parse_digest_time,
)
from .core.logging_utils import log_failure as _log_failure
from .core.profile import build_profile_stats, compose_profile_text
from .core.quiz import (
    BLUR_FALLBACK,
    PIXEL_BLOCKS,
    QUIZ_BASE_SCORE,
    QUIZ_HINT_PENALTY,
    QUIZ_MAX_ATTEMPTS,
    QUIZ_STAGES,
    QUIZ_WRONG_PENALTY,
    build_quiz,
    format_leaderboard,
    parse_choice,
    rank_scores,
    score_breakdown,
    score_for,
    stage_for_attempts,
)
from .core.selection import KIND_BANGUMI_SUBJECT
from .core.shelf import (
    SHELF_VERSION,
    STATUS_NAMES,
    STATUS_ORDER,
    SUBJECT_TYPE_LABELS,
    UserDataStore,
    entry_from_subject,
    fetch_remote_shelf,
    format_shelf_text,
    parse_status,
    shelf_stats,
    sorted_shelf_entries,
    update_remote_collection,
    user_key_from_event,
)
from .core.tracemoe import preview_image_url
from .core.utils import clamp, parse_ascii_int, to_text

LOGIN_HELP = (
    "🔑 Bangumi 账号登录\n"
    "1. 浏览器登录 https://bgm.tv 后打开 https://next.bgm.tv/demo/access-token 生成个人令牌；\n"
    "2. **在私聊中**发送：/冻鳗 登录 <个人令牌>（令牌等同密码，请勿在群里粘贴）；\n"
    "3. 登录成功后可用 /冻鳗 想看、在看、看过、抛弃 等指令**直接管理 Bangumi 收藏**"
    "（评分、短评、进度同样直接写入 Bangumi，立即生效）；\n"
    "4. /冻鳗 我的（或 /冻鳗 统计）把 Bangumi 资料 + 收藏统计渲染成个人主页图片；"
    "/冻鳗 书架、/冻鳗 我的 每次都会先自动从 Bangumi 实时拉取；\n"
    "5. /冻鳗 账号 查看状态，/冻鳗 登出 退出登录（同时清除本地缓存）；\n"
    "6. 管理员也可在 AstrBot 插件的 WebUI 控制台「用户账号」页代为绑定/更新/退出/清除缓存/刷新。\n"
    "每个 AstrBot 用户的登录信息与书架相互独立；个人令牌在 WebUI 中也绝不显示。"
)

QUIZ_RULES = (
    "🎮 像素猜番规则\n"
    "1. 每题给出一张像素化封面和 4 个作品选项，全群共用 3 次作答机会；\n"
    "2. 答错会排除该选项并揭开更多像素；答对/用尽机会/跳过都会揭晓答案与作品详情；\n"
    "3. 首答正确 100 分；答错一次 -25、用一次提示 -20，最低 20 分；\n"
    "4. 发送 /冻鳗 猜 A-D（或 猜A-D / 1-4）作答；/冻鳗 猜 提示 解锁文字线索；\n"
    "5. /冻鳗 猜 跳过 看答案；/冻鳗 猜 排行 看个人积分榜；/冻鳗 猜 结束 结束本局。"
)

_DIGEST_CHECK_INTERVAL = 30.0


def _first_number(text: Any) -> float | None:
    match = re.search(r"\d+(?:\.\d+)?", to_text(text))
    if not match:
        return None
    try:
        return float(match.group())
    except ValueError:
        return None


def _fmt_seconds(value: Any) -> str:
    try:
        total = int(float(value))
    except (TypeError, ValueError):
        return "??:??"
    return f"{total // 60:02d}:{total % 60:02d}"


def _norm_work_title(value: Any) -> str:
    return "".join(ch for ch in to_text(value).lower() if ch.isalnum())


def _pick_image_search_bgm(
    candidates: list[dict[str, Any]],
    match: dict[str, Any],
    *,
    year: Any = None,
) -> dict[str, Any] | None:
    """从 Bangumi 候选里挑与 trace.moe 命中作品最相符的一条（标题优先、年份加权）。"""
    if not candidates:
        return None
    wanted = {
        _norm_work_title(
            match.get(key) or "",
        )
        for key in ("title", "title_english", "title_romaji", "title_native")
    }
    wanted.update(_norm_work_title(item) for item in (match.get("synonyms") or []))
    wanted.discard("")
    target_year: int | None = None
    if year not in (None, ""):
        try:
            target_year = int(year)
        except (TypeError, ValueError):
            target_year = None
    best: dict[str, Any] | None = None
    best_score = -1.0
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            continue
        names = {
            _norm_work_title(candidate.get("name")),
            _norm_work_title(candidate.get("name_cn")),
        }
        names.discard("")
        score = 10.0
        if names & wanted:
            score += 60.0
        elif any(a and b and (a in b or b in a) for a in names for b in wanted):
            score += 35.0
        date_text = to_text(candidate.get("date"))
        if target_year and len(date_text) >= 4 and date_text[:4].isdigit():
            score += max(0.0, 20.0 - 5.0 * abs(int(date_text[:4]) - target_year))
        score -= index * 0.5
        if score > best_score:
            best_score = score
            best = candidate
    return best


class FeatureCommandsMixin:
    """v1.4 新功能指令实现与订阅调度。"""

    # ================================================================ 公共辅助
    async def _refresh_feature_counts(self) -> None:
        """刷新 Dashboard 用的账号/书架/订阅计数（不暴露任何令牌）。"""
        summary = getattr(self, "_summary", {})
        userdata: UserDataStore | None = getattr(self, "userdata", None)
        if userdata is not None:
            try:
                summary["bangumi_accounts"] = await userdata.account_count()
                summary["shelf_entries"] = await userdata.shelf_entry_total()
            except Exception:  # noqa: BLE001
                pass
        try:
            store = SubscriptionStore(
                getattr(self, "storage", None) or getattr(self.context, "storage", None)
            )
            summary["subscription_count"] = await store.count()
        except Exception:  # noqa: BLE001
            pass

    async def _select_candidate_by_index_for_write(
        self, event: AstrMessageEvent, raw_target: str
    ) -> bool:
        """收藏写指令的数字目标：若当前有候选清单且序号有效，按候选序号选中。

        用于 ``/想看 2``、``/评分 2 9``、``/进度 2 5`` 这类紧跟候选卡后的便捷写法，
        避免把候选序号误当成 Bangumi 条目 ID（如 ID 2 → collection 404）。
        """
        number = parse_ascii_int(to_text(raw_target).strip())
        if number is None or number <= 0:
            return False
        scope = self._scope(event)
        state = self.selection.get(scope)
        if state is None or not (1 <= number <= len(state.items)):
            return False
        item = state.items[number - 1]
        if item.kind != KIND_BANGUMI_SUBJECT or not item.id:
            return False
        if self.selection.select(scope, number) is None:
            return False
        self.selection.clear_pending(scope)
        await self._persist_selection(scope)
        return True

    async def _resolve_bangumi_target(
        self,
        event: AstrMessageEvent,
        raw: str,
        *,
        pending_action: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, list[Any], str]:
        """把「ID / 名称 / 当前选中」解析为 Bangumi 条目 brief。

        返回 ``(subject, pending_results, error_text)``；多候选时 pending_results 是
        需要由调用方 yield 的候选清单结果。空 ``raw`` 使用当前选择。
        """
        if self.bangumi is None:
            return None, [], "Bangumi 查询已在插件配置中关闭。"
        raw = to_text(raw).strip()
        scope = self._scope(event)
        # 新一轮目标解析会替换旧候选意图；仅本次多候选且传入 pending_action 时才重新挂起
        if self.selection.clear_pending(scope):
            await self._persist_selection(scope)
        try:
            if not raw:
                current, hint = self._current_or_hint(event)
                if current is None:
                    return None, [], hint
                if current.kind != "bangumi_subject" or not current.id:
                    return None, [], "当前选中的不是 Bangumi 条目，请先搜索并选择一个条目。"
                subject_id = int(current.id)
            elif (numeric_id := parse_ascii_int(raw)) is not None and numeric_id > 0:
                subject_id = numeric_id
            else:
                matches = await self.bangumi.search(
                    raw, limit=int(getattr(self, "_summary", {}).get("option_limit", 10))
                )
                if not matches:
                    return None, [], f"Bangumi 上没有找到「{raw}」，可以换个关键词或直接使用 ID。"
                if len(matches) > 1:
                    items = [self._bangumi_item(item) for item in matches]
                    action_label = (
                        to_text(pending_action.get("label")).strip() if pending_action else ""
                    )
                    action_kind = (
                        to_text(pending_action.get("kind")).strip() or "collection"
                        if pending_action
                        else ""
                    )
                    candidate_hint = ""
                    if pending_action:
                        if action_label:
                            if action_kind == "collection":
                                shortcut = {
                                    "rate": "或直接 /冻鳗 评分 <序号> <0-10>",
                                    "progress": "或直接 /冻鳗 进度 <序号> <集数>",
                                }.get(
                                    to_text(pending_action.get("action")),
                                    f"或直接 /冻鳗 {action_label} <序号>",
                                )
                                candidate_hint = f"回复 /冻鳗 选择 <序号> 后自动继续「{action_label}」；{shortcut}"
                            else:
                                candidate_hint = (
                                    f"回复 /冻鳗 选择 <序号> 后自动继续「{action_label}」"
                                )
                        else:
                            candidate_hint = "回复 /冻鳗 选择 <序号> 后自动继续本次操作"
                    pending = [
                        result
                        async for result in self._send_search_result(
                            event,
                            items,
                            keyword=raw,
                            source="Bangumi",
                            raw_subjects=matches,
                            hint=candidate_hint,
                        )
                    ]
                    if pending_action:
                        action = dict(pending_action)
                        action["kind"] = action_kind or "collection"
                        action["candidate_ids"] = [str(item.id) for item in items]
                        action["owner"] = user_key_from_event(event)
                        action["created_at"] = int(time.time())
                        self.selection.set_pending(scope, action)
                        await self._persist_selection(scope)
                        action_text = f"「{action_label}」" if action_label else "本次"
                        if action_kind != "collection":
                            return (
                                None,
                                pending,
                                f"已列出候选：请发送 /冻鳗 选择 <序号>，选择后会自动继续{action_text}"
                                "（也可直接使用条目 ID）。",
                            )
                        return (
                            None,
                            pending,
                            f"已列出候选：请发送 /冻鳗 选择 <序号>，选择后会自动继续{action_text}操作"
                            "（也可直接使用条目 ID）。",
                        )
                    return (
                        None,
                        pending,
                        "已列出候选：请用 /冻鳗 选择 <序号> 选中后查看详情，"
                        "再发送本指令（或直接使用条目 ID）。",
                    )
                subject_id = int(matches[0]["id"])
            subject = await self.bangumi.get_subject(subject_id)
            # /v0/subjects/{id} 是原始结构（type=int、rating=dict、tags=list、eps）；
            # 合并客户端 brief（type 中文名、rating/rank/tags 文本、eps_count 等）供
            # 对比/推荐/收藏写回等复用，避免把原始值直接当作展示字段。
            normalizer = getattr(self.bangumi, "brief_subject", None)
            if isinstance(subject, dict) and callable(normalizer):
                try:
                    brief = normalizer(subject, full=True)
                    if isinstance(brief, dict):
                        subject = {**subject, **brief}
                except Exception:  # noqa: BLE001 - 归一化失败仍保留原始数据
                    pass
        except Exception as exc:  # noqa: BLE001
            return None, [], f"Bangumi 查询失败：{exc}"
        if not subject or not subject.get("id"):
            return None, [], f"Bangumi 没有找到 ID {subject_id} 的条目。"
        return subject, [], ""

    async def _shelf_context(
        self, event: AstrMessageEvent
    ) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
        user_key = user_key_from_event(event)
        account = await self.userdata.get_account(user_key)
        shelf = await self.userdata.get_shelf(user_key)
        return user_key, account, shelf

    @staticmethod
    def _need_login_text() -> str:
        return "还没有登录 Bangumi 账号。发送 /冻鳗 登录 查看登录方法（需在私聊中提交个人令牌）。"

    @staticmethod
    def _is_private_chat(event: AstrMessageEvent) -> bool:
        try:
            return bool(event.is_private_chat())
        except Exception:  # noqa: BLE001 - 旧平台/测试事件可能没有该方法
            return False

    @staticmethod
    def _without_private_entries(
        shelf: dict[str, Any], is_private: bool
    ) -> tuple[dict[str, Any], int]:
        """群聊展示时隐藏 Bangumi 私密收藏（私聊保留）；返回 (过滤后的书架, 隐藏数)。"""
        if is_private:
            return shelf, 0
        items = shelf.get("items") if isinstance(shelf.get("items"), dict) else {}
        hidden = {
            key for key, entry in items.items() if isinstance(entry, dict) and entry.get("private")
        }
        if not hidden:
            return shelf, 0
        return {**shelf, "items": {k: v for k, v in items.items() if k not in hidden}}, len(hidden)

    def _user_lock(self, user_key: str) -> asyncio.Lock:
        """按 AstrBot 用户串行化账号状态/收藏写入，避免登出与在途刷新互相覆盖。"""
        loop = asyncio.get_running_loop()
        if getattr(self, "_user_locks_loop", None) is not loop:
            self._user_locks = {}
            self._user_locks_loop = loop
        locks = getattr(self, "_user_locks", None)
        if locks is None:
            locks = {}
            self._user_locks = locks
        lock = locks.get(user_key)
        if lock is None:
            lock = asyncio.Lock()
            locks[user_key] = lock
        return lock

    async def _account_is_current(self, user_key: str, account: dict[str, Any]) -> bool:
        """storage 中当前账号是否仍是本次操作使用的令牌/UID（防登出/换号竞态）。"""
        current = await self.userdata.get_account(user_key)
        if not isinstance(current, dict):
            return False
        return to_text(current.get("access_token")) == to_text(
            account.get("access_token")
        ) and current.get("user_id") == account.get("user_id")

    async def _refresh_remote_shelf(
        self, user_key: str, account: dict[str, Any], *, _locked: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """每次需要书架信息：先从 Bangumi 重新拉取全部收藏，覆盖本地缓存快照。"""
        if _locked:
            return await self._refresh_remote_shelf_locked(user_key, account)
        async with self._user_lock(user_key):
            return await self._refresh_remote_shelf_locked(user_key, account)

    async def _refresh_remote_shelf_locked(
        self, user_key: str, account: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """按用户锁内执行：拉取 → 复核账号仍一致 → 写入缓存与 last_sync。"""
        shelf, meta = await fetch_remote_shelf(self.bangumi, account)
        if not await self._account_is_current(user_key, account):
            raise RuntimeError("Bangumi 登录状态已变更，已取消本次刷新")
        if not await self.userdata.save_shelf(user_key, shelf):
            raise RuntimeError("保存收藏缓存失败：插件存储不可用，请稍后重试")
        current = await self.userdata.get_account(user_key)
        if not isinstance(current, dict) or not await self._account_is_current(user_key, account):
            # 极端情况下（外部直接操作 storage）写入间账号被清除：撤销刚写的缓存
            await self.userdata.clear_shelf(user_key)
            raise RuntimeError("Bangumi 登录状态已变更，已取消本次刷新")
        current["last_sync_at"] = int(time.time())
        if not await self.userdata.save_account(user_key, current):
            raise RuntimeError("保存同步时间失败：插件存储不可用，请稍后重试")
        account["last_sync_at"] = current["last_sync_at"]
        await self._refresh_feature_counts()
        return shelf, meta

    async def _update_remote_entry(
        self,
        user_key: str,
        account: dict[str, Any],
        subject: dict[str, Any],
        **updates: Any,
    ) -> dict[str, Any]:
        """直接写 Bangumi（先读远端现有收藏），成功后把最新条目写入缓存。"""
        async with self._user_lock(user_key):
            if not await self._account_is_current(user_key, account):
                raise RuntimeError("Bangumi 登录状态已变更，请重新登录后再试")
            entry = await update_remote_collection(self.bangumi, account, subject, **updates)
            shelf = await self.userdata.get_shelf(user_key)
            shelf.setdefault("items", {})[str(entry["subject_id"])] = entry
            shelf["version"] = SHELF_VERSION
            shelf["updated_at"] = int(time.time())
            if not await self.userdata.save_shelf(user_key, shelf):
                raise RuntimeError(
                    "Bangumi 已写入，但本地收藏缓存保存失败（插件存储不可用）；"
                    "稍后可用 /冻鳗 书架 重新拉取"
                )
            await self._refresh_feature_counts()
            return entry

    @staticmethod
    def _remote_error_text(action: str, exc: Exception) -> str:
        return (
            f"{action}失败：{str(exc)[:200]}\n"
            "未写入任何本地假数据；请检查 Bangumi 令牌 / 网络后重试。"
        )

    # ================================================================ AniList
    async def _find_anilist_media(self, subject: dict[str, Any]) -> dict[str, Any] | None:
        """把 Bangumi 条目对齐到 AniList（按原名/中文名 + 年份）。"""
        if self.anilist is None:
            return None
        year = None
        date = to_text(subject.get("date"))
        if len(date) >= 4 and date[:4].isdigit():
            year = int(date[:4])
        queries: list[str] = []
        for candidate in (subject.get("name"), subject.get("name_cn")):
            text = to_text(candidate).strip()
            if text and text not in queries:
                queries.append(text)
        for query in queries:
            candidates = await self.anilist.search(query, limit=5)
            if not candidates:
                continue
            best = pick_best_media(candidates, query, year=year)
            if best is not None:
                return best
        return None

    @staticmethod
    def _bgm_score_text(subject: dict[str, Any]) -> str:
        rating = to_text(subject.get("rating"))
        return rating.split("/")[0].strip() if rating else "暂无评分"

    @staticmethod
    def _first_number(text: Any) -> float | None:
        match = re.search(r"\d+(?:\.\d+)?", to_text(text))
        if not match:
            return None
        try:
            return float(match.group())
        except ValueError:
            return None

    def _build_compare_payload(
        self, subject: dict[str, Any], media: dict[str, Any] | None
    ) -> dict[str, Any]:
        """整理 Bangumi × AniList 对比卡数据 + 文本降级稿。"""
        title = to_text(subject.get("name_cn")) or to_text(subject.get("name")) or "条目"
        original = to_text(subject.get("name"))
        if original == title:
            original = ""

        bgm_score_text = self._bgm_score_text(subject)
        bgm_score = self._first_number(bgm_score_text)
        rating_text = to_text(subject.get("rating"))
        votes_match = re.search(r"([\d,]+)\s*人", rating_text)
        bgm_votes = votes_match.group(1) if votes_match else ""
        bgm_votes_fmt = ""
        if bgm_votes:
            try:
                bgm_votes_fmt = f"{int(bgm_votes.replace(',', '')):,}"
            except ValueError:
                bgm_votes_fmt = bgm_votes
        bgm_rank = to_text(subject.get("rank")) or "暂无排名"
        bgm_rank_short = re.sub(r"^排名\s*", "", bgm_rank) or "—"
        bgm_eps = to_text(subject.get("eps_count")) or "未知"
        bgm_date = to_text(subject.get("date"))
        bgm_year = bgm_date[:4] or "未知"
        bgm_type = to_text(subject.get("type")) or "未知"
        bgm_platform = to_text(subject.get("platform"))
        bgm_tags = [
            part.strip()
            for part in re.split(r"[、,，/]", to_text(subject.get("tags")))
            if part.strip()
        ][:8]
        bgm_summary = to_text(subject.get("summary"))
        bgm_url = to_text(subject.get("url")) or (
            f"https://bgm.tv/subject/{subject.get('id')}" if subject.get("id") else ""
        )
        bgm_bar = int(round(bgm_score * 10)) if bgm_score is not None else 0
        bgm_bar = max(0, min(100, bgm_bar))

        bgm_stats = [
            {"label": "排名", "value": bgm_rank_short},
            {"label": "评分人数", "value": f"{bgm_votes_fmt} 人" if bgm_votes_fmt else "—"},
            {"label": "集数", "value": f"{bgm_eps} 集"},
            {"label": "首播", "value": bgm_date or "—"},
        ]

        al_score = media.get("score") if media else None
        al_mean = media.get("mean_score") if media else None
        al_eps = media.get("episodes") if media else None
        al_format = to_text(media.get("format")) if media else ""
        al_year = (media.get("season_year") or media.get("start_year")) if media else None
        al_start = to_text(media.get("start_date")) if media else ""
        if not al_start and al_year:
            al_start = str(al_year)
        al_studios = "、".join(media.get("studios") or []) if media else ""
        al_status_raw = to_text(media.get("status")) if media else ""
        status_cn = {
            "FINISHED": "已完结",
            "RELEASING": "连载中",
            "NOT_YET_RELEASED": "未播出",
            "CANCELLED": "已取消",
            "HIATUS": "暂停",
        }
        al_status = status_cn.get(al_status_raw, al_status_raw or "—")
        al_popularity = media.get("popularity") if media else None
        al_favourites = media.get("favourites") if media else None
        al_genres = list(media.get("genres") or []) if media else []
        al_tags: list[str] = []
        for tag in [*al_genres, *(media.get("tags") or [] if media else [])]:
            text = to_text(tag).strip()
            if text and text not in al_tags:
                al_tags.append(text)
        al_tags = al_tags[:10]
        al_score_text = f"{al_score}/100" if al_score is not None else "暂无评分"
        try:
            al_bar = max(0, min(100, int(round(float(al_score))))) if al_score is not None else 0
        except (TypeError, ValueError):
            al_bar = 0

        def _fmt_int(value: Any) -> str:
            try:
                return f"{int(value):,}"
            except (TypeError, ValueError):
                return "—"

        al_stats = [
            {"label": "均分", "value": to_text(al_mean) if al_mean is not None else "—"},
            {"label": "热度", "value": _fmt_int(al_popularity)},
            {"label": "收藏", "value": _fmt_int(al_favourites)},
            {"label": "集数", "value": f"{al_eps} 集" if al_eps else "—"},
        ]

        bgm_side = {
            "key": "bgm",
            "name": "Bangumi",
            "matched": True,
            "score": f"{bgm_score:.1f}" if bgm_score is not None else "—",
            "unit": "/10" if bgm_score is not None else "",
            "score_note": f"{bgm_votes_fmt} 人评分" if bgm_votes_fmt else "Bangumi 评分",
            "bar": bgm_bar,
            "stats": bgm_stats,
        }
        if media is not None:
            al_side = {
                "key": "anilist",
                "name": "AniList",
                "matched": True,
                "score": _fmt_int(al_score) if al_score is not None else "—",
                "unit": "/100" if al_score is not None else "",
                "score_note": f"均分 {al_mean}" if al_mean is not None else "AniList 评分",
                "bar": al_bar,
                "stats": al_stats,
            }
            studio_short = al_studios or "—"
            rows = [
                {"label": "排名", "left": bgm_rank, "right": "不提供排名"},
                {
                    "label": "集数",
                    "left": f"{bgm_eps} 集",
                    "right": f"{al_eps} 集" if al_eps else "—",
                },
                {
                    "label": "类型 / 格式",
                    "left": f"{bgm_type}" + (f" · {bgm_platform}" if bgm_platform else ""),
                    "right": al_format or "—",
                },
                {"label": "首播", "left": bgm_date or "—", "right": al_start or "—"},
                {"label": "状态", "left": "—", "right": al_status},
                {"label": "制作", "left": "—", "right": studio_short},
            ]
            tags = {"bgm": bgm_tags, "anilist": al_tags}
            synopsis = bgm_summary
            if not synopsis and media.get("description"):
                synopsis = bgm_fmt.strip_html_tags(to_text(media.get("description")))
            if bgm_score is not None and al_score is not None:
                diff = bgm_bar - al_bar
                if diff == 0:
                    delta = "两站评分一致"
                elif abs(diff) <= 2:
                    delta = "两站评分接近"
                else:
                    delta = f"Bangumi {'高' if diff > 0 else '低'} {abs(diff)} 分（百分制）"
            else:
                delta = ""
            note = "Bangumi 10 分制按 ×10 折算为百分制；评分、排名与热度为两站当前公开数据。"
            links = [
                {
                    "label": "Bangumi",
                    "text": re.sub(r"^https?://(www\.)?", "", bgm_url),
                    "url": bgm_url,
                },
                {
                    "label": "AniList",
                    "text": re.sub(r"^https?://(www\.)?", "", to_text(media.get("site_url"))),
                    "url": to_text(media.get("site_url")),
                },
            ]
            fallback_lines = [
                f"🎬 多站评分对比｜《{title}》"
                + (f"（{original}）" if original and original != title else ""),
                f"Bangumi：{bgm_score_text} ｜ {bgm_rank} ｜ {bgm_eps} 集 ｜ {bgm_type} ｜ {bgm_year}"
                + (f" ｜ {bgm_votes} 人评分" if bgm_votes else ""),
                f"AniList：{al_score_text} ｜ 均分 {al_mean if al_mean is not None else '—'} ｜ {al_format or '—'} ｜ {al_eps or '未知'} 集 ｜ {al_year or '未知'}"
                + f" ｜ 热度 {_fmt_int(al_popularity)} ｜ 收藏 {_fmt_int(al_favourites)}"
                + f" ｜ 制作：{studio_short}",
                f"标签：Bangumi {'、'.join(bgm_tags) or '—'} ／ AniList {'、'.join(al_tags) or '—'}",
            ]
            if delta:
                fallback_lines.append(f"评分对比：{delta}")
            if synopsis:
                synopsis_short = to_text(synopsis)
                synopsis_short = synopsis_short[:120] + ("……" if len(synopsis_short) > 120 else "")
                fallback_lines.append(f"简介：{synopsis_short}")
            fallback_lines.extend(
                [f"Bangumi：{bgm_url}", f"AniList：{to_text(media.get('site_url'))}"]
            )
            fallback = "\n".join(fallback_lines)
        else:
            al_side = {
                "key": "anilist",
                "name": "AniList",
                "matched": False,
                "score": "—",
                "unit": "",
                "score_note": "未在 AniList 匹配到同名条目",
                "bar": 0,
                "stats": [
                    {"label": "匹配", "value": "未找到"},
                    {"label": "建议", "value": "用原名或罗马音再搜"},
                ],
            }
            rows = [
                {"label": "排名", "left": bgm_rank, "right": "未匹配"},
                {"label": "集数", "left": f"{bgm_eps} 集", "right": "未匹配"},
                {
                    "label": "类型 / 格式",
                    "left": f"{bgm_type}" + (f" · {bgm_platform}" if bgm_platform else ""),
                    "right": "未匹配",
                },
                {"label": "首播", "left": bgm_date or "—", "right": "未匹配"},
                {"label": "状态", "left": "—", "right": "未匹配"},
                {"label": "制作", "left": "—", "right": "未匹配"},
            ]
            tags = {"bgm": bgm_tags, "anilist": []}
            synopsis = bgm_summary
            delta = ""
            note = "未在 AniList 找到同名条目，可尝试用原名/罗马音再搜；以下仅展示 Bangumi 数据。"
            links = [
                {
                    "label": "Bangumi",
                    "text": re.sub(r"^https?://(www\.)?", "", bgm_url),
                    "url": bgm_url,
                }
            ]
            fallback = (
                f"🎬 多站评分对比｜《{title}》\n"
                f"Bangumi：{bgm_score_text} ｜ {bgm_rank} ｜ {bgm_eps} 集 ｜ {bgm_type} ｜ {bgm_year}"
                + (f" ｜ {bgm_votes} 人评分" if bgm_votes else "")
                + f"\n标签：{bgm_tags or '—'}\n"
                "AniList：未匹配到同名条目（中文标题可尝试用原名/罗马音）。\n"
                f"Bangumi：{bgm_url}"
            )

        subtitle_parts = [bgm_type]
        if bgm_platform:
            subtitle_parts.append(bgm_platform)
        subtitle_parts.append(bgm_year)
        subtitle_parts.append(f"{bgm_eps} 集")
        return {
            "title": title,
            "original": original or "",
            "subtitle": " · ".join(part for part in subtitle_parts if part),
            "sides": [bgm_side, al_side],
            "rows": rows,
            "tags": tags,
            "synopsis": synopsis,
            "links": links,
            "delta": delta,
            "note": note,
            "fallback": fallback,
        }

    async def _send_compare_result(self, event: AstrMessageEvent, subject: dict[str, Any]):
        """输出多站对比图卡（渲染失败回退文本）。"""
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        try:
            media = await self._find_anilist_media(subject)
        except Exception as exc:  # noqa: BLE001
            _log_failure("AniList 查询", exc)
            yield event.plain_result(f"AniList 查询失败：{exc}")
            return
        payload = self._build_compare_payload(subject, media)
        covers: dict[str, str] = {}
        if self._render_mode_for(event) != "纯文本":
            try:
                covers["bgm"] = await self.renderer.image_uri(
                    to_text(subject.get("image")), max_width=360
                )
                if media is not None:
                    covers["anilist"] = await self.renderer.image_uri(
                        to_text(media.get("cover_large") or media.get("cover")), max_width=360
                    )
            except Exception as exc:  # noqa: BLE001 - 封面失败不影响文字/卡片
                logger.debug(f"{LOG_PREFIX} 对比卡封面获取失败: {exc}")
        fallback = payload.pop("fallback", "")
        card = card_data.compare_card(covers=covers, **payload)
        async for result in self._send_card(event, "compare", card, fallback):
            yield result

    async def _impl_cmd_compare(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """多站评分对比：Bangumi × AniList；多候选选择后自动继续。"""
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        subject, pending, error = await self._resolve_bangumi_target(
            event,
            "" if args is GreedyStr else to_text(args),
            pending_action={"kind": "compare", "action": "compare", "label": "对比"},
        )
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        async for result in self._send_compare_result(event, subject):
            yield result

    async def _impl_cmd_season(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """AniList 本季新番（按热度）。"""
        event.stop_event()
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        limit = 10
        if raw:
            try:
                limit = clamp(int(raw.split()[0]), 1, 25, 10)
            except ValueError:
                limit = 10
        try:
            season, year, items = await self.anilist.seasonal(limit=limit)
        except Exception as exc:  # noqa: BLE001
            _log_failure("AniList 查询", exc)
            yield event.plain_result(f"AniList 本季新番查询失败：{exc}")
            return
        if not items:
            yield event.plain_result(f"AniList 暂时没有 {year} {season} 的数据。")
            return
        season_cn = {"WINTER": "冬季", "SPRING": "春季", "SUMMER": "夏季", "FALL": "秋季"}.get(
            season, season
        )
        rows = []
        lines = [f"📺 {year} {season_cn}新番（AniList 热度 · 前 {len(items)} 部）"]
        for index, item in enumerate(items, start=1):
            score = item.get("score")
            rows.append(
                {
                    "left": to_text(item.get("format")) or "ANIME",
                    "main": to_text(item.get("title")),
                    "right": f"★{score}" if score is not None else "—",
                }
            )
            extra = []
            if item.get("episodes"):
                extra.append(f"{item['episodes']} 集")
            if item.get("season_year"):
                extra.append(str(item["season_year"]))
            if item.get("next_airing"):
                extra.append(f"更新至第 {item['next_airing'].get('episode')} 集")
            lines.append(
                f"{index}. {item.get('title')}（{'，'.join(extra) or '—'}，★{score if score is not None else '—'}）"
            )
        lines.append("数据来源：AniList")
        fallback = "\n".join(lines)
        async for result in self._send_list_card(
            event,
            kind="本季新番",
            title=f"{year} {season_cn}新番",
            subtitle="AniList 热度排行 · 回复 /冻鳗 推荐 <作品> 找相似",
            rows=rows,
            url="https://anilist.co/search/anime/this-season",
            note="AniList 数据（默认过滤成人内容）",
            fallback=fallback,
        ):
            yield result

    async def _send_recommend_result(self, event: AstrMessageEvent, subject: dict[str, Any]):
        """输出 AniList 相似推荐列表卡。"""
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        try:
            media = await self._find_anilist_media(subject)
            if media is None:
                yield event.plain_result(
                    "没有在 AniList 找到对应条目；可以换用原名/罗马音搜索，或用 /冻鳗 相关 查看 Bangumi 关联作品。"
                )
                return
            recs = await self.anilist.recommendations(int(media["id"]), limit=8)
        except Exception as exc:  # noqa: BLE001
            _log_failure("AniList 查询", exc)
            yield event.plain_result(f"AniList 推荐查询失败：{exc}")
            return
        if not recs:
            yield event.plain_result("AniList 暂时没有这部作品的相似推荐。")
            return
        title = to_text(subject.get("name_cn")) or to_text(subject.get("name")) or "该作品"
        rows = []
        lines = [f"✨ 喜欢《{title}》的人还喜欢（AniList 推荐）"]
        for index, item in enumerate(recs, start=1):
            score = item.get("score")
            year = item.get("season_year") or ""
            pub = " · ".join(
                part for part in (to_text(item.get("format")), str(year) if year else "") if part
            )
            rows.append(
                {
                    "left": f"★{score}" if score is not None else to_text(item.get("format")),
                    "main": to_text(item.get("title")),
                    "right": pub,
                }
            )
            lines.append(
                f"{index}. {item.get('title')}（{pub or '—'}，★{score if score is not None else '—'}）"
            )
        lines.append("数据来源：AniList 推荐")
        fallback = "\n".join(lines)
        async for result in self._send_list_card(
            event,
            kind="相似推荐",
            title=f"《{title}》的相似作品",
            subtitle="AniList 推荐 · 回复 /冻鳗 对比 <作品> 看多站评分",
            rows=rows,
            url=to_text(media.get("site_url")),
            note=f"基于 AniList：{media.get('title')}",
            fallback=fallback,
        ):
            yield result

    async def _send_recommend_result(self, event: AstrMessageEvent, subject: dict[str, Any]):
        """输出 AniList 相似推荐列表卡。"""
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        try:
            media = await self._find_anilist_media(subject)
            if media is None:
                yield event.plain_result(
                    "没有在 AniList 找到对应条目；可以换用原名/罗马音搜索，或用 /冻鳗 相关 查看 Bangumi 关联作品。"
                )
                return
            recs = await self.anilist.recommendations(int(media["id"]), limit=8)
        except Exception as exc:  # noqa: BLE001
            _log_failure("AniList 查询", exc)
            yield event.plain_result(f"AniList 推荐查询失败：{exc}")
            return
        if not recs:
            yield event.plain_result("AniList 暂时没有这部作品的相似推荐。")
            return
        title = to_text(subject.get("name_cn")) or to_text(subject.get("name")) or "该作品"
        rows = []
        lines = [f"✨ 喜欢《{title}》的人还喜欢（AniList 推荐）"]
        for index, item in enumerate(recs, start=1):
            score = item.get("score")
            year = item.get("season_year") or ""
            pub = " · ".join(
                part for part in (to_text(item.get("format")), str(year) if year else "") if part
            )
            rows.append(
                {
                    "left": f"★{score}" if score is not None else to_text(item.get("format")),
                    "main": to_text(item.get("title")),
                    "right": pub,
                }
            )
            lines.append(
                f"{index}. {item.get('title')}（{pub or '—'}，★{score if score is not None else '—'}）"
            )
        lines.append("数据来源：AniList 推荐")
        fallback = "\n".join(lines)
        async for result in self._send_list_card(
            event,
            kind="相似推荐",
            title=f"《{title}》的相似作品",
            subtitle="AniList 推荐 · 回复 /冻鳗 对比 <作品> 看多站评分",
            rows=rows,
            url=to_text(media.get("site_url")),
            note=f"基于 AniList：{media.get('title')}",
            fallback=fallback,
        ):
            yield result

    async def _impl_cmd_recommend(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """基于 AniList 的相似作品推荐；多候选选择后自动继续。"""
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        subject, pending, error = await self._resolve_bangumi_target(
            event,
            "" if args is GreedyStr else to_text(args),
            pending_action={"kind": "recommend", "action": "recommend", "label": "推荐"},
        )
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        async for result in self._send_recommend_result(event, subject):
            yield result

    # ================================================================ 随机盲盒
    async def _impl_cmd_random(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """从 Bangumi 高分池中随机抽一部作品（随机盲盒）。"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        tokens = raw.split()
        type_id = 2
        year: int | None = None
        index = 0
        while index < len(tokens):
            token = tokens[index]
            if token in ("--年份", "--year", "-y") and index + 1 < len(tokens):
                try:
                    year = int(tokens[index + 1])
                except ValueError:
                    year = None
                index += 2
                continue
            resolved = bgm_fmt.resolve_subject_type(token)
            if resolved:
                type_id = resolved
            index += 1
        type_label = SUBJECT_TYPE_LABELS.get(type_id, "动画")
        try:
            offset = random.randrange(0, 200)
            result = await self.bangumi.browse_subjects(
                type_id, sort="rank", limit=1, offset=offset, year=year
            )
            items = result.get("items") or []
            total = int(result.get("total") or 0)
            if not items and total > 0:
                offset = random.randrange(0, min(total, 200))
                result = await self.bangumi.browse_subjects(
                    type_id, sort="rank", limit=1, offset=offset, year=year
                )
                items = result.get("items") or []
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            yield event.plain_result(f"Bangumi 随机查询失败：{exc}")
            return
        if not items:
            yield event.plain_result(
                f"没有抽到合适的{type_label}（可尝试去掉 --年份 或稍后再试）。"
            )
            return
        chosen = items[0]
        subject_id = int(chosen.get("id"))
        hint = f"🎲 随机盲盒 · {type_label}" + (f" · {year} 年" if year else "")
        async for result in self._send_subject_detail(event, subject_id, hint=hint):
            yield result

    # ================================================================ 以图搜番
    @staticmethod
    def _reply_child_segments(segment: Any) -> list[Any]:
        """取被引用/回复消息里的组件（AstrBot Reply.chain 等；兼容常见字段）。"""
        children: list[Any] = []
        for attr in ("chain", "message", "messages", "content", "quote"):
            value = getattr(segment, attr, None)
            if isinstance(value, (list, tuple)):
                children.extend(item for item in value if item is not None)
            elif isinstance(value, dict):
                nested = value.get("chain") or value.get("message") or value.get("content")
                if isinstance(nested, (list, tuple)):
                    children.extend(item for item in nested if item is not None)
                elif attr in ("chain", "message"):
                    children.append(value)
        if isinstance(segment, dict):
            data = segment.get("data") if isinstance(segment.get("data"), dict) else segment
            nested = data.get("chain") or data.get("message") or data.get("content")
            if isinstance(nested, (list, tuple)):
                children.extend(item for item in nested if item is not None)
        return children

    def _collect_image_segments(
        self, segments: Any, *, depth: int = 0, seen: set[int] | None = None
    ) -> list[Any]:
        """收集图片组件：当前消息优先，其次递归进入引用消息（Reply.chain）。"""
        if depth > 4:
            return []
        seen = set() if seen is None else seen
        direct: list[Any] = []
        quoted: list[Any] = []
        for segment in segments or []:
            if segment is None or isinstance(segment, (str, bytes)):
                continue
            marker = id(segment)
            if marker in seen:
                continue
            seen.add(marker)
            if isinstance(segment, dict):
                kind = to_text(segment.get("type")).lower()
            else:
                kind = type(segment).__name__.lower()
            if "image" in kind:
                direct.append(segment)
                continue
            if "reply" in kind or "quote" in kind:
                children = self._reply_child_segments(segment)
                if children:
                    quoted.extend(
                        self._collect_image_segments(children, depth=depth + 1, seen=seen)
                    )
        return direct + quoted

    async def _image_bytes_from_segment(self, segment: Any) -> bytes | None:
        """从单个图片组件取得字节：优先走插件 HTTP 下载 URL，再回退 AstrBot base64。"""
        if isinstance(segment, dict):
            data = segment.get("data") if isinstance(segment.get("data"), dict) else segment
            raw_url = to_text(data.get("url") or data.get("file") or "").strip()
            if raw_url.startswith(("http://", "https://")):
                try:
                    payload = await self.http.get_bytes(raw_url, max_size=8 * 1024 * 1024)
                    if payload:
                        return payload
                except Exception:  # noqa: BLE001
                    pass
            return None
        raw_url = to_text(getattr(segment, "url", "") or getattr(segment, "file", "")).strip()
        if raw_url.startswith(("http://", "https://")):
            try:
                data = await self.http.get_bytes(raw_url, max_size=8 * 1024 * 1024)
                if data:
                    return data
            except Exception:  # noqa: BLE001 - 回退 AstrBot 转换器
                pass
        try:
            encoded = await segment.convert_to_base64()
            if encoded:
                return base64.b64decode(encoded)
        except Exception:  # noqa: BLE001
            return None
        return None

    async def _image_search_bytes(self, event: AstrMessageEvent) -> bytes | None:
        """提取图片字节：支持同消息图片与引用（回复）消息里的图片（Reply.chain）。"""
        try:
            messages = event.get_messages() or []
        except Exception:  # noqa: BLE001
            messages = []
        for segment in self._collect_image_segments(messages):
            data = await self._image_bytes_from_segment(segment)
            if data:
                return data
        return None

    @staticmethod
    def _image_search_titles(match: dict[str, Any]) -> list[str]:
        titles: list[str] = []
        for key in ("title_native", "title_romaji", "title_english", "title"):
            text = to_text(match.get(key)).strip()
            if text and text not in titles:
                titles.append(text)
        return titles

    async def _enrich_image_search(
        self, match: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[str]]:
        """以图搜番命中后并行补充 AniList 详情与 Bangumi 条目；失败不影响识番。"""
        anilist_media: dict[str, Any] | None = None
        bgm_candidates: list[dict[str, Any]] = []
        failed = {"anilist": False, "bangumi": False}
        titles = self._image_search_titles(match)

        async def fetch_anilist() -> None:
            nonlocal anilist_media
            if self.anilist is None:
                return
            getter = getattr(self.anilist, "get_media", None)
            anilist_id = parse_ascii_int(match.get("anilist_id"))
            if not callable(getter) or anilist_id is None:
                return
            try:
                media = await getter(anilist_id)
            except Exception as exc:  # noqa: BLE001 - 仅作资料补充
                failed["anilist"] = True
                logger.debug(f"{LOG_PREFIX} 以图搜番 AniList 补充失败: {exc}")
                return
            if isinstance(media, dict) and not media.get("is_adult"):
                anilist_media = media

        async def fetch_bangumi() -> None:
            nonlocal bgm_candidates
            if self.bangumi is None:
                return
            for title in titles[:2]:
                try:
                    rows = await self.bangumi.search(title, subject_type="动画", limit=3)
                except Exception as exc:  # noqa: BLE001 - 仅作资料补充
                    failed["bangumi"] = True
                    logger.debug(f"{LOG_PREFIX} 以图搜番 Bangumi 补充失败: {exc}")
                    continue
                candidates = [row for row in (rows or []) if isinstance(row, dict)]
                if candidates:
                    bgm_candidates = candidates
                    return

        await asyncio.gather(fetch_anilist(), fetch_bangumi())
        year: Any = None
        if anilist_media:
            year = anilist_media.get("start_year") or anilist_media.get("season_year")
        bgm_subject = _pick_image_search_bgm(bgm_candidates, match, year=year)
        notes: list[str] = []
        if self.bangumi is not None and bgm_subject is None:
            notes.append(
                "Bangumi 补充信息暂不可用" if failed["bangumi"] else "Bangumi 未匹配到同名条目"
            )
        if self.anilist is not None and anilist_media is None:
            notes.append(
                "AniList 补充信息暂不可用" if failed["anilist"] else "AniList 未匹配到条目"
            )
        return bgm_subject, anilist_media, notes

    @staticmethod
    def _format_image_search_text(
        matches: list[dict[str, Any]],
        result: dict[str, Any],
        bgm: dict[str, Any] | None,
        anilist: dict[str, Any] | None,
        notes: list[str],
    ) -> str:
        top = matches[0]
        bgm = bgm or {}
        anilist = anilist or {}

        def episode_text(match: dict[str, Any]) -> str:
            episode = match.get("episode")
            return f"第 {episode} 集" if episode not in (None, "", 0) else "集数未知"

        trace_title = to_text(
            top.get("title_english") or top.get("title_romaji") or top.get("title")
        ).strip()
        bgm_title = to_text(bgm.get("name_cn") or bgm.get("name")).strip()
        al_title = to_text(anilist.get("title")).strip()
        display_title = bgm_title or al_title or trace_title or "未知作品"
        lines = ["🔎 以图搜番结果（trace.moe）", f"命中：{display_title}"]
        originals: list[str] = []
        for candidate in (
            bgm.get("name"),
            anilist.get("title_english"),
            anilist.get("title_romaji"),
            top.get("title_english"),
            top.get("title_romaji"),
            top.get("title_native"),
        ):
            text = to_text(candidate).strip()
            if (
                text
                and _norm_work_title(text) != _norm_work_title(display_title)
                and text not in originals
            ):
                originals.append(text)
        if originals:
            lines.append(f"原名：{' / '.join(originals[:2])}")
        try:
            top_similarity = float(top.get("similarity") or 0)
        except (TypeError, ValueError):
            top_similarity = 0.0
        start = _fmt_seconds(top.get("from_time"))
        end = _fmt_seconds(top.get("to_time"))
        lines.append(
            f"画面相似度：{top_similarity * 100:.0f}% ｜ {episode_text(top)} ｜ {start}-{end}"
        )
        if bgm:
            bgm_url = to_text(bgm.get("url")) or (
                f"https://bgm.tv/subject/{bgm['id']}" if bgm.get("id") else ""
            )
            parts = [
                to_text(bgm.get("rating")) or "",
                to_text(bgm.get("rank")) or "",
                bgm_url,
            ]
            lines.append(f"Bangumi：{' · '.join(part for part in parts if part) or '—'}")
            if to_text(bgm.get("tags")).strip():
                lines.append(f"Bangumi 标签：{to_text(bgm.get('tags'))}")
        if anilist:
            score = anilist.get("score")
            score_text = f"{int(score)}/100" if score not in (None, "") else "暂无评分"
            meta: list[str] = []
            if anilist.get("format"):
                meta.append(to_text(anilist["format"]))
            if anilist.get("episodes"):
                meta.append(f"{anilist['episodes']} 集")
            if anilist.get("season_year"):
                meta.append(str(anilist["season_year"]))
            lines.append(f"AniList：{score_text}" + (f"（{' · '.join(meta)}）" if meta else ""))
            if anilist.get("site_url"):
                lines.append(f"AniList 链接：{anilist['site_url']}")
        else:
            lines.append(f"AniList：{top.get('site_url') or '—'}")
        lines.append("候选片段：")
        seen_scenes: set[tuple[str, str, int]] = set()
        shown = 0
        for match in matches:
            try:
                start_bucket = int(round(float(match.get("from_time") or 0)))
            except (TypeError, ValueError):
                start_bucket = 0
            scene_key = (
                to_text(match.get("anilist_id"))
                or _norm_work_title(match.get("title") or match.get("title_english")),
                to_text(match.get("episode")),
                start_bucket,
            )
            if scene_key in seen_scenes:
                continue
            seen_scenes.add(scene_key)
            shown += 1
            try:
                similarity = float(match.get("similarity") or 0)
            except (TypeError, ValueError):
                similarity = 0.0
            start_text = _fmt_seconds(match.get("from_time"))
            end_text = _fmt_seconds(match.get("to_time"))
            lines.append(
                f"{shown}. {match.get('title') or '未知作品'} ｜ {episode_text(match)} ｜ "
                f"{start_text}-{end_text} ｜ 相似度 {similarity * 100:.0f}%"
            )
        for note in notes:
            lines.append(f"备注：{note}")
        if top_similarity < 0.8:
            lines.append("⚠️ 最高相似度较低，结果仅供参考。")
        quota = result.get("quota")
        quota_used = result.get("quota_used")
        note = "trace.moe 匿名额度"
        if quota is not None and quota_used is not None:
            note += f" · 今日剩余 {max(0, int(quota) - int(quota_used))}/{int(quota)} 次"
        lines.append(note)
        return "\n".join(lines)

    async def _impl_cmd_image_search(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """以图搜番：上传截图识别动画/集数/时间点，并补全作品档案与命中画面。"""
        event.stop_event()
        if self.tracemoe is None:
            yield event.plain_result("trace.moe 以图搜番已在插件配置中关闭。")
            return
        data = await self._image_search_bytes(event)
        if not data:
            yield event.plain_result(
                "没有找到可用的图片。请把截图和指令放在同一条消息中发送，或引用一条含图片的消息再发送 /冻鳗 以图搜番：\n"
                "（图片）+ /冻鳗 以图搜番"
            )
            return
        try:
            result = await self.tracemoe.search_image(data, max_results=3)
        except Exception as exc:  # noqa: BLE001
            _log_failure("以图搜番", exc)
            yield event.plain_result(f"以图搜番失败：{exc}")
            return
        matches = [item for item in (result.get("matches") or []) if isinstance(item, dict)]
        if not matches:
            quota_info = ""
            if result.get("quota") is not None and result.get("quota_used") is not None:
                quota_info = (
                    f"（今日剩余 {max(0, int(result['quota']) - int(result['quota_used']))} 次）"
                )
            yield event.plain_result(
                "没有识别到匹配的动画画面" + quota_info + "。\n"
                "可以尝试裁剪到画面主体、去掉黑边/水印，或换一张更清晰的截图。"
            )
            return
        top = matches[0]
        bgm_subject, anilist_media, enrich_notes = await self._enrich_image_search(top)
        fallback = self._format_image_search_text(
            matches, result, bgm_subject, anilist_media, enrich_notes
        )

        query_uri = ""
        preview_uris: list[str] = []
        covers: dict[str, str] = {}
        if self._render_mode_for(event) != "纯文本":
            encoder = getattr(self.renderer, "bytes_uri", None)
            if callable(encoder):
                try:
                    query_uri = encoder(data, max_width=360)
                except Exception as exc:  # noqa: BLE001 - 缩略图失败不影响卡片
                    logger.debug(f"{LOG_PREFIX} 以图搜番截图缩略图失败: {exc}")

            async def fetch_uri(url: str, width: int) -> str:
                if not url:
                    return ""
                try:
                    return await self.renderer.image_uri(url, max_width=width)
                except Exception as exc:  # noqa: BLE001 - 配图失败不影响文字信息
                    logger.debug(f"{LOG_PREFIX} 以图搜番配图失败: {exc}")
                    return ""

            preview_urls = [
                preview_image_url(match.get("image"), "l" if index == 0 else "m")
                for index, match in enumerate(matches[:3])
            ]
            bgm_cover_url = to_text((bgm_subject or {}).get("image"))
            al_cover_url = to_text(
                (anilist_media or {}).get("cover_large") or (anilist_media or {}).get("cover")
            )
            fetched = await asyncio.gather(
                *(
                    fetch_uri(url, 640 if index == 0 else 260)
                    for index, url in enumerate(preview_urls)
                ),
                fetch_uri(bgm_cover_url, 420),
                fetch_uri(al_cover_url, 420),
            )
            preview_uris = list(fetched[: len(preview_urls)])
            for key, uri in (("bgm", fetched[-2]), ("anilist", fetched[-1])):
                if uri:
                    covers[key] = uri

        card = card_data.image_search_card(
            result=result,
            bgm=bgm_subject,
            anilist=anilist_media,
            query_image=query_uri,
            preview_images=preview_uris,
            covers=covers,
            extra_note=" · ".join(enrich_notes),
        )
        async for result_item in self._send_card(event, "image_search", card, fallback):
            yield result_item

    # ================================================================ Bangumi 登录
    async def _impl_cmd_login(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """登录 Bangumi 账号：/冻鳗 登录 查看教程，私聊 /冻鳗 登录 <个人令牌>。"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        if not raw:
            yield event.plain_result(LOGIN_HELP)
            return
        is_private = False
        try:
            is_private = bool(event.is_private_chat())
        except Exception:  # noqa: BLE001
            is_private = False
        if not is_private:
            yield event.plain_result(
                "为了不把个人令牌暴露在群里，登录必须在**私聊**中进行：\n"
                "先私聊机器人发送 /冻鳗 登录 查看教程，再私聊发送 /冻鳗 登录 <个人令牌>。\n"
                "（请不要在群里发送令牌，建议撤回已发送的消息）"
            )
            return
        token = raw.split()[0].strip()
        if len(token) < 8:
            yield event.plain_result("令牌格式看起来不正确，请确认复制了完整的个人令牌。")
            return
        try:
            me = await self.bangumi.get_me(token)
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 登录", exc)
            yield event.plain_result(
                "登录失败：个人令牌无效或已过期。\n"
                "请到 https://next.bgm.tv/demo/access-token 重新生成后再私聊发送。"
            )
            return
        user_key = user_key_from_event(event)
        sync_note = ""
        save_failed = False
        async with self._user_lock(user_key):
            old_account = await self.userdata.get_account(user_key)
            account_changed = bool(
                old_account
                and old_account.get("user_id")
                and old_account.get("user_id") != me.get("id")
            )
            if account_changed:
                save_failed = not await self.userdata.clear_shelf(user_key)
            account = {
                "access_token": token,
                "username": me.get("username") or "",
                "nickname": me.get("nickname") or me.get("username") or "",
                "user_id": me.get("id"),
                "avatar": me.get("avatar") or "",
                "sign": me.get("sign") or "",
                "logged_in_at": int(time.time()),
                "last_sync_at": int(old_account.get("last_sync_at") or 0)
                if old_account and old_account.get("user_id") == me.get("id")
                else 0,
            }
            if not save_failed:
                save_failed = not await self.userdata.save_account(user_key, account)
            if not save_failed:
                try:
                    shelf, meta = await self._refresh_remote_shelf(user_key, account, _locked=True)
                    sync_note = (
                        f"已从 Bangumi 拉取收藏：{len(shelf.get('items') or {})} 条"
                        f"（远端返回 {meta.get('remote_total', 0)} 条）"
                    )
                    if meta.get("truncated"):
                        limit = int(meta.get("limit") or MAX_USER_COLLECTIONS)
                        sync_note += f"；收藏超过 {limit} 条，仅缓存前 {limit} 条"
                except Exception as exc:  # noqa: BLE001
                    sync_note = (
                        f"登录成功，但首次拉取收藏失败：{str(exc)[:160]}（稍后可 /冻鳗 同步 重试）"
                    )
                    await self._refresh_feature_counts()
        if save_failed:
            yield event.plain_result(
                "登录失败：插件存储不可用，无法保存 Bangumi 登录信息；请稍后重试。"
            )
            return
        yield event.plain_result(
            f"✅ 已登录 Bangumi：{account['nickname']}（@{account['username']}，UID {account['user_id']}）\n"
            f"{sync_note}\n"
            "个人令牌已保存在本插件存储中，不会显示在日志/面板里。\n"
            "现在可以直接用 /冻鳗 想看、在看、看过、抛弃 管理 Bangumi 收藏；"
            "/冻鳗 我的 生成个人主页图片，/冻鳗 书架、/冻鳗 统计 会自动从 Bangumi 实时拉取。"
        )

    @staticmethod
    def _format_ts(value: Any) -> str:
        try:
            stamp = int(value or 0)
        except (TypeError, ValueError):
            stamp = 0
        if stamp <= 0:
            return "—"
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp))

    async def _impl_cmd_account(self, event: AstrMessageEvent):
        """查看当前 AstrBot 用户的 Bangumi 登录状态（并实时拉取书架信息）。"""
        event.stop_event()
        user_key, account, _shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        if not self._is_private_chat(event):
            yield event.plain_result(
                "🔐 Bangumi 账号状态（群聊）\n"
                f"昵称：{account.get('nickname') or '—'}（@{account.get('username') or '—'}，"
                f"UID {account.get('user_id') or '—'}）\n"
                "令牌：已保存（不显示）\n"
                "群聊中不展示书架数量与个人收藏；请私聊发送 /冻鳗 账号 查看完整信息。"
            )
            return
        lines = [
            "🔐 Bangumi 账号状态",
            f"昵称：{account.get('nickname') or '—'}（@{account.get('username') or '—'}，UID {account.get('user_id') or '—'}）",
            "令牌：已保存（不显示）",
        ]
        if self.bangumi is not None:
            try:
                shelf, _meta = await self._refresh_remote_shelf(user_key, account)
                stats = shelf_stats(shelf)
                lines.append(f"书架：{stats['total']} 部（已从 Bangumi 实时拉取）")
                lines.append(f"最近拉取：{self._format_ts(account.get('last_sync_at'))}")
            except Exception as exc:  # noqa: BLE001
                _log_failure("Bangumi 账号状态", exc)
                lines.append(f"书架拉取失败：{str(exc)[:140]}")
                lines.append("可稍后 /冻鳗 同步 重试；账号登录状态仍然有效。")
        lines.append("发送 /冻鳗 登出 退出登录；/冻鳗 我的 生成个人主页卡。")
        yield event.plain_result("\n".join(lines))

    async def _impl_cmd_logout(self, event: AstrMessageEvent):
        """退出当前用户的 Bangumi 登录（清除账号与本地缓存，不影响其他用户）。"""
        event.stop_event()
        user_key = user_key_from_event(event)
        ok_account = True
        ok_shelf = True
        async with self._user_lock(user_key):
            account = await self.userdata.get_account(user_key)
            if account:
                ok_account = await self.userdata.clear_account(user_key)
                ok_shelf = await self.userdata.clear_shelf(user_key)
        if not account:
            yield event.plain_result("当前没有登录 Bangumi 账号。")
            return
        await self._refresh_feature_counts()
        if not ok_account and await self.userdata.get_account(user_key):
            yield event.plain_result(
                "退出登录失败：无法清除本地登录信息（插件存储不可用）；账号信息仍在，请稍后重试。"
            )
            return
        if not ok_shelf:
            yield event.plain_result(
                f"已退出 Bangumi 登录（{account.get('nickname') or account.get('username') or '用户'}），"
                "但本地收藏缓存清除失败；请稍后重试 /冻鳗 登出 清理缓存。"
            )
            return
        yield event.plain_result(
            f"已退出 Bangumi 登录（{account.get('nickname') or account.get('username') or '用户'}）。\n"
            "本地收藏缓存已清除（不再保留本地独立书架）；重新登录后会从 Bangumi 自动重新获取。"
        )

    async def _impl_cmd_sync(self, event: AstrMessageEvent):
        """从 Bangumi 重新拉取全部收藏（单向刷新；已取消双向同步）。"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        user_key, account, _shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        try:
            shelf, meta = await self._refresh_remote_shelf(user_key, account)
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 刷新收藏", exc)
            yield event.plain_result(f"从 Bangumi 刷新收藏失败：{str(exc)[:200]}")
            return
        count = len(shelf.get("items") or {})
        lines = [
            "🔄 已从 Bangumi 刷新收藏（远端为准，单向拉取）",
            f"收藏：{count} 部 ｜ 远端返回 {meta.get('remote_total', count)} 条",
            f"缓存更新时间：{self._format_ts(meta.get('fetched_at'))}",
        ]
        if meta.get("truncated"):
            limit = int(meta.get("limit") or MAX_USER_COLLECTIONS)
            lines.append(f"⚠️ 远端收藏超过 {limit} 条，仅缓存前 {limit} 条。")
        lines.append("已取消双向同步：本地不再保留待推送修改，所有指令修改都直接写入 Bangumi。")
        yield event.plain_result("\n".join(lines))

    async def _continue_pending_compare_action(
        self, event: AstrMessageEvent, action: dict[str, Any]
    ):
        """``/选择 N`` 后自动继续多候选 `/对比`。"""
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        subject, _pending, error = await self._resolve_bangumi_target(event, "")
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        async for result in self._send_compare_result(event, subject):
            yield result

    async def _continue_pending_recommend_action(
        self, event: AstrMessageEvent, action: dict[str, Any]
    ):
        """``/选择 N`` 后自动继续多候选 `/推荐`。"""
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        subject, _pending, error = await self._resolve_bangumi_target(event, "")
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        async for result in self._send_recommend_result(event, subject):
            yield result

    async def _continue_pending_compare_action(
        self, event: AstrMessageEvent, action: dict[str, Any]
    ):
        """``/选择 N`` 后自动继续多候选 `/对比`。"""
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        subject, _pending, error = await self._resolve_bangumi_target(event, "")
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        async for result in self._send_compare_result(event, subject):
            yield result

    async def _continue_pending_recommend_action(
        self, event: AstrMessageEvent, action: dict[str, Any]
    ):
        """``/选择 N`` 后自动继续多候选 `/推荐`。"""
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        subject, _pending, error = await self._resolve_bangumi_target(event, "")
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        async for result in self._send_recommend_result(event, subject):
            yield result

    async def _continue_pending_collection_action(
        self, event: AstrMessageEvent, action: dict[str, Any]
    ):
        """``/选择 N`` 后自动继续上一条多候选收藏写操作（想看/评分/短评/进度）。"""
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        user_key, account, _shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        subject, _pending, error = await self._resolve_bangumi_target(event, "")
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        kind = to_text(action.get("action"))
        try:
            if kind == "status":
                status = parse_ascii_int(action.get("status"))
                if status not in STATUS_NAMES:
                    yield event.plain_result("待继续的收藏状态无效，请重新发送 /冻鳗 想看 等指令。")
                    return
                label = STATUS_NAMES[status]
                entry = await self._update_remote_entry(user_key, account, subject, status=status)
                note = (
                    f"📚 已将《{entry.get('title')}》标记为「{label}」并写入 Bangumi"
                    "（已自动继续选择前的操作）。"
                )
            elif kind == "rate":
                rate = parse_ascii_int(action.get("rate"))
                if rate is None or not (0 <= rate <= 10):
                    yield event.plain_result("待继续的评分无效，请重新发送 /冻鳗 评分 指令。")
                    return
                entry = await self._update_remote_entry(
                    user_key, account, subject, rate=rate, default_status=2
                )
                suffix = "（已自动继续选择前的操作）。"
                note = (
                    f"已清除《{entry.get('title')}》的评分并写入 Bangumi{suffix}"
                    if rate == 0
                    else f"⭐ 已为《{entry.get('title')}》评分：{rate}/10 并写入 Bangumi{suffix}"
                )
            elif kind == "comment":
                comment = to_text(action.get("comment"))[:500]
                if not comment:
                    yield event.plain_result("待继续的短评内容为空，请重新发送 /冻鳗 短评 指令。")
                    return
                entry = await self._update_remote_entry(
                    user_key, account, subject, comment=comment, default_status=2
                )
                note = (
                    f"📝 已为《{entry.get('title')}》保存短评（{len(comment)} 字）并写入 Bangumi"
                    "（已自动继续选择前的操作）。"
                )
            elif kind == "progress":
                progress = parse_ascii_int(action.get("progress"))
                if progress is None or progress < 0:
                    yield event.plain_result("待继续的进度无效，请重新发送 /冻鳗 进度 指令。")
                    return
                base = entry_from_subject(subject)
                subject_type = int(base.get("subject_type") or 0)
                if subject_type not in (1, 2, 5):
                    yield event.plain_result(
                        "进度同步目前仅支持动画 / 三次元（按集数）与书籍（按话数）；"
                        "游戏/音乐暂不支持进度。"
                    )
                    return
                eps_total = int(base.get("eps") or 0)
                if eps_total and progress > eps_total:
                    yield event.plain_result(f"进度 {progress} 超过了条目总集数 {eps_total}。")
                    return
                entry = await self._update_remote_entry(
                    user_key,
                    account,
                    subject,
                    ep_status=progress,
                    default_status=3,
                    auto_doing=True,
                    push_episodes=subject_type in (2, 5),
                )
                total_text = f"/{eps_total}" if eps_total else ""
                note = (
                    f"📺 已将《{entry.get('title')}》的进度更新为 {progress}{total_text} 集"
                    "并写入 Bangumi（已自动继续选择前的操作）。"
                )
            else:
                logger.debug(f"{LOG_PREFIX} 忽略未知的待续收藏操作: {kind}")
                return
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 收藏写入（选择后自动继续）", exc)
            yield event.plain_result(
                self._remote_error_text("自动继续上一条 Bangumi 收藏操作", exc)
            )
            return
        yield event.plain_result(note)

    # ================================================================ 书架（远端为准）
    async def _impl_cmd_shelf_status(
        self,
        event: AstrMessageEvent,
        args: GreedyStr = GreedyStr,
        status: int = 1,
    ):
        """直接写入 Bangumi 收藏状态（想看/在看/看过/搁置/抛弃）。"""
        label = STATUS_NAMES.get(status, "想看")
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        user_key, account, _shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        if await self._select_candidate_by_index_for_write(event, raw):
            raw = ""
        subject, pending, error = await self._resolve_bangumi_target(
            event,
            raw,
            pending_action={
                "action": "status",
                "status": status,
                "label": STATUS_NAMES.get(status, "想看"),
            },
        )
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        try:
            entry = await self._update_remote_entry(user_key, account, subject, status=status)
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 收藏状态更新", exc)
            yield event.plain_result(self._remote_error_text("写入 Bangumi 收藏状态", exc))
            return
        yield event.plain_result(
            f"📚 已将《{entry.get('title')}》标记为「{label}」并写入 Bangumi。"
        )

    async def _impl_cmd_rate(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """直接写入 Bangumi 评分：/冻鳗 评分 9 或 /冻鳗 评分 <ID|名称> 9。"""
        usage = "用法：/冻鳗 评分 <0-10>（使用当前选择）或 /冻鳗 评分 <ID|名称> <0-10>"
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        tokens = raw.split()
        parsed_rate = parse_ascii_int(tokens[-1]) if tokens else None
        if parsed_rate is None:
            yield event.plain_result(usage)
            return
        rate = parsed_rate
        if not (0 <= rate <= 10):
            yield event.plain_result(usage)
            return
        raw_subject = " ".join(tokens[:-1]).strip()
        user_key, account, _shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        if await self._select_candidate_by_index_for_write(event, raw_subject):
            raw_subject = ""
        subject, pending, error = await self._resolve_bangumi_target(
            event,
            raw_subject,
            pending_action={"action": "rate", "rate": rate, "label": "评分"},
        )
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        try:
            entry = await self._update_remote_entry(
                user_key, account, subject, rate=rate, default_status=2
            )
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 评分写入", exc)
            yield event.plain_result(self._remote_error_text("写入 Bangumi 评分", exc))
            return
        note = (
            f"已清除《{entry.get('title')}》的评分并写入 Bangumi。"
            if rate == 0
            else f"⭐ 已为《{entry.get('title')}》评分：{rate}/10 并写入 Bangumi。"
        )
        yield event.plain_result(note)

    async def _impl_cmd_comment(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """直接写入 Bangumi 短评：/冻鳗 短评 <文本> 或 /冻鳗 短评 <ID> <文本>。"""
        usage = "用法：/冻鳗 短评 <短评内容>（使用当前选择）或 /冻鳗 短评 <ID> <短评内容>"
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        if not raw:
            yield event.plain_result(usage)
            return
        raw_subject = ""
        comment = raw
        first, _, rest = raw.partition(" ")
        first_id = parse_ascii_int(first)
        if first_id is not None and first_id > 0 and rest.strip():
            raw_subject = first
            comment = rest.strip()
        comment = comment[:500]
        user_key, account, _shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        if await self._select_candidate_by_index_for_write(event, raw_subject):
            raw_subject = ""
        subject, pending, error = await self._resolve_bangumi_target(
            event,
            raw_subject,
            pending_action={"action": "comment", "comment": comment, "label": "短评"},
        )
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        try:
            entry = await self._update_remote_entry(
                user_key, account, subject, comment=comment, default_status=2
            )
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 短评写入", exc)
            yield event.plain_result(self._remote_error_text("写入 Bangumi 短评", exc))
            return
        yield event.plain_result(
            f"📝 已为《{entry.get('title')}》保存短评（{len(comment)} 字）并写入 Bangumi。"
        )

    async def _impl_cmd_progress(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """直接写入 Bangumi 观看进度：/冻鳗 进度 <集数> 或 /冻鳗 进度 <ID|名称> <集数>。"""
        usage = "用法：/冻鳗 进度 <集数>（使用当前选择）或 /冻鳗 进度 <ID|名称> <集数>"
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        tokens = raw.split()
        progress = parse_ascii_int(tokens[-1]) if tokens else None
        if progress is None:
            yield event.plain_result(usage)
            return
        raw_subject = " ".join(tokens[:-1]).strip()
        user_key, account, _shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        if await self._select_candidate_by_index_for_write(event, raw_subject):
            raw_subject = ""
        subject, pending, error = await self._resolve_bangumi_target(
            event,
            raw_subject,
            pending_action={"action": "progress", "progress": progress, "label": "进度"},
        )
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        base = entry_from_subject(subject)
        subject_type = int(base.get("subject_type") or 0)
        if subject_type not in (1, 2, 5):
            yield event.plain_result(
                "进度同步目前仅支持动画 / 三次元（按集数）与书籍（按话数）；游戏/音乐暂不支持进度。"
            )
            return
        eps_total = int(base.get("eps") or 0)
        if eps_total and progress > eps_total:
            yield event.plain_result(f"进度 {progress} 超过了条目总集数 {eps_total}。")
            return
        try:
            entry = await self._update_remote_entry(
                user_key,
                account,
                subject,
                ep_status=progress,
                default_status=3,
                auto_doing=True,
                push_episodes=subject_type in (2, 5),
            )
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 进度写入", exc)
            yield event.plain_result(self._remote_error_text("写入 Bangumi 观看进度", exc))
            return
        total_text = f"/{eps_total}" if eps_total else ""
        yield event.plain_result(
            f"📺 已将《{entry.get('title')}》的进度更新为 {progress}{total_text} 集并写入 Bangumi。"
        )

    async def _impl_cmd_shelf(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """实时从 Bangumi 拉取后查看个人书架（可按状态筛选）。"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        user_key, account, _shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        filter_status: int | None = None
        label = "全部"
        if raw and raw not in ("全部", "all", "*"):
            filter_status = parse_status(raw)
            if filter_status is None:
                yield event.plain_result(
                    "用法：/冻鳗 书架 [全部|想看|在看|看过|搁置|抛弃]\n"
                    "加入书架请用：/冻鳗 想看|在看|看过|搁置|抛弃 [ID|名称]"
                )
                return
            label = STATUS_NAMES.get(filter_status, raw)
        try:
            shelf, meta = await self._refresh_remote_shelf(user_key, account)
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 书架刷新", exc)
            yield event.plain_result(
                f"从 Bangumi 获取书架失败：{str(exc)[:200]}\n请稍后重试；不会展示过期的本地缓存。"
            )
            return
        shelf, hidden_private = self._without_private_entries(shelf, self._is_private_chat(event))
        privacy_note = (
            f"群聊已隐藏 {hidden_private} 条私密收藏（私聊 /冻鳗 书架 查看）"
            if hidden_private
            else ""
        )
        entries = sorted_shelf_entries(shelf, filter_status)
        stats = shelf_stats(shelf)
        if not entries:
            empty_text = format_shelf_text(entries, status_label=label)
            if privacy_note:
                empty_text += f"\n{privacy_note}"
            yield event.plain_result(empty_text)
            return
        rows = []
        for entry in entries[:18]:
            sid = str(entry.get("subject_id"))
            extras = []
            if int(entry.get("rate") or 0):
                extras.append(f"★{int(entry.get('rate'))}")
            if int(entry.get("ep_status") or 0):
                extras.append(f"进度 {int(entry.get('ep_status'))}")
            left = STATUS_NAMES.get(int(entry.get("status") or 0), "—")
            rows.append(
                {
                    "left": left,
                    "main": f"《{entry.get('title', '')}》",
                    "right": " ｜ ".join(extras) or f"ID {sid}",
                }
            )
        status_summary = " ｜ ".join(
            f"{STATUS_NAMES[code]} {stats['by_status'].get(code, 0)}" for code in STATUS_ORDER
        )
        subtitle = f"{account.get('nickname') or account.get('username') or ''} ｜ {stats['total']} 部 ｜ {status_summary}"
        note = f"还有 {max(0, len(entries) - 18)} 部未显示" if len(entries) > 18 else ""
        if privacy_note:
            note = f"{privacy_note}；{note}" if note else privacy_note
        if meta.get("truncated"):
            limit = int(meta.get("limit") or MAX_USER_COLLECTIONS)
            note = (note + "；" if note else "") + f"远端收藏超过 {limit} 条，仅显示前 {limit} 条"
        note = (
            note + "；" if note else ""
        ) + f"实时拉取：{self._format_ts(meta.get('fetched_at'))}"
        async for result in self._send_list_card(
            event,
            kind=f"我的书架 · {label}",
            title=f"📚 {account.get('nickname') or account.get('username') or '我的'} 的书架",
            subtitle=subtitle,
            rows=rows,
            url="",
            note=note,
            fallback=format_shelf_text(entries, status_label=label)
            + (f"\n{privacy_note}" if privacy_note else ""),
        ):
            yield result

    async def _impl_cmd_stats(self, event: AstrMessageEvent):
        """生成 Bangumi 个人主页卡（资料 + 账号/收藏统计；/冻鳗 我的 同款）。"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        user_key, account, _shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        token = to_text(account.get("access_token"))
        try:
            profile = await self.bangumi.get_me(token)
            shelf, _meta = await self._refresh_remote_shelf(user_key, account)
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 个人主页", exc)
            yield event.plain_result(
                f"从 Bangumi 获取个人资料/收藏失败：{str(exc)[:200]}\n"
                "请稍后重试；若令牌已过期请重新 /冻鳗 登录。"
            )
            return
        shelf, hidden_private = self._without_private_entries(shelf, self._is_private_chat(event))
        stats = build_profile_stats(profile, shelf)
        if hidden_private:
            extra = f"群聊已隐藏 {hidden_private} 条私密收藏（私聊 /冻鳗 我的 查看）"
            previous = to_text(stats.get("truncated_note"))
            stats["truncated_note"] = f"{previous}；{extra}" if previous else extra
        avatar_url = to_text(profile.get("avatar_large") or profile.get("avatar") or "")
        if avatar_url:
            stats["avatar"] = await self.renderer.image_uri(avatar_url, max_width=260)
        covers = await self._cover_uris([work.get("image") or "" for work in stats["top_works"]])
        for work, uri in zip(stats["top_works"], covers, strict=False):
            work["image"] = uri or ""
        card = card_data.profile_card(stats=stats)
        fallback = compose_profile_text(profile, stats)
        async for result in self._send_card(event, "profile", card, fallback):
            yield result

    async def _impl_cmd_profile(self, event: AstrMessageEvent):
        """个人资料卡：/冻鳗 我的（/资料 /个人 /名片）——与 /冻鳗 统计 同款。"""
        async for result in self._impl_cmd_stats(event):
            yield result

    # ================================================================ 订阅/简报
    async def _build_digest_card(
        self, now: dt.datetime | None = None
    ) -> tuple[dict[str, Any], str, dict[str, Any]]:
        """构建今日新番卡片（名称 + 封面）与文本降级、原始 payload。"""
        payload = await build_digest_payload(self, now=now)
        shown = (payload.get("items") or [])[:MAX_DIGEST_ITEMS]
        urls = [to_text(item.get("image")) for item in shown]
        covers = await self._cover_uris(urls) if urls else []
        card_items = [
            {
                "title": to_text(item.get("name")) or "未命名",
                "cover": covers[index] if index < len(covers) else "",
                "rating": to_text(item.get("rating")),
                "air_date": to_text(item.get("air_date")),
            }
            for index, item in enumerate(shown)
        ]
        card = card_data.digest_card(
            date_label=to_text(payload.get("date_label")),
            weekday_label=to_text(payload.get("weekday_label")),
            items=card_items,
            total=int(payload.get("total") or 0),
            error=to_text(payload.get("calendar_error")),
            footer="回复 /冻鳗 订阅 关闭 退订 · /冻鳗 今日新番 · 插件市场搜「我是冻鳗糕手」",
        )
        text = compose_digest(
            payload.get("calendar_days"),
            now=payload.get("now"),
            calendar_error=to_text(payload.get("calendar_error")),
            items=payload.get("items") or [],
        )
        return card, text, payload

    def _subscription_lock(self) -> asyncio.Lock:
        """插件级订阅互斥锁：串行化调度发送与命令/WebUI 的订阅读改写。"""
        loop = asyncio.get_running_loop()
        if getattr(self, "_sub_lock_loop", None) is not loop:
            self._sub_lock = asyncio.Lock()
            self._sub_lock_loop = loop
        lock = getattr(self, "_sub_lock", None)
        if lock is None:
            lock = asyncio.Lock()
            self._sub_lock = lock
        return lock

    @staticmethod
    def _mark_digest_failure(record: dict[str, Any], today: str) -> None:
        retry_count = (
            int(record.get("retry_count") or 0) + 1 if record.get("retry_date") == today else 1
        )
        record["retry_date"] = today
        record["retry_count"] = retry_count
        if retry_count >= 3:
            record["retry_suppressed_date"] = today

    @staticmethod
    def _mark_digest_success(record: dict[str, Any], today: str) -> None:
        record["last_date"] = today
        for key in ("retry_date", "retry_count", "retry_suppressed_date"):
            record.pop(key, None)

    async def _impl_cmd_subscribe(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        async with self._subscription_lock():
            async for result in self._impl_cmd_subscribe_locked(event, args):
                yield result

    async def _impl_cmd_subscribe_locked(
        self, event: AstrMessageEvent, args: GreedyStr = GreedyStr
    ):
        """每个会话独立配置每日新番推送：开启 / 关闭 / 推送时间。"""
        event.stop_event()
        if not self._summary.get("subscriptions_enabled", True):
            yield event.plain_result("订阅 / 每日新番推送已在插件配置中关闭。")
            return
        store = SubscriptionStore(
            getattr(self, "storage", None) or getattr(self.context, "storage", None)
        )
        await migrate_subscription_scopes(store)
        scope = self._scope(event)
        current = await store.get(scope)
        default_time = parse_digest_time(self._summary.get("digest_time") or "08:30") or "08:30"
        saved_time = (
            parse_digest_time((current or {}).get("time"), default=default_time) or default_time
        )
        enabled = bool(current.get("enabled", True)) if current else False
        session = to_text(getattr(event, "unified_msg_origin", ""))
        raw = "" if args is GreedyStr else to_text(args).strip()
        usage = (
            "用法：/冻鳗 订阅 开启 [HH:MM]（开启，可带时间）；/冻鳗 订阅 HH:MM（设置并开启）；"
            "/冻鳗 订阅 关闭（关闭本会话推送）；/冻鳗 订阅（查看状态）；"
            "/冻鳗 今日新番（立即查看今日新番图）。"
        )

        def make_record(*, time_text: str, enabled_flag: bool, last_date: str) -> dict[str, Any]:
            return {
                "session": session,
                "time": time_text,
                "enabled": enabled_flag,
                "last_date": last_date,
                "owner": user_key_from_event(event),
                "updated_at": int(time.time()),
            }

        if not raw:
            if current and enabled:
                yield event.plain_result(
                    f"📬 本会话已开启每日新番推送：每天 {saved_time}（服务器本地时间）。\n"
                    f"上次推送：{current.get('last_date') or '尚未推送'} ｜ "
                    "发送 /冻鳗 订阅 关闭 可关闭本会话推送；/冻鳗 今日新番 可立即查看。"
                )
            elif current:
                yield event.plain_result(
                    f"📪 本会话的每日新番推送已关闭（原定每天 {saved_time}）。\n"
                    "发送 /冻鳗 订阅 开启 [HH:MM] 或 /冻鳗 订阅 HH:MM 重新开启；"
                    "/冻鳗 今日新番 可立即查看。"
                )
            else:
                yield event.plain_result(
                    f"本会话尚未开启每日新番推送。\n{usage}\n默认时间：{default_time}（每个会话独立设置）。"
                )
            return

        tokens = raw.replace("：", ":").split()
        head = tokens[0].lower()

        if head in ("关闭", "关", "取消", "退订", "off", "stop", "disable"):
            if not session:
                yield event.plain_result("无法获取当前会话标识，操作失败。")
                return
            record = make_record(
                time_text=saved_time,
                enabled_flag=False,
                last_date=to_text((current or {}).get("last_date")),
            )
            if not await store.save(scope, record):
                yield event.plain_result("保存订阅失败（当前宿主没有可用的插件存储）。")
                return
            await self._refresh_feature_counts()
            yield event.plain_result(
                f"📪 已关闭本会话的每日新番推送（原定每天 {saved_time}，时间已保留）。\n"
                "发送 /冻鳗 订阅 开启 可重新开启；/冻鳗 今日新番 仍可随时手动查看。"
            )
            return

        target_time: str | None = None
        if head in ("开启", "开", "on", "enable", "打开"):
            target_time = saved_time
            if len(tokens) > 1:
                target_time = parse_digest_time(tokens[1])
                if target_time is None:
                    yield event.plain_result(f"时间格式不正确：{tokens[1]}\n{usage}")
                    return
        elif head in ("时间", "设置", "set", "time"):
            if len(tokens) < 2:
                yield event.plain_result(usage)
                return
            target_time = parse_digest_time(tokens[1])
            if target_time is None:
                yield event.plain_result(f"时间格式不正确：{tokens[1]}\n{usage}")
                return
        else:
            target_time = parse_digest_time(tokens[0])
            if target_time is None:
                yield event.plain_result(usage)
                return
            if len(tokens) > 1 and tokens[1].lower() not in ("开启", "on", "enable"):
                yield event.plain_result(usage)
                return

        if not session:
            yield event.plain_result("无法获取当前会话标识，订阅失败。")
            return
        record = make_record(
            time_text=target_time,
            enabled_flag=True,
            last_date=to_text((current or {}).get("last_date")),
        )
        if not await store.save(scope, record):
            yield event.plain_result("保存订阅失败（当前宿主没有可用的插件存储）。")
            return
        await self._refresh_feature_counts()
        yield event.plain_result(
            f"✅ 已订阅每日新番推送：每天 {target_time}（服务器本地时间，仅本会话）。\n"
            "内容：当日更新的日漫名称与封面（渲染为一张图，仅日漫）；"
            "发送 /冻鳗 订阅 关闭 可关闭；/冻鳗 今日新番 可立即查看。"
        )

    async def _impl_cmd_today(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        async with self._subscription_lock():
            async for result in self._impl_cmd_today_locked(event, args):
                yield result

    async def _impl_cmd_today_locked(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """手动立即查看/推送今日新番（名称 + 封面，一张图片）。"""
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        try:
            card, fallback, payload = await self._build_digest_card()
        except Exception as exc:  # noqa: BLE001
            _log_failure("今日新番", exc)
            yield event.plain_result(f"获取今日新番失败：{str(exc)[:160]}")
            return
        items = payload.get("items") or []
        error = to_text(payload.get("calendar_error"))
        if not items:
            if error:
                yield event.plain_result(f"获取今日新番失败：{error[:160]}")
            else:
                yield event.plain_result(
                    f"📺 今日新番（日漫） · {payload.get('date_label')}（{payload.get('weekday_label')}）\n"
                    "今日 Bangumi 放送表暂无可展示的日漫新番。"
                )
            return
        async for result in self._send_card(event, "digest", card, fallback):
            yield result
        # 已开启订阅的会话手动触发后记为“今日已推送”，避免当天定时重复发送；
        # 未订阅会话只即时查看，不产生任何订阅记录。
        scope = self._scope(event)
        store = SubscriptionStore(
            getattr(self, "storage", None) or getattr(self.context, "storage", None)
        )
        await migrate_subscription_scopes(store)
        record = await store.get(scope)
        if record and record.get("enabled", True):
            record["last_date"] = payload["now"].date().isoformat()
            record["updated_at"] = int(time.time())
            if not await store.save(scope, record):
                logger.warning(f"{LOG_PREFIX} 手动今日新番后更新 last_date 失败（存储不可用）")

    async def _maybe_send_digests(self, now: dt.datetime | None = None) -> int:
        """检查所有已开启订阅，到点发送今日新番图；返回成功发送条数（便于测试）。"""
        moment = now or dt.datetime.now()
        if not self._summary.get("subscriptions_enabled", True):
            return 0
        store = SubscriptionStore(
            getattr(self, "storage", None) or getattr(self.context, "storage", None)
        )
        await migrate_subscription_scopes(store)
        records = await store.list_all()
        due = [(scope, record) for scope, record in records if is_due(record, moment)]
        if not due:
            return 0

        # 内容与个人无关：同一轮所有到期会话共用同一份今日新番图和文本。
        card: dict[str, Any] | None = None
        fallback = ""
        payload: dict[str, Any] = {}
        content_error = ""
        try:
            card, fallback, payload = await self._build_digest_card(now=moment)
            if payload.get("calendar_error"):
                content_error = to_text(payload.get("calendar_error")) or "今日新番数据获取失败"
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"{LOG_PREFIX} 构建今日新番简报失败: {exc}")
            content_error = f"今日新番数据生成失败：{str(exc)[:80]}"

        image_path: str | None = None
        if not content_error and card is not None and (payload.get("items") or []):
            try:
                image_path = await self.renderer.render("digest", card)
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"{LOG_PREFIX} 今日新番图渲染失败，将改发文本: {exc}")
                image_path = None

        sent_count = 0
        memory = getattr(self, "_digest_sent_memory", None)
        if not isinstance(memory, dict):
            memory = {}
            self._digest_sent_memory = memory

        async with self._subscription_lock():
            # 构建可能耗时数秒：发送前在锁内重新读取，用户期间关闭/改时间不会被旧记录覆盖
            records = await store.list_all()
            due = [(scope, record) for scope, record in records if is_due(record, moment)]
            if not due:
                return 0
            today = moment.date().isoformat()
            if content_error:
                logger.warning(
                    f"{LOG_PREFIX} 今日新番内容生成失败，不发送且保留 last_date 以便重试: {content_error}"
                )
                for scope, record in due:
                    self._mark_digest_failure(record, today)
                    if not await store.save(scope, record):
                        logger.warning(f"{LOG_PREFIX} 记录今日新番重试状态失败（存储不可用）")
                return 0

            for scope, record in due:
                if memory.get(scope) == today:
                    # 上次已发送但 last_date 落盘失败：只补写 last_date，不重复发送
                    self._mark_digest_success(record, today)
                    if await store.save(scope, record):
                        memory.pop(scope, None)
                    continue
                session = to_text(record.get("session"))
                sent = False
                try:
                    if session and callable(getattr(self.context, "send_message", None)):
                        from astrbot.api.event import MessageChain

                        if image_path:
                            chain = MessageChain().file_image(image_path)
                        else:
                            chain = MessageChain().message(fallback)
                        result = await self.context.send_message(session, chain)
                        sent = result is not False
                    else:
                        logger.warning(
                            f"{LOG_PREFIX} 无法主动发送今日新番（缺少 session 或 send_message）"
                        )
                except Exception as exc:  # noqa: BLE001
                    logger.warning(f"{LOG_PREFIX} 发送今日新番失败: {exc}")
                if sent:
                    self._mark_digest_success(record, today)
                else:
                    # 发送失败不写 last_date：下一个调度 tick 重试；最多 3 次/天
                    self._mark_digest_failure(record, today)
                saved = await store.save(scope, record)
                if sent and not saved:
                    memory[scope] = today
                    logger.warning(
                        f"{LOG_PREFIX} 已发送今日新番，但保存 last_date 失败（存储不可用）；"
                        "本进程内将避免同日重复发送"
                    )
                if sent:
                    sent_count += 1
            return sent_count

    async def _digest_loop(self) -> None:
        closing = self._closing
        while True:
            try:
                await self._maybe_send_digests()
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"{LOG_PREFIX} 订阅调度异常: {exc}")
            if closing is None:
                await asyncio.sleep(_DIGEST_CHECK_INTERVAL)
                continue
            try:
                await asyncio.wait_for(closing.wait(), timeout=_DIGEST_CHECK_INTERVAL)
                return
            except asyncio.TimeoutError:
                continue

    def _start_digest_scheduler(self) -> None:
        """在真实 AstrBot 宿主（有 cron_manager）中启动后台订阅循环。"""
        if self._digest_task is not None:
            return
        if not self._summary.get("subscriptions_enabled", True):
            return
        if getattr(self.context, "cron_manager", None) is None:
            return
        try:
            self._closing = asyncio.Event()
            self._digest_task = asyncio.create_task(self._digest_loop())
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"{LOG_PREFIX} 启动订阅调度失败: {exc}")

    async def _stop_digest_scheduler(self) -> None:
        task = getattr(self, "_digest_task", None)
        closing = getattr(self, "_closing", None)
        self._digest_task = None
        self._closing = None
        if closing is not None:
            with contextlib.suppress(Exception):
                closing.set()
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    # ================================================================ 猜番
    @staticmethod
    def _quiz_player(event: AstrMessageEvent) -> tuple[str, str]:
        """当前作答玩家：返回 (稳定键, 展示名)。"""
        sender = ""
        getter = getattr(event, "get_sender_id", None)
        if callable(getter):
            with contextlib.suppress(Exception):
                sender = to_text(getter()).strip()
        name = ""
        for attr in ("get_sender_name", "get_sender_nickname"):
            name_getter = getattr(event, attr, None)
            if not callable(name_getter):
                continue
            with contextlib.suppress(Exception):
                name = to_text(name_getter()).strip()
            if name:
                break
        if not name:
            name = f"群友{sender[-4:]}" if sender else "群友"
        return sender or name, name[:16]

    @staticmethod
    def _quiz_ensure_player(state: dict[str, Any], key: str, name: str) -> dict[str, Any]:
        """取得/创建玩家积分记录；单会话最多保留 64 人。"""
        scores = state.setdefault("scores", {})
        entry = scores.get(key)
        if not isinstance(entry, dict):
            if len(scores) >= 64:
                lowest_key = min(
                    scores,
                    key=lambda item: int((scores.get(item) or {}).get("score") or 0),
                )
                scores.pop(lowest_key, None)
            entry = {
                "name": name,
                "score": 0,
                "correct": 0,
                "streak": 0,
                "best_streak": 0,
            }
            scores[key] = entry
        entry["name"] = name
        return entry

    async def _impl_cmd_quiz(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """群聊像素猜番：/冻鳗 猜番，/冻鳗 猜 A-D 或 猜A-D 作答，/冻鳗 猜 提示/跳过/排行/规则/结束。"""
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        scope = self._scope(event)
        states = getattr(self, "_quiz_states", None)
        if states is None:
            states = {}
            self._quiz_states = states
        now_ts = int(time.time())
        # 猜番状态加 TTL（6h）与 512 会话上限，避免长期运行后无限累积
        for stale_scope in [
            sc for sc, st in states.items() if now_ts - int(st.get("updated_at") or 0) > 6 * 3600
        ]:
            states.pop(stale_scope, None)
        if len(states) > 512:
            oldest = sorted(states.items(), key=lambda kv: int(kv[1].get("updated_at") or 0))
            for stale_scope, _st in oldest[: len(states) - 512]:
                states.pop(stale_scope, None)
        session_state = states.get(scope)
        if not isinstance(session_state, dict):
            session_state = {"round": 0, "current": None, "scores": {}, "updated_at": now_ts}
            states[scope] = session_state
        session_state.setdefault("scores", {})
        # 兼容旧版本内存状态：缺少新字段的进行中题目直接作废
        active_current = session_state.get("current")
        if isinstance(active_current, dict) and (
            "attempts_left" not in active_current or "clues" not in active_current
        ):
            session_state["current"] = None
        raw = "" if args is GreedyStr else to_text(args).strip()
        lower = raw.lower()
        player_key, player_name = self._quiz_player(event)

        def touch(state: dict[str, Any]) -> None:
            state["updated_at"] = int(time.time())

        async def start_round():
            current_state = states.get(scope) or session_state
            try:
                result = await self.bangumi.browse_subjects(2, sort="rank", limit=50, offset=0)
                quiz = build_quiz(result.get("items") or [])
            except Exception as exc:  # noqa: BLE001
                return None, f"猜番题目获取失败：{exc}"
            if quiz is None:
                return None, "暂时无法生成猜番题目（作品池不足或图片缺失），请稍后再试。"
            round_no = int(current_state.get("round") or 0) + 1
            current = {
                "item": quiz["item"],
                "subject_id": quiz["subject_id"],
                "title": quiz["title"],
                "options": quiz["options"],
                "answer_index": quiz["answer_index"],
                "clues": quiz.get("clues") or [],
                "hint_level": 0,
                "attempts_left": QUIZ_MAX_ATTEMPTS,
                "eliminated": [],
                "stage": 1,
                "started_at": int(time.time()),
            }
            new_state = {
                "round": round_no,
                "current": current,
                "scores": dict(current_state.get("scores") or {}),
                "updated_at": int(time.time()),
            }
            states[scope] = new_state
            return new_state, ""

        async def send_quiz_card(round_state: dict[str, Any]):
            current = round_state.get("current") or {}
            item = current.get("item") or {}
            options = current.get("options") or []
            eliminated = {int(i) for i in (current.get("eliminated") or []) if str(i).isdigit()}
            clues = current.get("clues") or []
            hint_level = max(0, min(len(clues), int(current.get("hint_level") or 0)))
            attempts_left = max(0, min(QUIZ_MAX_ATTEMPTS, int(current.get("attempts_left") or 0)))
            stage = max(1, min(QUIZ_STAGES, int(current.get("stage") or 1)))
            cover_uri = ""
            cover_blur = 0
            cover_url = to_text(item.get("image"))
            if cover_url and self._render_mode_for(event) != "纯文本":
                blocks = PIXEL_BLOCKS[min(stage, len(PIXEL_BLOCKS)) - 1]
                pixel_getter = getattr(self.renderer, "pixelated_uri", None)
                if callable(pixel_getter):
                    try:
                        cover_uri = await pixel_getter(cover_url, blocks=blocks, max_width=420)
                    except Exception as exc:  # noqa: BLE001 - 像素图失败则模糊兜底
                        logger.debug(f"{LOG_PREFIX} 猜番像素图失败: {exc}")
                if not cover_uri:
                    try:
                        cover_uri = await self.renderer.image_uri(cover_url, max_width=420)
                    except Exception as exc:  # noqa: BLE001
                        logger.debug(f"{LOG_PREFIX} 猜番封面失败: {exc}")
                    if cover_uri:
                        cover_blur = BLUR_FALLBACK[min(stage, len(BLUR_FALLBACK)) - 1]
            card = card_data.quiz_card(
                cover=cover_uri,
                cover_blur=cover_blur,
                options=[
                    {"key": "ABCD"[i], "text": option, "eliminated": i in eliminated}
                    for i, option in enumerate(options)
                ],
                note="",
                round_no=int(round_state.get("round") or 1),
                stage=stage,
                stages=QUIZ_STAGES,
                attempts_left=attempts_left,
                max_attempts=QUIZ_MAX_ATTEMPTS,
                clues=clues[:hint_level],
                hints_used=hint_level,
                hints_total=len(clues),
                score_note=(
                    f"首答满分 {QUIZ_BASE_SCORE} · 答错 −{QUIZ_WRONG_PENALTY}"
                    f" · 提示 −{QUIZ_HINT_PENALTY}"
                ),
            )
            lines = [
                f"🎬 像素猜番 · 第 {round_state.get('round', 1)} 题（全群共用 {QUIZ_MAX_ATTEMPTS} 次机会）",
                "看像素封面猜作品：",
            ]
            for index, option in enumerate(options):
                suffix = "（已排除）" if index in eliminated else ""
                lines.append(f"{'ABCD'[index]}. {option}{suffix}")
            if hint_level:
                lines.append("已解锁线索：")
                for index, clue in enumerate(clues[:hint_level], start=1):
                    lines.append(f"{index}. {clue}")
            else:
                lines.append("还没有解锁线索；发送 /冻鳗 猜 提示 可获得文字线索（会扣分）。")
            wrong_used = max(0, QUIZ_MAX_ATTEMPTS - attempts_left)
            lines.append(
                f"剩余机会：{attempts_left}/{QUIZ_MAX_ATTEMPTS} ｜ 已用提示：{hint_level}/{len(clues)}"
                f" ｜ 当前得分上限：{score_for(wrong_used, hint_level)} 分"
            )
            lines.append(
                "回复 /冻鳗 猜 A-D（或 猜A-D / 1-4）作答；"
                "/冻鳗 猜 提示 · /冻鳗 猜 跳过 · /冻鳗 猜 排行 · /冻鳗 猜 规则"
            )
            return card, "\n".join(lines)

        async def reveal_answer(current: dict[str, Any], lead: str) -> None:
            """揭晓答案，并附上作品详情卡。"""
            options = current.get("options") or []
            answer = int(current.get("answer_index") or 0)
            answer_text = options[answer] if 0 <= answer < len(options) else "—"
            async for result in self._send(event, lead):
                yield result
            subject_id = int(current.get("subject_id") or 0)
            if subject_id:
                async for result in self._send_subject_detail(
                    event, subject_id, hint=f"🎬 猜番答案：{answer_text}"
                ):
                    yield result

        if lower in ("规则", "玩法", "help", "说明"):
            yield event.plain_result(QUIZ_RULES)
            return

        if lower in ("排行", "排行榜", "榜单", "排名", "leaderboard", "lb"):
            rows = rank_scores(session_state.get("scores"))
            board = format_leaderboard(session_state.get("scores"))
            if not rows or not board:
                yield event.plain_result("🏆 本会话还没有人上榜。发送 /冻鳗 猜番 开始第一题吧～")
                return
            text = "🏆 猜番排行榜 · 本会话\n" + board
            if session_state.get("current"):
                text += (
                    f"\n\n第 {session_state.get('round', 1)} 题进行中；发送 /冻鳗 猜番 可重看题目。"
                )
            text += "\n发送 /冻鳗 猜番 继续下一题；/冻鳗 猜 结束 结束本局。"
            yield event.plain_result(text)
            return

        if lower in ("结束", "退出", "stop", "quit"):
            rows = rank_scores(session_state.get("scores"))
            board = format_leaderboard(session_state.get("scores"))
            total_correct = sum(int(row.get("correct") or 0) for row in rows)
            total_score = sum(int(row.get("score") or 0) for row in rows)
            states.pop(scope, None)
            text = f"已结束猜番。本会话共答对 {total_correct} 题，累计 {total_score} 分。"
            if board:
                text += "\n\n🏆 最终排行榜\n" + board
            text += "\n随时发送 /冻鳗 猜番 重新开局。"
            yield event.plain_result(text)
            return

        start_words = {"开始", "新题", "再来", "下一题", "继续", "start", "new", "next"}
        force_words = {"新题", "下一题", "换题", "换一题", "next"}
        active = session_state.get("current")
        if not raw or lower in start_words:
            if active and lower not in force_words:
                card, fallback = await send_quiz_card(session_state)
                lead = f"第 {session_state.get('round', 1)} 题还在进行中，重发当前题目：\n"
                async for result in self._send_card(event, "quiz", card, lead + fallback):
                    yield result
                return
            previous_answer = ""
            if active and lower in force_words:
                prev_options = active.get("options") or []
                prev_index = int(active.get("answer_index") or 0)
                if 0 <= prev_index < len(prev_options):
                    previous_answer = prev_options[prev_index]
            round_state, error = await start_round()
            if round_state is None:
                yield event.plain_result(error)
                return
            if previous_answer:
                yield event.plain_result(f"已换题，上一题答案是《{previous_answer}》。")
            card, fallback = await send_quiz_card(round_state)
            async for result in self._send_card(event, "quiz", card, fallback):
                yield result
            return

        current = session_state.get("current")
        if lower in ("提示", "hint"):
            if not current:
                yield event.plain_result("当前没有进行中的猜番，发送 /冻鳗 猜番 开始。")
                return
            clues = current.get("clues") or []
            used = int(current.get("hint_level") or 0)
            if used >= len(clues):
                yield event.plain_result(
                    "💡 本题线索已经全部解锁啦～直接作答，或发送 /冻鳗 猜 跳过 看答案。"
                )
                return
            current["hint_level"] = used + 1
            touch(session_state)
            wrong_used = max(
                0, QUIZ_MAX_ATTEMPTS - int(current.get("attempts_left") or QUIZ_MAX_ATTEMPTS)
            )
            new_clue = clues[used]
            yield event.plain_result(
                f"💡 新线索（本题 −{QUIZ_HINT_PENALTY} 分）：{new_clue}\n"
                f"当前得分上限：{score_for(wrong_used, used + 1)} 分。"
            )
            card, fallback = await send_quiz_card(session_state)
            async for result in self._send_card(event, "quiz", card, fallback):
                yield result
            return

        if lower in ("跳过", "skip", "答案", "看答案"):
            if not current:
                yield event.plain_result("当前没有进行中的猜番，发送 /冻鳗 猜番 开始。")
                return
            options = current.get("options") or []
            answer = int(current.get("answer_index") or 0)
            answer_text = options[answer] if 0 <= answer < len(options) else "—"
            session_state["current"] = None
            touch(session_state)
            lead = (
                f"⏭️ 答案是：《{answer_text}》（{'ABCD'[answer]}）。"
                "本题不计分，发送 /冻鳗 猜番 继续下一题。"
            )
            async for result in reveal_answer(current, lead):
                yield result
            return

        if not current:
            yield event.plain_result(
                "当前没有进行中的猜番，发送 /冻鳗 猜番 开始，或 /冻鳗 猜 A-D / 猜A-D 作答。"
            )
            return
        options = current.get("options") or []
        choice = parse_choice(raw, len(options))
        if choice is None:
            yield event.plain_result(
                "请输入 A-D（或 1-4）作答；也可 /冻鳗 猜 提示 / 跳过 / 排行 / 规则。"
            )
            return
        eliminated = {int(i) for i in (current.get("eliminated") or []) if str(i).isdigit()}
        if choice in eliminated:
            yield event.plain_result(
                f"这个选项已经排除啦，换一个吧～（剩余机会 {current.get('attempts_left', 0)}/{QUIZ_MAX_ATTEMPTS}）"
            )
            return

        if choice == int(current.get("answer_index") or 0):
            answer_text = options[choice]
            wrong_used = max(
                0, QUIZ_MAX_ATTEMPTS - int(current.get("attempts_left", QUIZ_MAX_ATTEMPTS))
            )
            hints_used = int(current.get("hint_level") or 0)
            points = score_for(wrong_used, hints_used)
            entry = self._quiz_ensure_player(session_state, player_key, player_name)
            entry["score"] = int(entry.get("score") or 0) + points
            entry["correct"] = int(entry.get("correct") or 0) + 1
            entry["streak"] = int(entry.get("streak") or 0) + 1 if wrong_used == 0 else 0
            entry["best_streak"] = max(
                int(entry.get("best_streak") or 0), int(entry.get("streak") or 0)
            )
            session_state["current"] = None
            touch(session_state)
            lead = (
                f"✅ 答对了！答案是《{answer_text}》。（{score_breakdown(wrong_used, hints_used)}）\n"
                f"{player_name} 当前 {entry['score']} 分 · 答对 {entry['correct']} 题。"
                "发送 /冻鳗 猜番 继续下一题，或 /冻鳗 猜 排行 看榜单。"
            )
            async for result in reveal_answer(current, lead):
                yield result
            return

        attempts_left = max(0, int(current.get("attempts_left", QUIZ_MAX_ATTEMPTS)) - 1)
        current["attempts_left"] = attempts_left
        current["eliminated"] = sorted({*eliminated, choice})
        current["stage"] = stage_for_attempts(attempts_left)
        touch(session_state)
        chosen_letter = "ABCD"[choice]
        chosen_text = options[choice] if choice < len(options) else "—"
        if attempts_left <= 0:
            entry = self._quiz_ensure_player(session_state, player_key, player_name)
            entry["streak"] = 0
            options = current.get("options") or []
            answer = int(current.get("answer_index") or 0)
            answer_text = options[answer] if 0 <= answer < len(options) else "—"
            session_state["current"] = None
            touch(session_state)
            lead = (
                f"❌ {QUIZ_MAX_ATTEMPTS} 次机会用完了！答案是《{answer_text}》（{'ABCD'[answer]}）。"
                "本题没有得分，发送 /冻鳗 猜番 继续下一题。"
            )
            async for result in reveal_answer(current, lead):
                yield result
            return

        stage = int(current.get("stage") or 1)
        yield event.plain_result(
            f"❌ 不对哦，{chosen_letter}《{chosen_text}》已排除；"
            f"已揭开更多像素（{stage}/{QUIZ_STAGES}），还剩 {attempts_left} 次机会。"
        )
        card, fallback = await send_quiz_card(session_state)
        async for result in self._send_card(event, "quiz", card, fallback):
            yield result
