"""指令实现与数据整形辅助（由 main.py 的注册壳调用）。

注意：AstrBot 会按 handler 的 ``__module__`` 精确匹配插件模块路径来绑定指令，
所以带 ``@acgn.command`` 的注册函数必须留在 ``main.py``；这里放实现体（``_impl_*``）
与内部辅助方法，由 ``CommandsMixin`` 提供给插件类。
"""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent
from astrbot.core.star.filter.command import GreedyStr

from .constants import (
    LOG_PREFIX,
    PLUGIN_DISPLAY_NAME,
    PLUGIN_VERSION,
)
from .core import bangumi as bgm_fmt
from .core import cards as card_data
from .core import moegirl as moe_fmt
from .core.guide import build_guide_payload
from .core.http import HttpError
from .core.logging_utils import log_failure as _log_failure
from .core.selection import (
    KIND_BANGUMI_CHARACTER,
    KIND_BANGUMI_PERSON,
    KIND_BANGUMI_SUBJECT,
    KIND_MOEGIRL_PAGE,
    SelectionItem,
    SessionState,
    format_option_list,
)
from .core.shelf import user_key_from_event
from .core.utils import clamp, parse_ascii_int, pick, to_text
from .texts import HELP_TEXT, HELP_TEXT_EN

_GUIDE_LOGO_PATH = Path(__file__).resolve().parent / "logo.png"
_GUIDE_LOGO_CACHE: str = ""


def _guide_logo_uri() -> str:
    """本地 logo.png -> data URI（仅用于指南图卡；读取失败时省略）。"""
    global _GUIDE_LOGO_CACHE
    if _GUIDE_LOGO_CACHE:
        return _GUIDE_LOGO_CACHE
    try:
        data = _GUIDE_LOGO_PATH.read_bytes()
    except OSError:
        return ""
    if not data or len(data) > 600_000:
        return ""
    _GUIDE_LOGO_CACHE = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
    return _GUIDE_LOGO_CACHE


ENTITY_KIND_LABELS = {"character": "角色", "person": "人物"}
_ENTITY_GENDER_LABELS = {
    "female": "女",
    "male": "男",
    "f": "女",
    "m": "男",
}
_ENTITY_CAREER_LABELS = {
    "artist": "艺人",
    "seiyu": "声优",
    "actor": "演员",
    "singer": "歌手",
    "composer": "作曲",
    "writer": "脚本",
    "director": "导演",
    "producer": "制作人",
    "illustrator": "插画师",
    "mangaka": "漫画家",
    "animator": "动画师",
    "engineer": "音响",
    "design": "设计",
    "game": "游戏",
    "novel": "小说",
    "script": "脚本",
    "music": "音乐",
    "motion": "动画",
    "photographer": "摄影",
}


class CommandsMixin:
    """指令实现与展示辅助。"""

    def _delta_message(self) -> str:
        return (
            "插件配置已更新并立即生效（数据源、工具注册、订阅调度）。\n"
            "若当前会话的 LLM 工具列表未刷新，可重载插件（或重启 AstrBot）。"
        )

    async def _send(self, event: AstrMessageEvent, text: str):
        """纯文本回复（图片卡片由 _send_card 负责）。"""
        yield event.plain_result(text)

    @property
    def _render_mode(self) -> str:
        """图片卡片 / 纯文本 / 自动（先图卡，失败转文本）。"""
        return to_text(self._summary.get("render_mode")) or "图片卡片"

    @staticmethod
    def _selection_key(scope: str) -> str:
        return f"selection:state:{scope}"

    async def _persist_selection(self, scope: str) -> None:
        """把当前会话的候选/已选条目写入 context.storage（重启后可继续使用）。"""
        storage = getattr(self, "storage", None) or getattr(self.context, "storage", None)
        if storage is None:
            return
        key = self._selection_key(scope)
        try:
            payload = self.selection.export_state(scope)
            if payload is None:
                await storage.delete(key)
            else:
                await storage.set(key, payload)
        except Exception as exc:  # noqa: BLE001 - 持久化失败不影响当前查询
            logger.debug(f"{LOG_PREFIX} 保存候选状态失败: {exc}")

    async def _restore_selection(self) -> int:
        """从 context.storage 恢复未过期的候选/已选条目，返回恢复的会话数。"""
        storage = getattr(self, "storage", None) or getattr(self.context, "storage", None)
        if storage is None:
            return 0
        prefix = "selection:state:"
        try:
            keys = await storage.keys()
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"{LOG_PREFIX} 读取候选状态失败: {exc}")
            return 0
        restored = 0
        for key in keys or []:
            if not isinstance(key, str) or not key.startswith(prefix):
                continue
            try:
                payload = await storage.get(key, None)
            except Exception:  # noqa: BLE001
                continue
            if self.selection.restore_state(key[len(prefix) :], payload):
                restored += 1
        return restored

    async def _locale(self, event: AstrMessageEvent) -> str:
        """会话语言（zh-CN / en-US）；旧版 AstrBot 没有该接口时回退中文。"""
        try:
            return str(await self.context.get_locale(event.unified_msg_origin))
        except Exception:  # noqa: BLE001
            return "zh-CN"

    async def _send_card(
        self,
        event: AstrMessageEvent,
        kind: str,
        card: dict,
        fallback_text: str,
    ):
        """优先发送图片卡片；渲染不可用或配置为文本时降级为文本。"""
        mode = self._render_mode_for(event)
        if mode != "纯文本":
            try:
                path = await self.renderer.render(kind, card)
            except Exception as exc:  # noqa: BLE001 - 渲染异常不应影响回复
                logger.warning(f"{LOG_PREFIX} 卡片渲染异常，改用文本: {exc}")
                path = None
            if path:
                yield event.image_result(path)
                return
        async for result in self._send(event, fallback_text):
            yield result

    async def _cover_uris(self, urls: list[str]) -> list[str]:
        """并发下载多张缩略图并转成 data URI（失败的位置返回空串）。"""
        if not urls:
            return []
        results = await asyncio.gather(
            *(self.renderer.image_uri(u, max_width=260) for u in urls),
            return_exceptions=True,
        )
        return [r if isinstance(r, str) else "" for r in results]

    @staticmethod
    def _parse_int(text: str) -> int:
        text = to_text(text).strip()
        return parse_ascii_int(text, 0) or 0

    @staticmethod
    def _scope(event: AstrMessageEvent) -> str:
        """会话标识：同一群/同一私聊共享候选状态。

        注意：AstrBot 开启「隔离对话」(unique_session) 后，``unified_msg_origin``
        会按用户改写，不能再用来标识一个群。群聊优先用官方建议的
        ``event.get_group_id()``，并带上平台名避免不同平台的群号冲突；
        私聊仍按 ``unified_msg_origin`` 区分。
        """
        try:
            group_id = str(event.get_group_id() or "")
        except Exception:
            group_id = ""
        if group_id:
            # UMO 第一段是平台实例 id（默认常为 "default"），不是平台类型名；
            # WebUI 订阅按 UMO 推导 scope，因此这里必须用 get_platform_id()，
            # 否则群命令与 WebUI 会各写一条、重复推送且「关闭」关不掉另一条。
            platform = ""
            try:
                getter = getattr(event, "get_platform_id", None)
                if callable(getter):
                    platform = str(getter() or "")
                if not platform:
                    platform = str(event.get_platform_name() or "")
            except Exception:
                platform = ""
            return f"group:{platform}:{group_id}"
        try:
            return str(event.unified_msg_origin)
        except Exception:
            return "default"

    def _state(self, event: AstrMessageEvent) -> SessionState | None:
        return self.selection.get(self._scope(event))

    @staticmethod
    def _bangumi_item(raw: dict) -> SelectionItem:
        subtitle_bits = []
        if raw.get("type"):
            subtitle_bits.append(to_text(raw["type"]))
        if raw.get("date"):
            subtitle_bits.append(to_text(raw["date"]))
        if raw.get("rating"):
            # 「8.8 分 / 40929 人评分」-> 卡片里只显示「8.8 分」，避免过长被截断
            subtitle_bits.append(to_text(raw["rating"]).split("/")[0].strip())
        return SelectionItem(
            id=raw.get("id"),
            title=raw.get("name_cn") or raw.get("name") or "",
            subtitle=" ｜ ".join(subtitle_bits),
            kind=KIND_BANGUMI_SUBJECT,
            source="Bangumi",
            image=raw.get("image") or "",
        )

    @staticmethod
    def _moegirl_item(raw: dict) -> SelectionItem:
        return SelectionItem(
            id=raw.get("pageid"),
            title=raw.get("title") or "",
            subtitle=to_text(raw.get("snippet") or raw.get("description") or "")[:80],
            kind=KIND_MOEGIRL_PAGE,
            source="萌娘百科",
            image="",
        )

    @staticmethod
    def _entity_selection_item(kind: str, raw: dict) -> SelectionItem:
        """把角色/人物搜索结果（或详情）转换成可选择的候选条目。"""
        label = ENTITY_KIND_LABELS.get(kind, "人物")
        type_label = to_text(raw.get("type_label")) or label
        bits = [type_label]
        gender = _ENTITY_GENDER_LABELS.get(
            to_text(raw.get("gender")).strip().lower(), to_text(raw.get("gender")).strip()
        )
        if gender:
            bits.append(gender)
        if kind == "person" and raw.get("career"):
            careers = [
                _ENTITY_CAREER_LABELS.get(part.strip(), part.strip())
                for part in to_text(raw.get("career")).split("、")
                if part.strip()
            ]
            if careers:
                bits.append("、".join(careers[:3]))
        entity_id = raw.get("id")
        if entity_id not in (None, ""):
            bits.append(f"ID {entity_id}")
        image = to_text(raw.get("image")) or to_text(
            pick(raw.get("images") or {}, "large", "common", "medium", "grid", "small", default="")
        )
        return SelectionItem(
            id=entity_id,
            title=to_text(raw.get("name")) or "（未知）",
            subtitle=" ｜ ".join(bits),
            kind=KIND_BANGUMI_CHARACTER if kind == "character" else KIND_BANGUMI_PERSON,
            source=f"Bangumi {label}",
            image=image,
        )

    @staticmethod
    def _strong_entity_matches(records: list[dict], keyword: str) -> list[dict]:
        """按名称相关性筛选角色/人物候选（完全相等优先，其次包含关系）。"""
        scored: list[tuple[int, int, dict]] = []
        for position, raw in enumerate(records):
            if not isinstance(raw, dict):
                continue
            score = max(
                bgm_fmt.entity_name_score(raw.get("name"), keyword),
                bgm_fmt.entity_name_score(raw.get("name_cn"), keyword),
            )
            if score >= 2:
                scored.append((score, position, raw))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [raw for _score, _position, raw in scored]

    async def _send_entity_candidates(
        self,
        event: AstrMessageEvent,
        kind: str,
        keyword: str,
        records: list[dict],
        *,
        hint: str = "",
    ):
        """输出角色/人物候选卡；选中后由 /选择 展示对应档案。"""
        items = [self._entity_selection_item(kind, raw) for raw in records]
        source = f"Bangumi {ENTITY_KIND_LABELS.get(kind, '人物')}候选"
        async for result in self._send_search_result(
            event,
            items,
            keyword=keyword,
            source=source,
            raw_subjects=records,
            hint=hint,
        ):
            yield result

    async def _resolve_entity_name(
        self,
        event: AstrMessageEvent,
        primary_kind: str,
        keyword: str,
        *,
        candidate_hint: str = "",
    ) -> tuple[str | None, dict | None, str, list[Any]]:
        """按名称解析 Bangumi 角色/人物。

        返回 ``(effective_kind, raw_entity, note, outputs)``：
        - 唯一强匹配：返回实体，由调用方展示档案/作品；
        - 多个强匹配：已发送候选卡，outputs 为待调用方 yield 的结果列表，kind 为 None；
        - 两类均无强匹配：都返回空，由调用方给无结果提示。
        主类型没有强匹配时会自动跨类型（人物↔角色）回退并给出 note。
        """
        if self.bangumi is None:
            raise RuntimeError("Bangumi 查询已在插件配置中关闭")
        limit = int(self._summary.get("option_limit", 10))

        async def _search(kind: str) -> list[dict]:
            if kind == "character":
                return await self.bangumi.search_characters(keyword, limit=limit)
            return await self.bangumi.search_persons(keyword, limit=limit)

        effective_kind = primary_kind
        strong = self._strong_entity_matches(await _search(primary_kind), keyword)
        note = ""
        if not strong:
            other_kind = "person" if primary_kind == "character" else "character"
            other_strong = self._strong_entity_matches(await _search(other_kind), keyword)
            if other_strong:
                effective_kind = other_kind
                strong = other_strong
                other_label = ENTITY_KIND_LABELS.get(other_kind, "角色")
                note = f"「{keyword}」匹配到 Bangumi {other_label}，已切换为{other_label}搜索"
        if not strong:
            return None, None, "", []
        if len(strong) == 1:
            return effective_kind, strong[0], note, []

        hint = candidate_hint
        if note:
            hint = f"{note}；{hint}" if hint else note
        outputs = [
            result
            async for result in self._send_entity_candidates(
                event, effective_kind, keyword, strong[:limit], hint=hint
            )
        ]
        return None, None, note, outputs

    async def _send_entity_profile(
        self,
        event: AstrMessageEvent,
        kind: str,
        entity_id: int,
        *,
        note: str = "",
        remember: bool = False,
    ):
        """输出 Bangumi 角色/人物档案（图片卡片优先，失败回退文本）。"""
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        label = ENTITY_KIND_LABELS.get(kind, "人物")
        try:
            if kind == "character":
                data = await self.bangumi.get_character(int(entity_id))
                fallback = bgm_fmt.format_character_detail(data)
            else:
                data = await self.bangumi.get_person(int(entity_id))
                fallback = bgm_fmt.format_person_detail(data)
            if remember:
                self.selection.set_current(
                    self._scope(event), self._entity_selection_item(kind, data)
                )
                await self._persist_selection(self._scope(event))
            rows = []
            if data.get("gender"):
                rows.append({"left": "性别", "main": to_text(data["gender"]), "right": ""})
            if data.get("birthday"):
                rows.append({"left": "生日", "main": to_text(data["birthday"]), "right": ""})
            if data.get("career"):
                rows.append({"left": "职业", "main": to_text(data["career"]), "right": ""})
            if data.get("summary"):
                rows.append({"left": "简介", "main": to_text(data["summary"]), "right": ""})
            if note:
                fallback = f"{note}\n\n{fallback}"
            async for result in self._send_list_card(
                event,
                kind=f"{label}档案",
                title=to_text(data.get("name")) or "（未知）",
                subtitle=f"Bangumi {label} ID {entity_id}",
                rows=rows,
                url=to_text(data.get("url")),
                note=note,
                fallback=fallback,
            ):
                yield result
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    async def _send_moegirl_entity_results(
        self,
        event: AstrMessageEvent,
        keyword: str,
        results: list[dict],
        *,
        hint: str = "",
    ):
        """输出萌娘百科角色/人物名称搜索结果。

        标题与关键词归一化后完全相等时直接展示条目正文；否则列出候选卡交由 /选择。
        """
        items = [self._moegirl_item(raw) for raw in results]
        exact = next(
            (
                item
                for item in items
                if item.title and bgm_fmt.entity_name_score(item.title, keyword) == 3
            ),
            None,
        )
        if exact is not None:
            self.selection.set_current(self._scope(event), exact)
            await self._persist_selection(self._scope(event))
            async for result in self._send_moegirl_page(event, exact.title):
                yield result
            return
        async for result in self._send_search_result(
            event,
            items,
            keyword=keyword,
            source="萌娘百科（标题前缀匹配）",
            cover_titles=[item.title for item in items],
            hint=hint or "回复 /冻鳗 选择 <序号> 查看萌娘百科条目",
        ):
            yield result

    async def _send_entity_works(
        self,
        event: AstrMessageEvent,
        kind: str,
        entity_id: int,
        *,
        limit: int = 20,
        note: str = "",
    ):
        """输出人物参与作品 / 角色登场作品。"""
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        try:
            limit = clamp(limit, 1, 50, 20)
            if kind == "character":
                profile = await self.bangumi.get_character(int(entity_id))
                subjects = await self.bangumi.get_character_subjects(int(entity_id), limit=limit)
                heading = "角色登场作品"
                profile_kind = "characters"
            else:
                profile = await self.bangumi.get_person(int(entity_id))
                subjects = await self.bangumi.get_person_subjects(int(entity_id), limit=limit)
                heading = "人物参与作品"
                profile_kind = "persons"
            name = to_text(profile.get("name")) or f"ID {entity_id}"
            fallback = bgm_fmt.format_person_subjects(subjects, name=name, kind=kind)
            if note:
                fallback = f"{note}\n\n{fallback}"
            if not subjects:
                async for result in self._send(event, fallback):
                    yield result
                return
            rows = []
            for item in subjects:
                left = to_text(item.get("staff")) or to_text(item.get("type")) or "作品"
                right = (
                    f"{item.get('type')} · ID {item.get('id')}"
                    if item.get("type")
                    else f"ID {item.get('id')}"
                )
                rows.append(
                    {"left": left, "main": f"《{to_text(item.get('name'))}》", "right": right}
                )
            async for result in self._send_list_card(
                event,
                kind=heading,
                title=f"{name} · 作品",
                subtitle=f"Bangumi {profile_kind} ID {entity_id} ｜ 显示前 {len(subjects)} 部",
                rows=rows,
                url=to_text(profile.get("url")),
                note=note,
                fallback=fallback,
            ):
                yield result
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    async def _send_subject_characters(
        self, event: AstrMessageEvent, subject_id: int, *, hint: str = ""
    ):
        """输出某条目的角色与声优。"""
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        subject = await self.bangumi.get_subject(subject_id)
        characters = await self.bangumi.get_characters(subject_id, limit=15)
        fallback = bgm_fmt.format_characters(subject, characters)
        if hint:
            fallback = f"{hint}\n\n{fallback}"
        rows = [
            {
                "left": to_text(ch.get("relation")) or "角色",
                "main": to_text(ch.get("name")) or "（未知）",
                "right": ("CV " + "、".join(ch.get("actors") or [])) if ch.get("actors") else "",
            }
            for ch in characters
        ]
        name = to_text(subject.get("name_cn") or subject.get("name"))
        async for result in self._send_list_card(
            event,
            kind="角色与声优",
            title=f"《{name}》" if name else "角色与声优",
            subtitle=f"共 {len(characters)} 位角色",
            rows=rows,
            url=f"https://bgm.tv/subject/{subject_id}",
            note=hint,
            fallback=fallback,
        ):
            yield result

    async def _send_search_result(
        self,
        event: AstrMessageEvent,
        items: list[SelectionItem],
        *,
        keyword: str,
        source: str,
        raw_subjects: list[dict] | None = None,
        cover_titles: list[str] | None = None,
        hint: str = "",
    ):
        """输出搜索结果：命中 1 条直接给详情，多条则列出编号清单。

        - Bangumi 候选：用条目自带的封面 URL；
        - 萌百候选：用 ``cover_titles`` 批量查 pageimages 取缩略图。
        """
        option_limit = int(self._summary.get("option_limit", 10))
        cover_limit = int(self._summary.get("cover_limit", 4))
        scope = self._scope(event)
        had_pending = self.selection.clear_pending(scope)

        if not items:
            if had_pending:
                await self._persist_selection(scope)
            yield event.plain_result(
                f"没有找到与「{keyword}」相关的条目。\n"
                "可以换个关键词，或先用更短的名称搜索（例如只写作品名的一部分）。"
            )
            return

        # 唯一命中：直接进入详情
        if len(items) == 1 and items[0].kind == KIND_BANGUMI_SUBJECT and items[0].id:
            self.selection.set_current(scope, items[0])
            await self._persist_selection(scope)
            async for result in self._send_subject_detail(event, int(items[0].id)):
                yield result
            return

        self.selection.remember(scope, items, source=source, keyword=keyword)
        await self._persist_selection(scope)

        # 候选卡：带缩略图的编号清单（只展示关键信息：标题 + 类型/日期/评分）
        covers: dict[int, str] = {}
        want_covers = cover_limit > 0 and self._render_mode_for(event) != "纯文本"
        if want_covers and raw_subjects:
            picked = raw_subjects[: min(cover_limit, option_limit)]
            uris = await self._cover_uris([to_text(raw.get("image")) for raw in picked])
            covers = {index + 1: uri for index, uri in enumerate(uris) if uri}
        elif want_covers and cover_titles and self.moegirl is not None:
            # 萌娘百科：一次请求批量取缩略图
            titles = [to_text(t) for t in cover_titles[: min(cover_limit, option_limit)] if t]
            try:
                image_map = await self.moegirl.fetch_title_images(titles)
            except Exception as exc:  # noqa: BLE001 - 缩略图失败不影响主流程
                logger.debug(f"{LOG_PREFIX} 萌百候选缩略图获取失败: {exc}")
                image_map = {}
            for index, item in enumerate(items[: len(titles)], start=1):
                url = image_map.get(to_text(item.title))
                if url:
                    uri = await self.renderer.image_uri(url, max_width=260)
                    if uri:
                        covers[index] = uri

        card = card_data.options_card(
            items,
            keyword=keyword,
            source=source,
            covers=covers,
            max_items=option_limit,
            hint=hint or "回复 /冻鳗 选择 <序号> 查看详情，例如 /冻鳗 选择 1",
        )
        fallback = format_option_list(
            items, keyword=keyword, source=source, max_items=option_limit, hint=hint
        )
        async for result in self._send_card(event, "options", card, fallback):
            yield result

    async def _send_subject_detail(self, event: AstrMessageEvent, subject_id: int, hint: str = ""):
        """输出 Bangumi 条目详情（图片卡片优先）。"""
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        try:
            data = await self.bangumi.get_subject_detailed(int(subject_id))
            fallback = bgm_fmt.format_subject_detail(data)
            if hint:
                fallback = f"{hint}\n\n{fallback}"
            cover_uri = await self.renderer.image_uri(
                to_text((data.get("subject") or {}).get("image"))
            )
            card = card_data.subject_card(data, cover=cover_uri, note=hint)
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result
            return
        async for result in self._send_card(event, "subject", card, fallback):
            yield result

    def _current_or_hint(self, event: AstrMessageEvent) -> tuple[SelectionItem | None, str]:
        """取出当前选中的条目；没有则给出操作提示。"""
        state = self._state(event)
        if state and state.current is not None:
            return state.current, ""
        if state and state.items:
            return None, (
                "你还没有选择条目。请先回复  /冻鳗 选择 <序号>  （可用 /冻鳗 列表 查看候选清单）"
            )
        return None, "请先搜索，例如  /冻鳗 搜索 命运石之门  或  /冻鳗 番组 命运石之门"

    async def _resolve_subject_matches(
        self,
        event: AstrMessageEvent,
        arg: str,
        matches: list[dict],
        *,
        hint: str = "",
    ) -> tuple[int | None, str, list[Any]]:
        """处理条目搜索结果：唯一则返回 ID；多候选则保存候选并返回待发送结果。"""
        if not matches:
            raise HttpError(f"Bangumi 上没有找到「{arg}」")
        items = [self._bangumi_item(raw) for raw in matches]
        if len(items) == 1 and items[0].id:
            self.selection.set_current(self._scope(event), items[0])
            await self._persist_selection(self._scope(event))
            return int(items[0].id), "", []
        # 多候选：生成候选清单结果交给调用方 yield（不能在这里丢弃，否则用户收不到任何回复）
        pending = [
            result
            async for result in self._send_search_result(
                event,
                items,
                keyword=arg,
                source="Bangumi",
                raw_subjects=matches,
                hint=hint,
            )
        ]
        return None, "", pending

    async def _resolve_subject_arg(
        self, event: AstrMessageEvent, arg: str
    ) -> tuple[int | None, str, list[Any]]:
        """把「ID 或名称」解析为条目 ID。

        返回 ``(subject_id, hint, pending_results)``：
        - 纯数字：直接当作 ID；
        - 名称：命中唯一则返回；命中多个则返回候选卡结果列表（由调用方 yield）；
        - 空：使用用户当前选中的条目。
        """
        if self.bangumi is None:
            raise RuntimeError("Bangumi 查询已在插件配置中关闭")

        arg = to_text(arg).strip()
        if self.selection.clear_pending(self._scope(event)):
            await self._persist_selection(self._scope(event))
        if not arg:
            current, hint = self._current_or_hint(event)
            if current is None:
                raise ValueError(hint)
            if current.kind in (KIND_BANGUMI_CHARACTER, KIND_BANGUMI_PERSON):
                label = ENTITY_KIND_LABELS.get(
                    "character" if current.kind == KIND_BANGUMI_CHARACTER else "person", "人物"
                )
                raise ValueError(
                    f"你选中的是 Bangumi {label}，请用 /冻鳗 作品 查看其作品，"
                    "或用 /冻鳗 角色 <作品名> 查看某部作品的角色与声优。"
                )
            if current.kind != KIND_BANGUMI_SUBJECT or not current.id:
                raise ValueError(
                    "你选中的是萌娘百科条目，请用 /冻鳗 萌百 查看，或先搜索 Bangumi 条目。"
                )
            return int(current.id), "", []

        number = parse_ascii_int(arg)
        if number is not None and number > 0:
            return number, "", []

        matches = await self.bangumi.search(arg, limit=int(self._summary.get("option_limit", 10)))
        return await self._resolve_subject_matches(event, arg, matches)

    def _moegirl_state_text(self) -> str:
        """萌娘百科数据源状态（匿名只读，无需登录）。"""
        if self.moegirl is None:
            return "萌娘百科：已关闭"
        return "萌娘百科：启用（匿名查询，标题前缀匹配）"

    async def _build_status_text(self) -> str:
        summary = self._summary
        bangumi_state = "启用" if summary.get("bangumi_enabled") else "关闭"
        lines = [
            f"{PLUGIN_DISPLAY_NAME} {PLUGIN_VERSION}",
            f"总开关：{'启用' if summary.get('enable') else '关闭'}",
            f"Bangumi：{bangumi_state}"
            + ("（已配置 Access Token）" if summary.get("bangumi_token") else "（匿名）")
            + f"｜重试 {summary.get('bangumi_retry', 2)} 次"
            + ("｜已配置备用 API" if summary.get("bangumi_fallback") else ""),
            self._moegirl_state_text(),
            f"AniList：{'启用' if summary.get('anilist_enabled') else '关闭'}"
            f"｜trace.moe：{'启用' if summary.get('trace_moe_enabled') else '关闭'}"
            f"｜订阅：{'启用' if summary.get('subscriptions_enabled') else '关闭'}",
            f"个人书架：{summary.get('bangumi_accounts', 0)} 位用户已登录"
            f"｜{summary.get('shelf_entries', 0)} 条收藏"
            f"｜{summary.get('subscription_count', 0)} 个会话订阅简报",
            f"代理：{self._mask_proxy(summary.get('proxy'))}",
            f"请求超时：{summary.get('timeout')} 秒｜缓存：{summary.get('cache_ttl')} 秒",
            f"输出形式：{summary.get('render_mode')}"
            + (
                f"（质量 {summary.get('card_quality')}，"
                f"{'含' if summary.get('card_show_cover') else '不含'}配图）"
            ),
            f"候选清单：最多 {summary.get('option_limit')} 条｜封面图：{summary.get('cover_limit')} 张"
            f"｜选择状态保留 {summary.get('session_ttl')} 秒",
            f"已注册工具（{len(self._tool_names)}）：{', '.join(self._tool_names) or '无'}",
        ]
        return "\n".join(lines)

    async def _build_status_text_en(self) -> str:
        """English version of the status response (for en-US sessions)."""
        summary = self._summary
        bangumi_state = "enabled" if summary.get("bangumi_enabled") else "disabled"
        moegirl_state = (
            "enabled (anonymous, title-prefix search)"
            if summary.get("moegirl_enabled")
            else "disabled"
        )
        lines = [
            f"{PLUGIN_DISPLAY_NAME} {PLUGIN_VERSION}",
            f"Master switch: {'ON' if summary.get('enable') else 'OFF'}",
            f"Bangumi: {bangumi_state}"
            + (" (Access Token configured)" if summary.get("bangumi_token") else " (anonymous)")
            + f" | retry {summary.get('bangumi_retry', 2)}"
            + (" | fallback API configured" if summary.get("bangumi_fallback") else ""),
            f"Moegirlpedia: {moegirl_state}",
            f"AniList: {'enabled' if summary.get('anilist_enabled') else 'disabled'}"
            f" | trace.moe: {'enabled' if summary.get('trace_moe_enabled') else 'disabled'}"
            f" | subscriptions: {'enabled' if summary.get('subscriptions_enabled') else 'disabled'}",
            f"Personal shelf: {summary.get('bangumi_accounts', 0)} signed-in users"
            f" | {summary.get('shelf_entries', 0)} entries"
            f" | {summary.get('subscription_count', 0)} digest subscriptions",
            f"Proxy: {self._mask_proxy(summary.get('proxy'))}",
            f"Timeout: {summary.get('timeout')}s | cache: {summary.get('cache_ttl')}s",
            f"Output format: {summary.get('render_mode')}"
            + f" (quality {summary.get('card_quality')}, "
            + f"{'with' if summary.get('card_show_cover') else 'without'} images)",
            f"Candidates: up to {summary.get('option_limit')} | thumbnails: "
            f"{summary.get('cover_limit')} | selection TTL: {summary.get('session_ttl')}s",
            f"Registered tools ({len(self._tool_names)}): {', '.join(self._tool_names) or 'none'}",
        ]
        return "\n".join(lines)

    async def _impl_cmd_help(self, event: AstrMessageEvent):
        """查看插件使用指南（图片卡片优先，失败回退文本）。"""
        event.stop_event()
        en = await self._locale(event) == "en-US"
        text = HELP_TEXT_EN if en else HELP_TEXT
        logo = _guide_logo_uri() if self._render_mode_for(event) != "纯文本" else ""
        card = card_data.guide_card(
            build_guide_payload("en-US" if en else "zh-CN", PLUGIN_VERSION),
            logo=logo,
        )
        async for result in self._send_card(event, "guide", card, text):
            yield result

    async def _impl_cmd_status(self, event: AstrMessageEvent):
        """查看插件状态"""
        event.stop_event()
        text = (
            await self._build_status_text_en()
            if await self._locale(event) == "en-US"
            else await self._build_status_text()
        )
        async for result in self._send(event, text):
            yield result

    async def _impl_cmd_pref(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看/设置当前会话的输出形式偏好（用 context.storage 持久化）"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        en = await self._locale(event) == "en-US"
        current = self._render_mode_for(event)
        if not raw:
            scope_key = self._pref_key(self._scope(event))
            override = self._prefs.get(self._scope(event)) or ""
            if en:
                text = (
                    f"Current output format: {current} (global default: {self._render_mode})\n"
                    f"Session override: {override or 'none'}\n"
                    f"Storage key: {scope_key}\n"
                    "Usage: /acgn pref [图片卡片|自动|纯文本|默认]"
                )
            else:
                text = (
                    f"当前会话输出形式：{current}（全局默认：{self._render_mode}）\n"
                    f"本会话偏好：{override or '未设置'}\n"
                    f"存储键：{scope_key}\n"
                    "用法：/冻鳗 偏好 [图片卡片|自动|纯文本|默认]"
                )
            yield event.plain_result(text)
            return

        aliases = {
            "card": "图片卡片",
            "cards": "图片卡片",
            "auto": "自动",
            "text": "纯文本",
            "plain": "纯文本",
            "default": "默认",
            "reset": "默认",
            "全局": "默认",
        }
        mode = aliases.get(raw.lower(), raw)
        if mode not in ("图片卡片", "自动", "纯文本", "默认"):
            if en:
                yield event.plain_result("Usage: /acgn pref [图片卡片|自动|纯文本|默认]")
            else:
                yield event.plain_result("用法：/冻鳗 偏好 [图片卡片|自动|纯文本|默认]")
            return

        persisted = await self._set_render_pref(event, "" if mode == "默认" else mode)
        if mode == "默认":
            message = (
                "Session output format preference cleared."
                if en
                else "已清除本会话的输出形式偏好，回退到全局设置。"
            )
        else:
            message = (
                f"Session output format set to: {mode}."
                if en
                else f"已设置本会话输出形式为「{mode}」。"
            )
        if persisted:
            message += (
                " Persisted via context.storage (survives reload/restart)."
                if en
                else "偏好已持久化（重载/重启后仍生效）。"
            )
        elif self.context is not None:
            message += (
                " (Storage unavailable in this AstrBot version; only this runtime is affected.)"
                if en
                else "（当前 AstrBot 环境无法写入偏好存储，仅本次运行内生效）"
            )
        yield event.plain_result(message)

    async def _impl_cmd_reload(self, event: AstrMessageEvent):
        """重新读取配置（仅管理员）"""
        event.stop_event()
        self._apply_config()
        starter = getattr(self, "_start_digest_scheduler", None)
        if callable(starter):
            starter()
        refresh = getattr(self, "_refresh_feature_counts", None)
        if callable(refresh):
            await refresh()
        async for result in self._send(event, self._delta_message()):
            yield result

    async def _impl_cmd_select(self, event: AstrMessageEvent, index: str = ""):
        """从候选清单中选择条目并查看详情，如 /冻鳗 选择 1"""
        state = self._state(event)
        if state is None or not state.items:
            yield event.plain_result("还没有候选清单。请先搜索，例如  /冻鳗 搜索 命运石之门")
            return
        number = self._parse_int(index)
        if number <= 0:
            async for result in self._send(
                event,
                format_option_list(
                    state.items,
                    keyword=state.keyword,
                    source=state.source,
                    max_items=int(self._summary.get("option_limit", 10)),
                ),
            ):
                yield result
            return

        scope = self._scope(event)
        item = self.selection.select(scope, number)
        if item is None:
            yield event.plain_result(
                f"序号超出范围：可选 1 ~ {len(state.items)}。可用 /冻鳗 列表 重新查看清单。"
            )
            return
        pending_action = self._take_pending_action(scope, item, user_key_from_event(event))
        await self._persist_selection(scope)

        if item.kind in (KIND_BANGUMI_CHARACTER, KIND_BANGUMI_PERSON) and item.id:
            detail_hint = f"已选择 {number}. {item.title}"
            kind = "character" if item.kind == KIND_BANGUMI_CHARACTER else "person"
            async for result in self._send_entity_profile(
                event, kind, int(item.id), note=detail_hint
            ):
                yield result
            return
        if item.kind == KIND_MOEGIRL_PAGE:
            async for result in self._send_moegirl_page(event, item.title):
                yield result
            return
        if item.id:
            detail_hint = f"已选择 {number}. {item.title}"
            pending_label = (
                to_text(pending_action.get("label")).strip()
                if isinstance(pending_action, dict)
                else ""
            )
            if pending_label:
                detail_hint += f" · 将自动继续「{pending_label}」"
            async for result in self._send_subject_detail(event, int(item.id), hint=detail_hint):
                yield result
            if pending_action is not None:
                pending_kind = to_text(pending_action.get("kind")).strip()
                if pending_kind == "compare":
                    async for result in self._continue_pending_compare_action(
                        event, pending_action
                    ):
                        yield result
                elif pending_kind == "recommend":
                    async for result in self._continue_pending_recommend_action(
                        event, pending_action
                    ):
                        yield result
                else:
                    async for result in self._continue_pending_collection_action(
                        event, pending_action
                    ):
                        yield result
            return
        yield event.plain_result(f"该条目没有可用 ID，无法查询详情：{item.title}")

    def _take_pending_action(self, scope: str, item: Any, user_key: str) -> dict[str, Any] | None:
        """取出并消费候选对应的待续操作（收藏 / 对比 / 推荐；须同一候选与操作人）。"""
        pending = self.selection.get_pending(scope)
        self.selection.clear_pending(scope)
        if not isinstance(pending, dict) or item is None or not getattr(item, "id", None):
            return None
        if pending.get("kind") not in ("collection", "compare", "recommend"):
            return None
        candidate_ids = {str(value) for value in (pending.get("candidate_ids") or [])}
        if str(item.id) not in candidate_ids:
            return None
        owner = to_text(pending.get("owner")).strip()
        if owner and owner != user_key:
            # 群聊候选共享：别人的待续操作（写收藏、对比、推荐）不替当前选择者执行
            return None
        return pending

    async def _impl_cmd_list(self, event: AstrMessageEvent):
        """重新显示上一次的候选清单"""
        event.stop_event()
        state = self._state(event)
        if state is None or not state.items:
            yield event.plain_result("还没有候选清单。请先搜索，例如  /冻鳗 搜索 命运石之门")
            return
        async for result in self._send(
            event,
            format_option_list(
                state.items,
                keyword=state.keyword,
                source=state.source,
                max_items=int(self._summary.get("option_limit", 10)),
            ),
        ):
            yield result

    async def _send_moegirl_page(
        self,
        event: AstrMessageEvent,
        title: str,
        *,
        intro_only: bool = False,
        section: str = "",
    ):
        """输出萌娘百科条目正文（图片卡片优先，含条目标题渲染与回退）。"""
        if self.moegirl is None:
            yield event.plain_result("萌娘百科查询已在插件配置中关闭。")
            return
        try:
            page = await self.moegirl.get_page_resolved(
                title, intro_only=intro_only, section=section
            )
        except Exception as exc:  # noqa: BLE001
            _log_failure("萌娘百科查询", exc)
            async for result in self._send(event, f"萌娘百科查询失败：{exc}"):
                yield result
            return

        # 信息框/资料表（extracts 接口会丢表格）：文本与卡片路径都需要这段字段。
        facts: dict = {}
        try:
            facts = await self.moegirl.get_wiki_facts(to_text(page.get("title")))
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"{LOG_PREFIX} 萌百信息框解析失败: {exc}")
        fallback = moe_fmt.format_page(
            page, section_hint=page.get("matched_section") or "", facts=facts
        )
        cover_url = to_text(page.get("image"))
        # 消歧义页/综述页常常没有配图：借用同名词条（候选）的缩略图，
        # 让卡片不至于是一块空白占位。
        if not cover_url and self.moegirl is not None and self._render_mode_for(event) != "纯文本":
            try:
                candidates = await self.moegirl.suggest_titles(to_text(page.get("title")), limit=5)
                candidates = [c for c in candidates if c and c != to_text(page.get("title"))][:3]
                if candidates:
                    image_map = await self.moegirl.fetch_title_images(candidates)
                    cover_url = next((v for v in image_map.values() if v), "")
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"{LOG_PREFIX} 萌百条目配图回退失败: {exc}")
        cover_uri = await self.renderer.image_uri(cover_url)
        card = card_data.moegirl_card(page, cover=cover_uri, facts=facts)
        async for result in self._send_card(event, "moegirl", card, fallback):
            yield result

    async def _send_list_card(
        self,
        event: AstrMessageEvent,
        *,
        kind: str,
        title: str,
        subtitle: str = "",
        rows: list[dict],
        url: str = "",
        note: str = "",
        fallback: str,
    ):
        """通用列表卡输出（剧集/角色/相关/放送/人物）。"""
        card = card_data.list_card(
            kind=kind,
            title=title,
            subtitle=subtitle,
            rows=rows,
            url=url,
            note=note,
        )
        async for result in self._send_card(event, "list", card, fallback):
            yield result

    async def _impl_cmd_search(self, event: AstrMessageEvent, keyword: GreedyStr = GreedyStr):
        """同时搜索萌娘百科与 Bangumi"""
        event.stop_event()
        text = "" if keyword is GreedyStr else to_text(keyword).strip()
        if not text:
            yield event.plain_result("用法：/冻鳗 搜索 <关键词>")
            return
        if self.moegirl is None and self.bangumi is None:
            yield event.plain_result("插件未启用任何数据源，请在配置中开启。")
            return

        # Bangumi：有多候选时走「清单 + 选择」流程
        if self.bangumi is not None:
            try:
                raw_results = await self.bangumi.search(text)
                if raw_results:
                    items = [self._bangumi_item(raw) for raw in raw_results]
                    async for result in self._send_search_result(
                        event, items, keyword=text, source="Bangumi", raw_subjects=raw_results
                    ):
                        yield result
                    return
            except Exception as exc:  # noqa: BLE001
                _log_failure("Bangumi 查询", exc)
                yield event.plain_result(f"Bangumi 查询失败：{exc}")

        # 萌百：匿名 opensearch，条目本身即可作为详情入口
        if self.moegirl is not None:
            try:
                raw_pages = await self.moegirl.search(text)
            except Exception as exc:  # noqa: BLE001
                _log_failure("萌娘百科查询", exc)
                yield event.plain_result(f"萌娘百科查询失败：{exc}")
                return
            items = [self._moegirl_item(raw) for raw in raw_pages]
            async for result in self._send_search_result(
                event,
                items,
                keyword=text,
                source="萌娘百科（标题前缀匹配）",
                cover_titles=[item.title for item in items],
            ):
                yield result
            return

        yield event.plain_result(f"没有找到与「{text}」相关的条目。")

    async def _impl_cmd_moegirl_search(
        self, event: AstrMessageEvent, keyword: GreedyStr = GreedyStr
    ):
        """搜索萌娘百科条目"""
        event.stop_event()
        text = "" if keyword is GreedyStr else to_text(keyword).strip()
        if not text:
            yield event.plain_result("用法：/冻鳗 萌娘 <关键词>")
            return
        if self.moegirl is None:
            yield event.plain_result("萌娘百科查询已在插件配置中关闭。")
            return
        try:
            results = await self.moegirl.search(text)
        except Exception as exc:  # noqa: BLE001
            _log_failure("萌娘百科查询", exc)
            yield event.plain_result(f"萌娘百科查询失败：{exc}")
            return
        items = [self._moegirl_item(raw) for raw in results]
        async for result in self._send_search_result(
            event,
            items,
            keyword=text,
            source="萌娘百科（标题前缀匹配）",
            cover_titles=[item.title for item in items],
        ):
            yield result

    async def _impl_cmd_article(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """获取萌娘百科条目正文，可加 --章节 章节名 / --简介"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        if self.moegirl is None:
            yield event.plain_result("萌娘百科查询已在插件配置中关闭。")
            return

        intro_only = False
        section = ""
        title_parts: list[str] = []
        tokens = raw.split()
        index = 0
        while index < len(tokens):
            token = tokens[index]
            # 同时接受中文与英文参数写法
            if token in ("--简介", "--intro"):
                intro_only = True
                index += 1
                continue
            if token in ("--章节", "--section") and index + 1 < len(tokens):
                section = tokens[index + 1]
                index += 2
                continue
            title_parts.append(token)
            index += 1
        title = " ".join(title_parts).strip()

        # 未给条目名：使用当前选中的条目
        if not title:
            current, hint = self._current_or_hint(event)
            if current is None:
                yield event.plain_result(
                    "用法：/冻鳗 萌百 <条目名> [--章节 名称] [--简介]\n" + hint
                )
                return
            title = current.title

        async for result in self._send_moegirl_page(
            event, title, intro_only=intro_only, section=section
        ):
            yield result

    async def _impl_cmd_bgm_search(
        self,
        event: AstrMessageEvent,
        args: GreedyStr = GreedyStr,
        default_type: str = "",
    ):
        """搜索 Bangumi 条目，支持 --类型 动画 --排序 热度

        ``default_type`` 非空时为分类指令（/冻鳗 动画 / 书籍 / 游戏 / 音乐 / 三次元），
        固定在该分类内搜索，忽略 --类型 覆盖；--排序 / --数量 仍然可用。
        """
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        if default_type:
            usage = f"用法：/冻鳗 {default_type} <关键词> [--排序 热度] [--数量 N]"
        else:
            usage = "用法：/冻鳗 番组 <关键词> [--类型 动画] [--排序 热度] [--数量 N]"
        if not raw:
            yield event.plain_result(usage)
            return
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return

        subject_type = default_type
        sort = "match"
        limit = 0
        words: list[str] = []
        tokens = raw.split()
        index = 0
        while index < len(tokens):
            token = tokens[index]
            # 同时接受中文与英文参数写法
            if token in ("--类型", "--type", "-t") and index + 1 < len(tokens):
                # 分类指令固定类型，不允许被 --类型 覆盖
                if not default_type:
                    subject_type = tokens[index + 1]
                index += 2
                continue
            if token in ("--排序", "--sort", "-s") and index + 1 < len(tokens):
                sort = tokens[index + 1]
                index += 2
                continue
            if token in ("--数量", "--limit", "-n") and index + 1 < len(tokens):
                limit = self._parse_int(tokens[index + 1])
                index += 2
                continue
            words.append(token)
            index += 1
        keyword = " ".join(words).strip()
        if not keyword:
            yield event.plain_result(usage)
            return

        try:
            results = await self.bangumi.search(
                keyword,
                subject_type=subject_type or None,
                sort=sort,
                limit=limit or None,
            )
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            yield event.plain_result(f"Bangumi 查询失败：{exc}")
            return
        items = [self._bangumi_item(raw) for raw in results]
        source = f"Bangumi · {default_type}" if default_type else "Bangumi"
        async for result in self._send_search_result(
            event, items, keyword=keyword, source=source, raw_subjects=results
        ):
            yield result

    async def _impl_cmd_subject(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看 Bangumi 条目详情；不带参数时使用上次选中的条目"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        pending: list[Any] = []
        try:
            subject_id, hint, pending = await self._resolve_subject_arg(event, raw)
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            yield event.plain_result(f"Bangumi 查询失败：{exc}")
            return
        for result in pending:
            yield result
        if subject_id is None:  # 已向用户发出候选清单
            return
        async for result in self._send_subject_detail(event, subject_id, hint=hint):
            yield result

    async def _impl_cmd_episodes(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看剧集列表；不带参数时使用上次选中的条目"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        tokens = raw.split()
        limit = 20
        parsed_limit = parse_ascii_int(tokens[-1]) if len(tokens) > 1 else None
        if parsed_limit is not None and parsed_limit >= 0:
            limit = clamp(parsed_limit, 1, 100, 20)
            tokens = tokens[:-1]
        target = " ".join(tokens).strip()
        try:
            subject_id, hint, pending = await self._resolve_subject_arg(event, target)
            for result in pending:
                yield result
            if subject_id is None:
                return
            assert self.bangumi is not None
            subject = await self.bangumi.get_subject(subject_id)
            episodes = await self.bangumi.get_episodes(subject_id, limit=limit)
            fallback = bgm_fmt.format_episodes(subject, episodes)
            if hint:
                fallback = f"{hint}\n\n{fallback}"
            rows = []
            for ep in episodes:
                no = ep.get("sort")
                left = f"第{int(no)}话" if isinstance(no, (int, float)) else "特别篇"
                rows.append(
                    {
                        "left": left,
                        "main": to_text(ep.get("name") or ep.get("name_jp")) or "（未命名）",
                        "right": to_text(ep.get("airdate")),
                    }
                )
            name = to_text(subject.get("name_cn") or subject.get("name"))
            async for result in self._send_list_card(
                event,
                kind="剧集表",
                title=f"《{name}》" if name else "剧集表",
                subtitle=f"共 {len(episodes)} 集",
                rows=rows,
                url=f"https://bgm.tv/subject/{subject_id}",
                note=hint,
                fallback=fallback,
            ):
                yield result
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    async def _impl_cmd_characters(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看角色与声优：精确作品名走 Bangumi 作品角色表；角色/人物名到萌娘百科搜索。"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        try:
            number = parse_ascii_int(raw)
            if not raw or (number is not None and number > 0):
                if self.bangumi is None:
                    yield event.plain_result(
                        "Bangumi 查询已在插件配置中关闭，无法查看作品角色表。\n"
                        "按角色/人物名搜索请直接发送 /冻鳗 角色 <名称>（萌娘百科）。"
                    )
                    return
                subject_id, hint, pending = await self._resolve_subject_arg(event, raw)
                for result in pending:
                    yield result
                if subject_id is None:
                    return
                async for result in self._send_subject_characters(event, subject_id, hint=hint):
                    yield result
                return

            limit = int(self._summary.get("option_limit", 10))
            matches: list[dict] = []
            subject_error = ""
            if self.bangumi is not None:
                # 只用于识别「完整作品名 → 作品角色表」；Bangumi 不可用时仍继续尝试萌百
                try:
                    matches = await self.bangumi.search(raw, limit=limit)
                except Exception as exc:  # noqa: BLE001
                    _log_failure("Bangumi 查询", exc)
                    subject_error = f"Bangumi 查询失败：{exc}"
            # 作品名优先匹配精确同名的作品（如「命运石之门」），保持原 /角色 <作品名> 语义
            exact_subjects = [
                item
                for item in matches
                if max(
                    bgm_fmt.entity_name_score(item.get("name_cn"), raw),
                    bgm_fmt.entity_name_score(item.get("name"), raw),
                )
                == 3
            ]
            if exact_subjects:
                subject_id, hint, pending = await self._resolve_subject_matches(
                    event,
                    raw,
                    exact_subjects,
                    hint="回复 /冻鳗 选择 <序号> 选择作品，再发送 /冻鳗 角色 查看角色与声优",
                )
                for result in pending:
                    yield result
                if subject_id is None:
                    return
                async for result in self._send_subject_characters(event, subject_id, hint=hint):
                    yield result
                return

            # 不是精确作品名：按角色/人物名到萌娘百科搜索（不再查 Bangumi 角色/人物库）
            if self.moegirl is not None:
                try:
                    moe_results = await self.moegirl.search(raw)
                except Exception as exc:  # noqa: BLE001
                    _log_failure("萌娘百科查询", exc)
                    yield event.plain_result(f"萌娘百科查询失败：{exc}")
                    return
                if moe_results:
                    hint = (
                        "回复 /冻鳗 选择 <序号> 查看萌娘百科条目；"
                        "也可用 /冻鳗 萌百 <条目名> 直接看正文"
                    )
                    async for result in self._send_moegirl_entity_results(
                        event, raw, moe_results, hint=hint
                    ):
                        yield result
                    return

            partial_subjects = [
                item
                for item in matches
                if max(
                    bgm_fmt.entity_name_score(item.get("name_cn"), raw),
                    bgm_fmt.entity_name_score(item.get("name"), raw),
                )
                >= 2
            ]
            if partial_subjects:
                subject_id, hint, pending = await self._resolve_subject_matches(
                    event,
                    raw,
                    partial_subjects,
                    hint="回复 /冻鳗 选择 <序号> 选择作品，再发送 /冻鳗 角色 查看角色与声优",
                )
                for result in pending:
                    yield result
                if subject_id is None:
                    return
                async for result in self._send_subject_characters(event, subject_id, hint=hint):
                    yield result
                return

            if subject_error:
                yield event.plain_result(
                    f"{subject_error}\n萌娘百科没有找到与「{raw}」相关的条目。\n"
                    "可稍后重试，或使用完整作品名 / 冻鳗 角色 <作品名> 查作品角色与声优。"
                )
            elif self.moegirl is None:
                yield event.plain_result(
                    f"没有找到与「{raw}」匹配的作品；萌娘百科查询已在插件配置中关闭。\n"
                    "启用萌娘百科后可按角色/人物名搜索，或用完整作品名 / 冻鳗 角色 <作品名> 查角色与声优。"
                )
            else:
                closed_note = (
                    "Bangumi 查询已关闭，无法查看作品角色表；\n" if self.bangumi is None else ""
                )
                yield event.plain_result(
                    f"萌娘百科没有找到与「{raw}」相关的条目，也没有找到匹配的作品。\n"
                    f"{closed_note}"
                    "萌娘百科匿名搜索只支持标题开头匹配，可尝试更完整的角色名或作品名；\n"
                    "查某部作品的角色与声优请用完整作品名（如 /冻鳗 角色 命运石之门），或直接使用数字 ID。"
                )
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    async def _impl_cmd_related(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看关联作品；不带参数时使用上次选中的条目"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        try:
            subject_id, hint, pending = await self._resolve_subject_arg(event, raw)
            for result in pending:
                yield result
            if subject_id is None:
                return
            assert self.bangumi is not None
            subject = await self.bangumi.get_subject(subject_id)
            related = await self.bangumi.get_related(subject_id, limit=12)
            fallback = bgm_fmt.format_related(subject, related)
            if hint:
                fallback = f"{hint}\n\n{fallback}"
            rows = [
                {
                    "left": to_text(item.get("relation")) or "关联",
                    "main": to_text(item.get("name")) or "（未知）",
                    "right": to_text(item.get("type")),
                }
                for item in related
            ]
            name = to_text(subject.get("name_cn") or subject.get("name"))
            async for result in self._send_list_card(
                event,
                kind="关联作品",
                title=f"《{name}》" if name else "关联作品",
                subtitle=f"共 {len(related)} 个关联条目",
                rows=rows,
                url=f"https://bgm.tv/subject/{subject_id}",
                note=hint,
                fallback=fallback,
            ):
                yield result
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    async def _impl_cmd_calendar(self, event: AstrMessageEvent, weekday: str = ""):
        """查看每日放送"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        try:
            days = await self.bangumi.get_calendar()
            fallback = bgm_fmt.format_calendar(days, weekday or None, max_items=18)
            target = bgm_fmt.resolve_weekday(weekday)
            rows: list[dict] = []
            total = 0
            for day in days:
                if target is not None and day.get("weekday_id") != target:
                    continue
                for item in day.get("items") or []:
                    total += 1
                    rows.append(
                        {
                            "left": to_text(day.get("weekday")),
                            "main": to_text(item.get("name")) or "（未知）",
                            "right": to_text(item.get("air_date") or item.get("rating")),
                        }
                    )
            title = "每日放送" if target is None else f"每日放送 · {to_text(weekday)}"
            async for result in self._send_list_card(
                event,
                kind="当季放送",
                title=title,
                subtitle=f"本季共 {total} 部动画在播（仅含当季）",
                rows=rows,
                url="https://bgm.tv/calendar",
                fallback=fallback,
            ):
                yield result
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    async def _impl_cmd_person(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看人物/角色资料：名称走萌娘百科搜索（如 /冻鳗 人物 角色 牧濑红莉栖），数字 ID 走 Bangumi。"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        usage = (
            "用法：/冻鳗 人物 <人物ID|名称> 或 /冻鳗 人物 角色 <角色ID|名称>\n"
            "例：/冻鳗 人物 花泽香菜 或 /冻鳗 人物 角色 牧濑红莉栖"
        )
        tokens = raw.split()
        kind = "person"
        if tokens and tokens[0].lower() in ("character", "char", "角色", "person", "人物"):
            kind = "character" if tokens[0].lower() in ("character", "char", "角色") else "person"
            tokens = tokens[1:]
        try:
            if not tokens:
                yield event.plain_result(usage)
                return
            target_id = parse_ascii_int(tokens[0])
            if target_id is not None:
                if target_id <= 0:
                    yield event.plain_result(usage)
                    return
                async for result in self._send_entity_profile(
                    event, kind, target_id, remember=True
                ):
                    yield result
                return

            name = " ".join(tokens).strip()
            if not name:
                yield event.plain_result(usage)
                return
            # 按名称查角色/人物：只搜萌娘百科，不再调用 Bangumi 角色/人物搜索
            if self.moegirl is None:
                yield event.plain_result(
                    "萌娘百科查询已在插件配置中关闭，按名称查询角色/人物需先启用萌娘百科。\n"
                    "可用数字 ID 查询 Bangumi 资料：/冻鳗 人物 <人物ID> 或 /冻鳗 人物 角色 <角色ID>。"
                )
                return
            try:
                moe_results = await self.moegirl.search(name)
            except Exception as exc:  # noqa: BLE001
                _log_failure("萌娘百科查询", exc)
                yield event.plain_result(f"萌娘百科查询失败：{exc}")
                return
            if not moe_results:
                yield event.plain_result(
                    f"萌娘百科没有找到与「{name}」相关的条目。\n"
                    "萌娘百科匿名搜索只支持标题开头匹配，可尝试更完整的条目名；\n"
                    "也可用数字 ID 查询 Bangumi 资料（/冻鳗 人物 <人物ID> 或 /冻鳗 人物 角色 <角色ID>）。"
                )
                return
            hint = (
                f"回复 /冻鳗 选择 <序号> 查看萌娘百科{'角色' if kind == 'character' else '人物'}条目；"
                "也可用 /冻鳗 萌百 <条目名> 直接看正文"
            )
            async for result in self._send_moegirl_entity_results(
                event, name, moe_results, hint=hint
            ):
                yield result
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    async def _impl_cmd_works(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看 Bangumi 人物参与作品 / 角色登场作品；支持 ID 或名称。"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        usage = (
            "用法：/冻鳗 作品 <人物ID|名称> [数量] 或 /冻鳗 作品 角色 <角色ID|名称> [数量]\n"
            "例：/冻鳗 作品 花泽香菜 5 或 /冻鳗 作品 角色 牧濑红莉栖"
        )
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        tokens = raw.split()
        kind = "person"
        if tokens and tokens[0].lower() in ("character", "char", "角色", "person", "人物"):
            kind = "character" if tokens[0].lower() in ("character", "char", "角色") else "person"
            tokens = tokens[1:]
        if not tokens:
            state = self._state(event)
            current = state.current if state is not None else None
            if (
                current is not None
                and current.id
                and current.kind in (KIND_BANGUMI_CHARACTER, KIND_BANGUMI_PERSON)
            ):
                current_kind = "character" if current.kind == KIND_BANGUMI_CHARACTER else "person"
                async for result in self._send_entity_works(
                    event, current_kind, int(current.id), limit=20
                ):
                    yield result
                return
            yield event.plain_result(usage)
            return
        try:
            target_id = parse_ascii_int(tokens[0])
            if target_id is not None:
                if target_id <= 0:
                    yield event.plain_result(usage)
                    return
                limit = 20
                parsed_limit = parse_ascii_int(tokens[1]) if len(tokens) > 1 else None
                if parsed_limit is not None and parsed_limit >= 0:
                    limit = clamp(parsed_limit, 1, 50, 20)
                async for result in self._send_entity_works(event, kind, target_id, limit=limit):
                    yield result
                return

            name_tokens = list(tokens)
            limit = 20
            parsed_limit = parse_ascii_int(name_tokens[-1]) if len(name_tokens) > 1 else None
            if parsed_limit is not None and parsed_limit >= 0:
                limit = clamp(parsed_limit, 1, 50, 20)
                name_tokens = name_tokens[:-1]
            name = " ".join(name_tokens).strip()
            if not name:
                yield event.plain_result(usage)
                return
            resolved_kind, raw_entity, note, outputs = await self._resolve_entity_name(
                event,
                kind,
                name,
                candidate_hint=("回复 /冻鳗 选择 <序号> 查看档案，再发送 /冻鳗 作品 查看作品"),
            )
            for result in outputs:
                yield result
            if outputs:
                return
            if resolved_kind is None or raw_entity is None:
                label = ENTITY_KIND_LABELS.get(kind, "人物")
                yield event.plain_result(
                    f"没有找到与「{name}」匹配的 Bangumi {label}（或其跨类型条目）。\n{usage}"
                )
                return
            effective_label = ENTITY_KIND_LABELS.get(resolved_kind, "人物")
            works_note = (
                f"{note}；已按{effective_label}名匹配" if note else f"已按{effective_label}名匹配"
            )
            async for result in self._send_entity_works(
                event,
                resolved_kind,
                int(raw_entity["id"]),
                limit=limit,
                note=works_note,
            ):
                yield result
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    async def _impl_cmd_proxy(self, event: AstrMessageEvent, url: GreedyStr = GreedyStr):
        """临时切换代理（仅管理员，留空则恢复配置值）"""
        event.stop_event()
        if not event.is_admin():
            yield event.plain_result("只有管理员可以修改代理设置。")
            return
        value = "" if url is GreedyStr else to_text(url).strip()
        network = self._cfg_group("network")
        network["proxy"] = value
        try:
            self.config.save_config()
        except Exception as exc:  # pragma: no cover
            logger.warning(f"{LOG_PREFIX} 保存配置失败: {exc}")
        self._apply_config()
        yield event.plain_result(f"代理已设置为：{self._mask_proxy(self.http.proxy) or '（直连）'}")
