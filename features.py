"""v1.4 新增指令与后台能力（FeatureCommandsMixin）。

包含：
- AniList：多站评分对比、本季新番、相似推荐；
- Bangumi 个人令牌登录（多用户隔离）、个人书架、双向同步；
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
from .core.digest import (
    MAX_DIGEST_ITEMS,
    SubscriptionStore,
    build_digest_payload,
    compose_digest,
    is_due,
    parse_digest_time,
)
from .core.logging_utils import log_failure as _log_failure
from .core.quiz import build_quiz, parse_choice
from .core.shelf import (
    SHELF_VERSION,
    STATUS_NAMES,
    STATUS_ORDER,
    SUBJECT_TYPE_LABELS,
    UserDataStore,
    entry_from_subject,
    format_shelf_stats,
    format_shelf_text,
    parse_status,
    push_shelf_entry,
    shelf_stats,
    sorted_shelf_entries,
    sync_shelf,
    user_key_from_event,
)
from .core.utils import clamp, to_text

LOGIN_HELP = (
    "🔑 Bangumi 账号登录\n"
    "1. 浏览器登录 https://bgm.tv 后打开 https://next.bgm.tv/demo/access-token 生成个人令牌；\n"
    "2. **在私聊中**发送：/冻鳗 登录 <个人令牌>（令牌等同密码，请勿在群里粘贴）；\n"
    "3. 登录成功后可用 /冻鳗 想看、在看、看过、评分、进度、书架、同步 等指令；\n"
    "4. /冻鳗 账号 查看状态，/冻鳗 登出 退出登录；\n"
    "5. 管理员也可在 AstrBot 插件的 WebUI 控制台「用户账号」页代为绑定/更新/退出/清空书架/同步。\n"
    "每个 AstrBot 用户的登录信息与书架相互独立；个人令牌在 WebUI 中也绝不显示。"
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

    async def _resolve_bangumi_target(
        self, event: AstrMessageEvent, raw: str
    ) -> tuple[dict[str, Any] | None, list[Any], str]:
        """把「ID / 名称 / 当前选中」解析为 Bangumi 条目 brief。

        返回 ``(subject, pending_results, error_text)``；多候选时 pending_results 是
        需要由调用方 yield 的候选清单结果。空 ``raw`` 使用当前选择。
        """
        if self.bangumi is None:
            return None, [], "Bangumi 查询已在插件配置中关闭。"
        raw = to_text(raw).strip()
        try:
            if not raw:
                current, hint = self._current_or_hint(event)
                if current is None:
                    return None, [], hint
                if current.kind != "bangumi_subject" or not current.id:
                    return None, [], "当前选中的不是 Bangumi 条目，请先搜索并选择一个条目。"
                subject_id = int(current.id)
            elif raw.isdigit():
                subject_id = int(raw)
            else:
                matches = await self.bangumi.search(
                    raw, limit=int(getattr(self, "_summary", {}).get("option_limit", 10))
                )
                if not matches:
                    return None, [], f"Bangumi 上没有找到「{raw}」，可以换个关键词或直接使用 ID。"
                if len(matches) > 1:
                    items = [self._bangumi_item(item) for item in matches]
                    pending = [
                        result
                        async for result in self._send_search_result(
                            event,
                            items,
                            keyword=raw,
                            source="Bangumi",
                            raw_subjects=matches,
                        )
                    ]
                    return (
                        None,
                        pending,
                        "已列出候选：请用 /冻鳗 选择 <序号> 选中后再发送本指令，或直接使用条目 ID。",
                    )
                subject_id = int(matches[0]["id"])
            subject = await self.bangumi.get_subject(subject_id)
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

    def _prepare_entry(
        self,
        shelf: dict[str, Any],
        subject: dict[str, Any],
        **updates: Any,
    ) -> dict[str, Any]:
        sid = str(subject.get("id"))
        existing = (shelf.get("items") or {}).get(sid)
        base = entry_from_subject(subject)
        if isinstance(existing, dict):
            entry = dict(existing)
            for key in ("title", "original", "image", "eps", "date", "score", "subject_type"):
                if not entry.get(key):
                    entry[key] = base.get(key)
        else:
            entry = dict(base)
            entry["status"] = 0
        entry.update(updates)
        entry["dirty"] = True
        entry["updated_at"] = int(time.time())
        return entry

    async def _persist_shelf_entry(
        self,
        user_key: str,
        account: dict[str, Any],
        shelf: dict[str, Any],
        entry: dict[str, Any],
    ) -> tuple[bool, str]:
        """写本地书架并立即尝试推送到 Bangumi；失败保留 dirty 以等待 /同步。"""
        shelf.setdefault("items", {})[str(entry["subject_id"])] = entry
        shelf["version"] = SHELF_VERSION
        await self.userdata.save_shelf(user_key, shelf)
        token = to_text(account.get("access_token"))
        try:
            await push_shelf_entry(self.bangumi, token, entry)
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)
        entry["dirty"] = False
        entry["progress_dirty"] = False
        entry["updated_at"] = int(time.time())
        await self.userdata.save_shelf(user_key, shelf)
        return True, ""

    @staticmethod
    def _sync_feedback(note: str, synced: bool, error: str = "") -> str:
        if synced:
            return f"{note}（已同步到 Bangumi）"
        return f"{note}（已保存到本地；Bangumi 同步失败：{error[:160]}，稍后 /冻鳗 同步 重试）"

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

    async def _impl_cmd_compare(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """多站评分对比：Bangumi × AniList。"""
        event.stop_event()
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        subject, pending, error = await self._resolve_bangumi_target(
            event, "" if args is GreedyStr else to_text(args)
        )
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        try:
            media = await self._find_anilist_media(subject)
        except Exception as exc:  # noqa: BLE001
            _log_failure("AniList 查询", exc)
            yield event.plain_result(f"AniList 查询失败：{exc}")
            return

        title = to_text(subject.get("name_cn")) or to_text(subject.get("name")) or "条目"
        original = to_text(subject.get("name"))
        bgm_score = self._bgm_score_text(subject)
        bgm_eps = to_text(subject.get("eps_count")) or "未知"
        bgm_year = to_text(subject.get("date"))[:4] or "未知"
        bgm_type = to_text(subject.get("type")) or "未知"
        bgm_rank = to_text(subject.get("rank")) or "暂无排名"
        bgm_tags = to_text(subject.get("tags"))
        rows: list[dict[str, str]] = []

        if media is not None:
            al_score = media.get("score")
            al_score_text = f"{al_score}/100" if al_score is not None else "暂无评分"
            rows.append(
                {
                    "left": "评分",
                    "main": f"Bangumi {bgm_score}",
                    "right": f"AniList {al_score_text}",
                }
            )
            rows.append(
                {
                    "left": "排名",
                    "main": f"Bangumi {bgm_rank}",
                    "right": f"AniList 第 {media.get('id')} 号条目",
                }
            )
            rows.append(
                {
                    "left": "集数",
                    "main": f"Bangumi {bgm_eps} 集",
                    "right": f"AniList {media.get('episodes') or '未知'} 集",
                }
            )
            al_year = media.get("season_year") or "未知"
            rows.append(
                {
                    "left": "时间",
                    "main": f"{bgm_type} · {bgm_year}",
                    "right": f"{media.get('format') or '—'} · {al_year}",
                }
            )
            al_genres = "、".join(media.get("genres") or [])
            rows.append(
                {
                    "left": "标签",
                    "main": bgm_tags or "—",
                    "right": al_genres or "—",
                }
            )
            note = f"AniList：{media.get('site_url')}"
            subtitle = "Bangumi × AniList（评分/集数/类型对比）"
            fallback = (
                f"🎬 多站评分对比｜《{title}》"
                + (f"（{original}）" if original and original != title else "")
                + f"\nBangumi：{bgm_score} ｜ {bgm_rank} ｜ {bgm_eps} 集 ｜ {bgm_type} ｜ {bgm_year}"
                + f"\nAniList：{al_score_text} ｜ {media.get('format') or '—'} ｜ {media.get('episodes') or '未知'} 集"
                + f" ｜ {al_year} ｜ 制作：{'、'.join(media.get('studios') or []) or '—'}"
                + f"\n标签：Bangumi {bgm_tags or '—'} ／ AniList {al_genres or '—'}"
                + f"\nBangumi：{to_text(subject.get('url'))}\nAniList：{media.get('site_url')}"
            )
        else:
            rows.append({"left": "评分", "main": f"Bangumi {bgm_score}", "right": "AniList 未匹配"})
            rows.append({"left": "排名", "main": f"Bangumi {bgm_rank}", "right": ""})
            rows.append({"left": "集数", "main": f"Bangumi {bgm_eps} 集", "right": ""})
            rows.append({"left": "时间", "main": f"{bgm_type} · {bgm_year}", "right": ""})
            rows.append({"left": "标签", "main": bgm_tags or "—", "right": ""})
            note = "未在 AniList 找到同名条目，可尝试用原名/罗马音再搜"
            subtitle = "Bangumi（AniList 未匹配）"
            fallback = (
                f"🎬 多站评分对比｜《{title}》\n"
                f"Bangumi：{bgm_score} ｜ {bgm_rank} ｜ {bgm_eps} 集 ｜ {bgm_type} ｜ {bgm_year}\n"
                f"标签：{bgm_tags or '—'}\n"
                "AniList：未匹配到同名条目（中文标题可尝试用原名/罗马音）。\n"
                f"Bangumi：{to_text(subject.get('url'))}"
            )

        async for result in self._send_list_card(
            event,
            kind="多站评分对比",
            title=f"《{title}》",
            subtitle=subtitle,
            rows=rows,
            url=to_text(subject.get("url")),
            note=note,
            fallback=fallback,
        ):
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

    async def _impl_cmd_recommend(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """基于 AniList 的相似作品推荐。"""
        event.stop_event()
        if self.anilist is None:
            yield event.plain_result("AniList 扩展已在插件配置中关闭。")
            return
        subject, pending, error = await self._resolve_bangumi_target(
            event, "" if args is GreedyStr else to_text(args)
        )
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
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
    async def _image_search_bytes(self, event: AstrMessageEvent) -> bytes | None:
        """提取图片字节：优先用插件 HTTP（走代理）下载 URL，再回退 AstrBot 的 base64。"""
        try:
            messages = event.get_messages() or []
        except Exception:  # noqa: BLE001
            messages = []
        for segment in reversed(list(messages)):
            name = type(segment).__name__.lower()
            if "image" not in name:
                continue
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
                continue
        return None

    async def _impl_cmd_image_search(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """以图搜番：上传截图识别动画/集数/时间点。"""
        event.stop_event()
        if self.tracemoe is None:
            yield event.plain_result("trace.moe 以图搜番已在插件配置中关闭。")
            return
        data = await self._image_search_bytes(event)
        if not data:
            yield event.plain_result(
                "没有在当前消息里找到图片。请把截图和指令放在同一条消息中发送：\n"
                "（图片）+ /冻鳗 以图搜番"
            )
            return
        try:
            result = await self.tracemoe.search_image(data, max_results=3)
        except Exception as exc:  # noqa: BLE001
            _log_failure("以图搜番", exc)
            yield event.plain_result(f"以图搜番失败：{exc}")
            return
        matches = result.get("matches") or []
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
        bgm_line = ""
        if self.bangumi is not None:
            try:
                found = await self.bangumi.search(
                    to_text(
                        top.get("title_english") or top.get("title_romaji") or top.get("title")
                    ),
                    limit=1,
                )
                if found:
                    bgm_line = f"Bangumi：https://bgm.tv/subject/{found[0].get('id')}"
            except Exception:  # noqa: BLE001 - 仅作附加链接
                pass
        rows = []
        lines = ["🔎 以图搜番结果（trace.moe）"]
        for index, match in enumerate(matches, start=1):
            similarity = float(match.get("similarity") or 0)
            episode = match.get("episode")
            episode_text = f"第 {episode} 集" if episode not in (None, "", 0) else "集数未知"
            rows.append(
                {
                    "left": f"{similarity * 100:.0f}%",
                    "main": to_text(match.get("title")) or "未知作品",
                    "right": episode_text,
                }
            )
            start = _fmt_seconds(match.get("from_time"))
            end = _fmt_seconds(match.get("to_time"))
            lines.append(
                f"{index}. {match.get('title') or '未知作品'} ｜ {episode_text} ｜ {start}-{end} ｜ 相似度 {similarity * 100:.0f}%"
            )
        if bgm_line:
            lines.append(bgm_line)
        lines.append(f"AniList：{top.get('site_url') or '—'}")
        if top.get("similarity", 0) < 0.8:
            lines.append("⚠️ 最高相似度较低，结果仅供参考。")
        quota = result.get("quota")
        quota_used = result.get("quota_used")
        note = "trace.moe 匿名额度"
        if quota is not None and quota_used is not None:
            note += f" · 今日剩余 {max(0, int(quota) - int(quota_used))}/{int(quota)} 次"
        fallback = "\n".join(lines)
        async for result_item in self._send_list_card(
            event,
            kind="以图搜番",
            title="这是哪部动画？",
            subtitle="trace.moe 截图匹配（按相似度排序）",
            rows=rows,
            url=to_text(top.get("site_url")),
            note=note,
            fallback=fallback,
        ):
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
        old_account = await self.userdata.get_account(user_key)
        account_changed = bool(
            old_account
            and old_account.get("user_id")
            and old_account.get("user_id") != me.get("id")
        )
        if account_changed:
            await self.userdata.clear_shelf(user_key)
        account = {
            "access_token": token,
            "username": me.get("username") or "",
            "nickname": me.get("nickname") or me.get("username") or "",
            "user_id": me.get("id"),
            "logged_in_at": int(time.time()),
            "last_sync_at": int(old_account.get("last_sync_at") or 0)
            if old_account and old_account.get("user_id") == me.get("id")
            else 0,
        }
        await self.userdata.save_account(user_key, account)
        shelf = await self.userdata.get_shelf(user_key)
        sync_note = ""
        try:
            outcome = await sync_shelf(self.bangumi, account, shelf)
            await self.userdata.save_shelf(user_key, shelf)
            if not outcome.get("errors"):
                account["last_sync_at"] = int(time.time())
                await self.userdata.save_account(user_key, account)
            sync_note = (
                f"已同步 Bangumi 收藏：拉取 {outcome['pulled']} 条，推送 {outcome['pushed']} 条"
                f"（远端共 {outcome['remote_total']} 条）"
            )
            if outcome.get("errors"):
                sync_note += f"；部分推送失败：{outcome['errors'][0][:100]}"
        except Exception as exc:  # noqa: BLE001
            sync_note = f"登录成功，但首次同步失败：{str(exc)[:160]}（稍后可 /冻鳗 同步 重试）"
        await self._refresh_feature_counts()
        yield event.plain_result(
            f"✅ 已登录 Bangumi：{account['nickname']}（@{account['username']}，UID {account['user_id']}）\n"
            f"{sync_note}\n"
            "个人令牌已保存在本插件存储中，不会显示在日志/面板里。\n"
            "现在可以发送 /冻鳗 想看、/冻鳗 书架 等指令了。"
        )

    async def _impl_cmd_account(self, event: AstrMessageEvent):
        """查看当前 AstrBot 用户的 Bangumi 登录状态。"""
        event.stop_event()
        user_key, account, shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        stats = shelf_stats(shelf)
        dirty = sum(
            1
            for entry in (shelf.get("items") or {}).values()
            if entry.get("dirty") or entry.get("progress_dirty")
        )
        lines = [
            "🔐 Bangumi 账号状态",
            f"昵称：{account.get('nickname') or '—'}（@{account.get('username') or '—'}，UID {account.get('user_id') or '—'}）",
            "令牌：已保存（不显示）",
            f"书架：{stats['total']} 部 ｜ 待同步：{dirty} 条",
            "发送 /冻鳗 账号 查看，/冻鳗 登出 退出。",
        ]
        yield event.plain_result("\n".join(lines))

    async def _impl_cmd_logout(self, event: AstrMessageEvent):
        """退出当前用户的 Bangumi 登录（不清空其他用户）。"""
        event.stop_event()
        user_key = user_key_from_event(event)
        account = await self.userdata.get_account(user_key)
        if not account:
            yield event.plain_result("当前没有登录 Bangumi 账号。")
            return
        await self.userdata.clear_account(user_key)
        await self._refresh_feature_counts()
        yield event.plain_result(
            f"已退出 Bangumi 登录（{account.get('nickname') or account.get('username') or '用户'}）。\n"
            "本地书架仍保留；重新登录同一账号会继续同步。"
        )

    async def _impl_cmd_sync(self, event: AstrMessageEvent):
        """与 Bangumi 账号双向同步（拉取远端 + 推送本地 dirty 条目）。"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        user_key, account, shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        try:
            outcome = await sync_shelf(self.bangumi, account, shelf)
            await self.userdata.save_shelf(user_key, shelf)
            if not outcome.get("errors"):
                account["last_sync_at"] = int(time.time())
                await self.userdata.save_account(user_key, account)
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 同步", exc)
            yield event.plain_result(f"同步失败：{exc}")
            return
        await self._refresh_feature_counts()
        lines = [
            "🔄 双向同步完成",
            f"拉取远端更新：{outcome['pulled']} 条 ｜ 远端共 {outcome['remote_total']} 条",
            f"推送本地修改：{outcome['pushed']} 条 ｜ 远端删除了 {outcome['removed']} 条",
        ]
        if outcome.get("conflicts"):
            lines.append(f"冲突处理：{outcome['conflicts']} 条（本地未同步修改优先）")
        if outcome.get("truncated"):
            lines.append("⚠️ 远端收藏超过单次同步上限（前 500 条）；本次跳过「远端已删除」判断。")
        if outcome.get("errors"):
            lines.append(f"⚠️ 部分条目推送失败：{outcome['errors'][0][:160]}（保留待下次同步）")
        lines.append("本地书架已与 Bangumi 账号同步。")
        yield event.plain_result("\n".join(lines))

    # ================================================================ 书架
    async def _impl_cmd_shelf_status(
        self,
        event: AstrMessageEvent,
        args: GreedyStr = GreedyStr,
        status: int = 1,
    ):
        """把条目加入书架并设置状态（想看/在看/看过/搁置/抛弃）。"""
        event.stop_event()
        label = STATUS_NAMES.get(status, "想看")
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        user_key, account, shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        subject, pending, error = await self._resolve_bangumi_target(event, raw)
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        entry = self._prepare_entry(shelf, subject, status=status)
        synced, err = await self._persist_shelf_entry(user_key, account, shelf, entry)
        await self._refresh_feature_counts()
        note = f"📚 已将《{entry.get('title')}》标记为「{label}」"
        yield event.plain_result(self._sync_feedback(note, synced, err))

    async def _impl_cmd_rate(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """给条目评分：/冻鳗 评分 9（当前选择）或 /冻鳗 评分 <ID|名称> 9。"""
        event.stop_event()
        usage = "用法：/冻鳗 评分 <0-10>（使用当前选择）或 /冻鳗 评分 <ID|名称> <0-10>"
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        tokens = raw.split()
        if not tokens or not tokens[-1].isdigit():
            yield event.plain_result(usage)
            return
        rate = int(tokens[-1])
        if not (0 <= rate <= 10):
            yield event.plain_result(usage)
            return
        raw_subject = " ".join(tokens[:-1]).strip()
        user_key, account, shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        subject, pending, error = await self._resolve_bangumi_target(event, raw_subject)
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        existing = (shelf.get("items") or {}).get(str(subject.get("id")))
        updates: dict[str, Any] = {"rate": rate}
        if not existing:
            updates["status"] = 2
        entry = self._prepare_entry(shelf, subject, **updates)
        synced, err = await self._persist_shelf_entry(user_key, account, shelf, entry)
        note = (
            f"已清除《{entry.get('title')}》的评分"
            if rate == 0
            else f"⭐ 已为《{entry.get('title')}》评分：{rate}/10"
        )
        yield event.plain_result(self._sync_feedback(note, synced, err))

    async def _impl_cmd_comment(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """写短评：/冻鳗 短评 <文本>（当前选择）或 /冻鳗 短评 <ID> <文本>。"""
        event.stop_event()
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
        if first.isdigit() and rest.strip():
            raw_subject = first
            comment = rest.strip()
        comment = comment[:500]
        user_key, account, shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        subject, pending, error = await self._resolve_bangumi_target(event, raw_subject)
        for result in pending:
            yield result
        if subject is None:
            if error:
                yield event.plain_result(error)
            return
        existing = (shelf.get("items") or {}).get(str(subject.get("id")))
        updates: dict[str, Any] = {"comment": comment}
        if not existing:
            updates["status"] = 2
        entry = self._prepare_entry(shelf, subject, **updates)
        synced, err = await self._persist_shelf_entry(user_key, account, shelf, entry)
        note = f"📝 已为《{entry.get('title')}》保存短评（{len(comment)} 字）"
        yield event.plain_result(self._sync_feedback(note, synced, err))

    async def _impl_cmd_progress(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """更新观看进度：/冻鳗 进度 <集数>（当前选择）或 /冻鳗 进度 <ID|名称> <集数>。"""
        event.stop_event()
        usage = "用法：/冻鳗 进度 <集数>（使用当前选择）或 /冻鳗 进度 <ID|名称> <集数>"
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        raw = "" if args is GreedyStr else to_text(args).strip()
        tokens = raw.split()
        if not tokens or not tokens[-1].isdigit():
            yield event.plain_result(usage)
            return
        progress = int(tokens[-1])
        raw_subject = " ".join(tokens[:-1]).strip()
        user_key, account, shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        subject, pending, error = await self._resolve_bangumi_target(event, raw_subject)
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
        existing = (shelf.get("items") or {}).get(str(subject.get("id")))
        updates: dict[str, Any] = {"ep_status": progress}
        if subject_type in (2, 5):
            updates["progress_dirty"] = True
        if not existing or int(existing.get("status") or 0) in (0, 1) and progress > 0:
            updates["status"] = 3
        entry = self._prepare_entry(shelf, subject, **updates)
        synced, err = await self._persist_shelf_entry(user_key, account, shelf, entry)
        total_text = f"/{eps_total}" if eps_total else ""
        note = f"📺 已将《{entry.get('title')}》的进度更新为 {progress}{total_text} 集"
        yield event.plain_result(self._sync_feedback(note, synced, err))

    async def _impl_cmd_shelf(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看个人书架（可按状态筛选）。"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        user_key, account, shelf = await self._shelf_context(event)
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
        entries = sorted_shelf_entries(shelf, filter_status)
        stats = shelf_stats(shelf)
        if not entries:
            yield event.plain_result(format_shelf_text(entries, status_label=label))
            return
        rows = []
        for entry in entries[:18]:
            sid = str(entry.get("subject_id"))
            extras = []
            if int(entry.get("rate") or 0):
                extras.append(f"★{int(entry.get('rate'))}")
            if int(entry.get("ep_status") or 0):
                extras.append(f"进度 {int(entry.get('ep_status'))}")
            if entry.get("dirty") or entry.get("progress_dirty"):
                extras.append("待同步")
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
        dirty = sum(
            1
            for entry in (shelf.get("items") or {}).values()
            if entry.get("dirty") or entry.get("progress_dirty")
        )
        note = f"还有 {max(0, len(entries) - 18)} 部未显示" if len(entries) > 18 else ""
        if dirty:
            note = (note + "；" if note else "") + f"{dirty} 条待同步，发送 /冻鳗 同步"
        async for result in self._send_list_card(
            event,
            kind=f"我的书架 · {label}",
            title=f"📚 {account.get('nickname') or account.get('username') or '我的'} 的书架",
            subtitle=subtitle,
            rows=rows,
            url="",
            note=note,
            fallback=format_shelf_text(entries, status_label=label),
        ):
            yield result

    async def _impl_cmd_stats(self, event: AstrMessageEvent):
        """查看个人书架统计。"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        user_key, account, shelf = await self._shelf_context(event)
        if not account:
            yield event.plain_result(self._need_login_text())
            return
        stats = shelf_stats(shelf)
        if not stats["total"]:
            yield event.plain_result(
                "书架还是空的：登录后搜索并用 /冻鳗 想看 加入，统计会出现在这里。"
            )
            return
        nickname = account.get("nickname") or account.get("username") or ""
        text = format_shelf_stats(stats, nickname=nickname)
        rated = [
            entry
            for entry in (shelf.get("items") or {}).values()
            if int(entry.get("rate") or 0) > 0
        ]
        if rated:
            top = sorted(rated, key=lambda entry: -int(entry.get("rate") or 0))[:5]
            text += "\n我的最高分：" + " ｜ ".join(
                f"《{entry.get('title')}》★{int(entry.get('rate'))}" for entry in top
            )
        yield event.plain_result(text)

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
            footer="回复 /冻鳗 订阅 关闭 退订 · /冻鳗 今日新番 手动查看",
        )
        text = compose_digest(
            payload.get("calendar_days"),
            now=payload.get("now"),
            calendar_error=to_text(payload.get("calendar_error")),
            items=payload.get("items") or [],
        )
        return card, text, payload

    async def _impl_cmd_subscribe(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """每个会话独立配置每日新番推送：开启 / 关闭 / 推送时间。"""
        event.stop_event()
        if not self._summary.get("subscriptions_enabled", True):
            yield event.plain_result("订阅 / 每日新番推送已在插件配置中关闭。")
            return
        store = SubscriptionStore(
            getattr(self, "storage", None) or getattr(self.context, "storage", None)
        )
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
        """手动立即查看/推送今日新番（名称 + 封面，一张图片）。"""
        event.stop_event()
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
        record = await store.get(scope)
        if record and record.get("enabled", True):
            record["last_date"] = payload["now"].date().isoformat()
            record["updated_at"] = int(time.time())
            await store.save(scope, record)

    async def _maybe_send_digests(self, now: dt.datetime | None = None) -> int:
        """检查所有已开启订阅，到点发送今日新番图；返回成功发送条数（便于测试）。"""
        moment = now or dt.datetime.now()
        if not self._summary.get("subscriptions_enabled", True):
            return 0
        store = SubscriptionStore(
            getattr(self, "storage", None) or getattr(self.context, "storage", None)
        )
        records = await store.list_all()
        due = [(scope, record) for scope, record in records if is_due(record, moment)]
        if not due:
            return 0

        # 内容与个人无关：同一轮所有到期会话共用同一份今日新番图和文本。
        card: dict[str, Any] | None = None
        fallback = ""
        payload: dict[str, Any] = {}
        try:
            card, fallback, payload = await self._build_digest_card(now=moment)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"{LOG_PREFIX} 构建今日新番简报失败: {exc}")
            fallback = compose_digest(
                [],
                now=moment,
                calendar_error=f"今日新番数据生成失败：{str(exc)[:80]}",
            )

        image_path: str | None = None
        if card is not None and (payload.get("items") or []) and not payload.get("calendar_error"):
            try:
                image_path = await self.renderer.render("digest", card)
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"{LOG_PREFIX} 今日新番图渲染失败，将改发文本: {exc}")
                image_path = None

        sent_count = 0
        for scope, record in due:
            session = to_text(record.get("session"))
            sent = False
            try:
                if session and callable(getattr(self.context, "send_message", None)):
                    from astrbot.api.event import MessageChain

                    if image_path:
                        chain = MessageChain().file_image(image_path)
                    else:
                        chain = MessageChain().message(fallback)
                    await self.context.send_message(session, chain)
                    sent = True
                else:
                    logger.warning(
                        f"{LOG_PREFIX} 无法主动发送今日新番（缺少 session 或 send_message）"
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"{LOG_PREFIX} 发送今日新番失败: {exc}")
            record["last_date"] = moment.date().isoformat()
            await store.save(scope, record)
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
    async def _impl_cmd_quiz(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """群聊猜番：/冻鳗 猜番 开始，/冻鳗 猜 A-D 作答，/冻鳗 猜 提示/跳过/结束。"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        scope = self._scope(event)
        states = getattr(self, "_quiz_states", None)
        if states is None:
            states = {}
            self._quiz_states = states
        session_state = states.get(scope) or {"round": 0, "correct": 0, "current": None}
        raw = "" if args is GreedyStr else to_text(args).strip()
        lower = raw.lower()

        async def start_round():
            current_state = states.get(scope) or {"round": 0, "correct": 0, "current": None}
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
                "hint": quiz["hint"],
            }
            states[scope] = {
                "round": round_no,
                "correct": int(current_state.get("correct") or 0),
                "current": current,
            }
            return states[scope], ""

        async def send_quiz_card(round_state: dict[str, Any]):
            current = round_state.get("current") or {}
            item = current.get("item") or {}
            cover_uri = await self.renderer.image_uri(to_text(item.get("image")), max_width=420)
            card = card_data.quiz_card(
                cover=cover_uri,
                options=current.get("options") or [],
                hint="",
                note="回复 /冻鳗 猜 A-D 作答 · /冻鳗 猜 提示 / 跳过",
                round_no=int(round_state.get("round") or 1),
            )
            options = current.get("options") or []
            lines = [
                f"🎬 猜番时间 · 第 {round_state.get('round', 1)} 轮（本会话已答对 {round_state.get('correct', 0)} 题）",
                "看封面猜作品：",
            ]
            for index, option in enumerate(options):
                lines.append(f"{'ABCD'[index]}. {option}")
            lines.append("回复 /冻鳗 猜 A-D（或 1-4）作答；/冻鳗 猜 提示；/冻鳗 猜 跳过。")
            fallback = "\n".join(lines)
            return card, fallback

        if not raw or lower in ("开始", "新题", "再来", "下一题", "start", "new"):
            round_state, error = await start_round()
            if round_state is None:
                yield event.plain_result(error)
                return
            card, fallback = await send_quiz_card(round_state)
            async for result in self._send_card(event, "quiz", card, fallback):
                yield result
            return

        current = session_state.get("current")
        if lower in ("提示", "hint"):
            if not current:
                yield event.plain_result("当前没有进行中的猜番，发送 /冻鳗 猜番 开始。")
                return
            yield event.plain_result(f"💡 提示：{current.get('hint') or '暂无提示'}")
            return

        if lower in ("跳过", "skip", "答案", "看答案"):
            if not current:
                yield event.plain_result("当前没有进行中的猜番，发送 /冻鳗 猜番 开始。")
                return
            answer = current.get("answer_index", 0)
            options = current.get("options") or []
            answer_text = options[answer] if 0 <= answer < len(options) else "—"
            states[scope] = {
                "round": session_state.get("round", 1),
                "correct": session_state.get("correct", 0),
                "current": None,
            }
            yield event.plain_result(
                f"⏭️ 答案是：{answer_text}（{'ABCD'[answer]}）。发送 /冻鳗 猜番 继续下一题。"
            )
            return

        if lower in ("结束", "退出", "stop", "quit"):
            states.pop(scope, None)
            yield event.plain_result(
                f"已结束猜番。本会话共答对 {int(session_state.get('correct') or 0)} 题。"
            )
            return

        if not current:
            yield event.plain_result(
                "当前没有进行中的猜番，发送 /冻鳗 猜番 开始，或 /冻鳗 猜 A-D 作答。"
            )
            return
        options = current.get("options") or []
        choice = parse_choice(raw, len(options))
        if choice is None:
            yield event.plain_result("请输入 A-D（或 1-4）作答；发送 /冻鳗 猜 提示 / 跳过。")
            return
        if choice == current.get("answer_index"):
            correct = int(session_state.get("correct") or 0) + 1
            states[scope] = {
                "round": session_state.get("round", 1),
                "correct": correct,
                "current": None,
            }
            answer_text = options[choice]
            async for result in self._send(
                event,
                f"✅ 答对了！答案是《{answer_text}》。本会话已答对 {correct} 题，发送 /冻鳗 猜番 继续。",
            ):
                yield result
            subject_id = int(current.get("subject_id") or 0)
            if subject_id:
                async for result in self._send_subject_detail(
                    event, subject_id, hint=f"🎉 猜番答对：{answer_text}"
                ):
                    yield result
            return
        yield event.plain_result(
            f"❌ 不对哦，再想想～（你选了 {'ABCD'[choice]}，回复 /冻鳗 猜 A-D 继续，或 /冻鳗 猜 提示 / 跳过）"
        )
