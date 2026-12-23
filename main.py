"""我是冻鳗糕手（ACGN 百科查询）插件主入口。

提供两种使用方式：
1. 自然语言：向 LLM 注册 function tools（moegirl_* / bangumi_*），用户随口提问即可触发；
2. 指令：/冻鳗（/acgn）指令组，中文子指令，覆盖搜索/选择/条目/剧集/角色/相关/放送/人物。

指令查询默认返回**图片卡片**（每类数据一套专用模板），渲染不可用时自动降级为文本。
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from pathlib import Path
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star
from astrbot.core.star.filter.command import GreedyStr

from .core import bangumi as bgm_fmt
from .core import cards as card_data
from .core import moegirl as moe_fmt
from .core.bangumi import BangumiClient
from .core.http import HttpClient, HttpError
from .core.moegirl import MoegirlClient
from .core.render import CardRenderer
from .core.selection import (
    KIND_BANGUMI_SUBJECT,
    KIND_MOEGIRL_PAGE,
    SelectionItem,
    SelectionStore,
    SessionState,
    format_option_list,
)
from .core.utils import clamp, to_text
from .tools import ToolContext, build_tools

LOG_PREFIX = "[冻鳗]"

try:  # AstrBot >= 4.30 插件 Web API
    from astrbot.api.web import json_response as _json_response
except Exception:  # 旧版本没有 Web API：handler 可以直接返回 dict

    def _json_response(data: Any, status_code: int = 200) -> Any:  # type: ignore[misc]
        return data


def _log_failure(what: str, exc: BaseException) -> None:
    """在给用户返回错误提示的同时写入 AstrBot 日志。

    - ``HttpError``（超时 / 网关 / 接口错误等预期内失败）：黄色 ``warning``；
    - 其它异常（代码 bug 等未预期错误）：红色 ``error``，并附完整堆栈。
    这样管理员能在 AstrBot 控制台看到与用户聊天里一致的失败记录。
    """
    if isinstance(exc, HttpError):
        logger.warning(f"{LOG_PREFIX} {what}失败: {type(exc).__name__}: {exc}")
    else:
        logger.error(f"{LOG_PREFIX} {what}异常: {type(exc).__name__}: {exc}", exc_info=True)


PLUGIN_NAME = "astrbot_plugin_acgn_query"
PLUGIN_VERSION = "1.1.0"
PLUGIN_DISPLAY_NAME = "我是冻鳗糕手"
TEMPLATE_DIR = str(Path(__file__).resolve().parent / "templates")

HELP_TEXT = f"""🎀 我是冻鳗糕手 {PLUGIN_VERSION}
（ACGN 百科查询：萌娘百科 × Bangumi）

【指令前缀】/冻鳗（也可用 /acgn）
各子指令都有中文与英文两种写法，任选其一。

────── 第一步：搜索（可能有多个候选）──────
/冻鳗 搜索 <关键词>          同时搜萌娘百科 + Bangumi
/冻鳗 萌娘 <关键词>          只搜萌娘百科（角色设定/剧情/梗）
/冻鳗 番组 <关键词> [--类型 动画] [--排序 热度]   只搜 Bangumi（评分/集数/放送）
命中多个条目时会列出编号清单，Bangumi 候选附带封面图。

────── 第二步：选择（多候选时）──────
/冻鳗 选择 <序号>            选定清单中的第 N 个并查看详情
/冻鳗 列表                   重新显示上一次的候选清单

────── 第三步：查看详情 ──────
Bangumi（结构化数据）
/冻鳗 条目 [ID|名称]         作品详情：简介/评分/集数/角色/制作
/冻鳗 剧集 [ID|名称] [集数]  完整分集列表
/冻鳗 角色 [ID|名称]         角色与声优（CV）
/冻鳗 相关 [ID|名称]         关联作品（前作/续作/同系列）
/冻鳗 放送 [星期]            每日放送（如：星期三 / 3）
/冻鳗 人物 <人物ID>          Bangumi 人物资料
/冻鳗 人物 角色 <角色ID>     Bangumi 角色资料

萌娘百科（叙述内容）
/冻鳗 萌百 [条目名]          条目正文；可加 --章节 <名称> / --简介

────── 其他 ──────
/冻鳗 状态                   运行状态、数据源与工具注册情况
/冻鳗 偏好 [图片卡片|自动|纯文本|默认]  设置当前会话的输出形式（持久化）
/冻鳗 重载                   重新读取配置（仅管理员）
/冻鳗 指南                   显示本说明（别名 用法 / 说明书 / guide）

【输出形式】
指令查询默认渲染成**图片卡片**：详情卡（封面+评分+标签+简介+剧集+角色）、
候选卡（带缩略图）、列表卡（剧集/角色/相关/放送）。渲染服务不可用时自动改为文本。

【小技巧】
· 条目 / 剧集 / 角色 / 相关 / 萌百 不带参数时，默认使用你上次搜索或"选择"的条目；
· 同名角色很多，搜索时建议把作品名一起写上（如「贝阿朵莉切 海猫」）；
· 标题写错时插件会自动尝试全角/半角括号等变体，并返回可用候选供再次查询。

【自然语言】
直接提问即可，例如「御坂美琴是谁」「命运石之门评分多少、谁配音」，
模型会自动调用本插件的工具查询后再回答（不会凭空作答）。"""

HELP_TEXT_EN = f"""🎀 ACGN Master {PLUGIN_VERSION}
(ACGN encyclopedia: Moegirlpedia × Bangumi)

【Prefix】/冻鳗 (alias /acgn)
Subcommands accept Chinese or English aliases.

────── Step 1: Search (multiple candidates possible) ──────
/acgn search <keyword>        Search Moegirlpedia + Bangumi
/acgn moegirl <keyword>       Moegirlpedia only (character lore, plot, memes)
/acgn bgm <keyword> [--type 动画] [--sort heat]   Bangumi only (ratings, episodes, air dates)
Multiple matches show a numbered list; Bangumi candidates include cover thumbnails.

────── Step 2: Choose (when multiple) ──────
/acgn select <N>              Pick candidate N and show details
/acgn list                    Show the last candidate list again

────── Step 3: Details ──────
Bangumi (structured data)
/acgn subject [ID|name]       Subject overview: synopsis, rating, episodes, characters, staff
/acgn episodes [ID|name] [N]  Full episode list
/acgn characters [ID|name]    Characters and voice actors (CV)
/acgn related [ID|name]       Related works (prequels, sequels, same series)
/acgn calendar [weekday]      On-air schedule (e.g. 星期三 or 3)
/acgn person <personID>       Bangumi person profile
/acgn person character <id>   Bangumi character profile

Moegirlpedia (narrative content)
/acgn article [title]         Article body; add --section <name> or --intro

────── Other ──────
/acgn status                  Runtime status, data sources, registered tools
/acgn pref [mode]             Per-session output format: 图片卡片 / 自动 / 纯文本 / 默认
/acgn reload                  Reload config (admin only)
/acgn guide                   Show this guide

【Output】
Command results render as illustrated cards by default (detail / Moegirl / candidates / list).
Falls back to text automatically if rendering is unavailable.
Use `/acgn pref 纯文本` to force text for this session (persisted across reloads).

【Tips】
· Omit the argument in subject / episodes / characters / related / article to reuse the last selection.
· Include the work title when a character name is ambiguous, e.g. 「贝阿朵莉切 海猫」.
· Wrong titles fall back to bracket variants / root titles and return suggestions.

【Natural language】
Just ask, e.g. "Who is Misaka Mikoto?" or "Steins;Gate rating and cast" —
the LLM calls this plugin's tools and answers from real data."""


class AcgnQueryPlugin(Star):
    """插件主体。"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.context = context
        self.config: AstrBotConfig = config if config is not None else {}
        self._tool_names: list[str] = []

        self.http = HttpClient()
        self.bangumi: BangumiClient | None = None
        self.moegirl: MoegirlClient | None = None
        self.tool_ctx = ToolContext()
        self.selection = SelectionStore()
        self.renderer = CardRenderer(self, self.http, TEMPLATE_DIR)
        self._summary: dict[str, Any] = {}
        self._prefs: dict[str, str] = {}
        self._views_registered = False

        self._apply_config(initial=True)
        self._register_web_views()

    # ------------------------------------------------------------------ 配置
    def _cfg(self, key: str, default: Any = None) -> Any:
        try:
            value = self.config.get(key)
        except Exception:  # pragma: no cover - 配置对象异常时回退默认值
            value = None
        return default if value is None else value

    def _cfg_group(self, group: str) -> dict:
        value = self._cfg(group, {})
        return value if isinstance(value, dict) else {}

    def _apply_config(self, initial: bool = False) -> None:
        """读取配置并（重新）构建客户端与工具。"""
        network = self._cfg_group("network")
        bangumi_cfg = self._cfg_group("bangumi")
        moegirl_cfg = self._cfg_group("moegirl")
        reply_cfg = self._cfg_group("reply")

        enabled = bool(self._cfg("enable", True))

        timeout = clamp(network.get("timeout", 15), 5, 60, 15)
        max_concurrent = clamp(reply_cfg.get("max_concurrent", 4), 1, 16, 4)
        cache_ttl = clamp(reply_cfg.get("cache_ttl", 600), 0, 3600, 600)
        user_agent = to_text(network.get("user_agent")).strip()
        option_limit = clamp(reply_cfg.get("search_option_limit", 10), 1, 20, 10)
        cover_limit = clamp(reply_cfg.get("search_cover_limit", 4), 0, 10, 4)
        session_ttl = clamp(reply_cfg.get("session_ttl", 900), 60, 7200, 900)
        render_mode = to_text(reply_cfg.get("render_mode")) or "图片卡片"
        card_quality = clamp(reply_cfg.get("card_quality", 92), 40, 100, 92)
        card_show_cover = bool(reply_cfg.get("card_show_cover", True))

        if initial:
            self.http = HttpClient(
                proxy=network.get("proxy", ""),
                timeout=timeout,
                user_agent=user_agent or "AstrBot-ACGN-Query/1.0",
                max_concurrent=max_concurrent,
                cache_ttl=cache_ttl,
            )
        else:
            self.http.update_runtime(
                proxy=network.get("proxy", ""),
                timeout=timeout,
                max_concurrent=max_concurrent,
                cache_ttl=cache_ttl,
            )
            if user_agent:
                self.http.user_agent = user_agent

        bangumi_enabled = enabled and bool(bangumi_cfg.get("enable", True))
        moegirl_enabled = enabled and bool(moegirl_cfg.get("enable", True))
        show_link = bool(reply_cfg.get("show_source_link", True))

        self.bangumi = (
            BangumiClient(
                self.http,
                api_base=to_text(network.get("bangumi_api_base")) or "https://api.bgm.tv",
                fallback_api_base=to_text(network.get("bangumi_fallback_api_base")),
                access_token=to_text(bangumi_cfg.get("access_token")),
                search_limit=clamp(bangumi_cfg.get("search_limit", 5), 1, 20, 5),
                summary_max_chars=clamp(bangumi_cfg.get("summary_max_chars", 300), 80, 2000, 300),
                retry_times=clamp(bangumi_cfg.get("retry_times", 2), 0, 5, 2),
            )
            if bangumi_enabled
            else None
        )
        self.moegirl = (
            MoegirlClient(
                self.http,
                api_base=to_text(network.get("moegirl_api_base")) or "https://zh.moegirl.org.cn",
                fallback_api_base=to_text(network.get("moegirl_fallback_api_base")),
                search_limit=clamp(moegirl_cfg.get("search_limit", 5), 1, 20, 5),
                extract_max_chars=clamp(
                    moegirl_cfg.get("extract_max_chars", 1200), 200, 8000, 1200
                ),
            )
            if moegirl_enabled
            else None
        )

        self.tool_ctx = ToolContext(
            bangumi=self.bangumi,
            moegirl=self.moegirl,
            bangumi_enabled=bangumi_enabled,
            moegirl_enabled=moegirl_enabled,
            show_source_link=show_link,
        )
        if self.selection.ttl != session_ttl:
            self.selection = SelectionStore(ttl=session_ttl)
        # 渲染器复用同一个 HTTP 客户端（配图走代理下载）
        self.renderer.http = self.http
        self.renderer.quality = card_quality
        self.renderer.show_cover = card_show_cover
        self._summary = {
            "enable": enabled,
            "bangumi_enabled": bangumi_enabled,
            "moegirl_enabled": moegirl_enabled,
            "proxy": self.http.proxy or "（直连）",
            "timeout": timeout,
            "cache_ttl": cache_ttl,
            "max_concurrent": max_concurrent,
            "option_limit": option_limit,
            "cover_limit": cover_limit,
            "session_ttl": session_ttl,
            "render_mode": render_mode,
            "card_quality": card_quality,
            "card_show_cover": card_show_cover,
            "bangumi_token": bool(to_text(bangumi_cfg.get("access_token"))),
            "bangumi_fallback": bool(to_text(network.get("bangumi_fallback_api_base"))),
            "bangumi_retry": clamp(bangumi_cfg.get("retry_times", 2), 0, 5, 2),
        }
        self._register_tools()

    def _register_tools(self) -> None:
        """向 AstrBot 注册/更新 function tools。"""
        wanted = build_tools(self.tool_ctx)
        wanted_names = {tool.name for tool in wanted}
        try:
            manager = self.context.get_llm_tool_manager()
        except Exception as exc:  # pragma: no cover
            logger.error(f"{LOG_PREFIX} 获取工具管理器失败: {exc}")
            return

        # 清理本插件上一轮注册、但本轮已停用的工具
        for name in self._tool_names:
            if name in wanted_names:
                continue
            with contextlib.suppress(Exception):
                manager.remove_func(name)

        try:
            self.context.add_llm_tools(*wanted)
        except Exception as exc:  # pragma: no cover
            logger.error(f"{LOG_PREFIX} 注册 LLM 工具失败: {exc}", exc_info=True)
            return

        self._tool_names = sorted(wanted_names)
        if wanted:
            logger.info(
                f"{LOG_PREFIX} 已注册 {len(wanted)} 个 LLM 工具: {', '.join(self._tool_names)}"
            )
        else:
            logger.warning(f"{LOG_PREFIX} 没有启用任何数据源，未注册 LLM 工具")

    async def initialize(self) -> None:
        """插件加载完成后的钩子。"""
        await self._load_prefs()
        logger.info(
            f"{LOG_PREFIX} 插件已加载 {PLUGIN_VERSION}；"
            f"Bangumi={'开' if self._summary.get('bangumi_enabled') else '关'}，"
            f"萌娘百科={'开' if self._summary.get('moegirl_enabled') else '关'}，"
            f"代理={self._mask_proxy(self._summary.get('proxy'))}"
        )

    async def terminate(self) -> None:
        """插件卸载/重载时释放资源。"""
        try:
            manager = self.context.get_llm_tool_manager()
            for name in self._tool_names:
                with contextlib.suppress(Exception):
                    manager.remove_func(name)
            self._tool_names = []
        except Exception:
            pass
        await self.http.close()
        logger.info(f"{LOG_PREFIX} 插件已卸载，资源已释放")

    # ------------------------------------------------------------------ 工具方法
    def _delta_message(self) -> str:
        return (
            "插件配置已更新，正在生效。\n"
            "注意：LLM 工具列表的变更需要重载插件（或重启 AstrBot）后才会对模型生效。"
        )

    async def _send(self, event: AstrMessageEvent, text: str):
        """纯文本回复（图片卡片由 _send_card 负责）。"""
        yield event.plain_result(text)

    # ------------------------------------------------------------ 图片卡片输出
    @property
    def _render_mode(self) -> str:
        """图片卡片 / 纯文本 / 自动（先图卡，失败转文本）。"""
        return to_text(self._summary.get("render_mode")) or "图片卡片"

    # ------------------------------------------------------------ 每会话偏好（持久化）
    @staticmethod
    def _pref_key(scope: str) -> str:
        return f"pref:render_mode:{scope}"

    async def _load_prefs(self) -> None:
        """从 AstrBot 插件 KV 存储（context.storage）恢复每会话渲染偏好。"""
        storage = getattr(self.context, "storage", None)
        if storage is None:
            return
        try:
            keys = await storage.keys()
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"{LOG_PREFIX} 读取偏好失败: {exc}")
            return
        prefix = "pref:render_mode:"
        for key in keys or []:
            if not isinstance(key, str) or not key.startswith(prefix):
                continue
            try:
                value = to_text(await storage.get(key, ""))
            except Exception:  # noqa: BLE001
                continue
            if value in ("图片卡片", "自动", "纯文本"):
                self._prefs[key[len(prefix) :]] = value

    def _render_mode_for(self, event: AstrMessageEvent) -> str:
        """当前会话生效的输出形式：会话偏好优先于全局配置。"""
        try:
            scope = self._scope(event)
        except Exception:  # noqa: BLE001
            scope = ""
        override = self._prefs.get(scope)
        if override in ("图片卡片", "自动", "纯文本"):
            return override
        return self._render_mode

    async def _set_render_pref(self, event: AstrMessageEvent, mode: str) -> bool:
        """设置（或清除，mode 为空）本会话的输出偏好；返回是否已持久化。"""
        scope = self._scope(event)
        key = self._pref_key(scope)
        storage = getattr(self.context, "storage", None)
        if mode in ("", "默认"):
            self._prefs.pop(scope, None)
            if storage is None:
                return False
            try:
                await storage.delete(key)
                return True
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"{LOG_PREFIX} 清除偏好失败: {exc}")
                return False
        if mode not in ("图片卡片", "自动", "纯文本"):
            raise ValueError(f"不支持的输出形式: {mode}")
        self._prefs[scope] = mode
        if storage is None:
            return False
        try:
            await storage.set(key, mode)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"{LOG_PREFIX} 保存偏好失败: {exc}")
            return False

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
        return int(text) if text.isdigit() else 0

    # ---------------------------------------------------------- 候选与选择状态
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
            try:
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

    async def _send_search_result(
        self,
        event: AstrMessageEvent,
        items: list[SelectionItem],
        *,
        keyword: str,
        source: str,
        raw_subjects: list[dict] | None = None,
        cover_titles: list[str] | None = None,
    ):
        """输出搜索结果：命中 1 条直接给详情，多条则列出编号清单。

        - Bangumi 候选：用条目自带的封面 URL；
        - 萌百候选：用 ``cover_titles`` 批量查 pageimages 取缩略图。
        """
        option_limit = int(self._summary.get("option_limit", 10))
        cover_limit = int(self._summary.get("cover_limit", 4))

        if not items:
            yield event.plain_result(
                f"没有找到与「{keyword}」相关的条目。\n"
                "可以换个关键词，或先用更短的名称搜索（例如只写作品名的一部分）。"
            )
            return

        # 唯一命中：直接进入详情
        if len(items) == 1 and items[0].kind == KIND_BANGUMI_SUBJECT and items[0].id:
            self.selection.set_current(self._scope(event), items[0])
            async for result in self._send_subject_detail(event, int(items[0].id)):
                yield result
            return

        self.selection.remember(self._scope(event), items, source=source, keyword=keyword)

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
            hint="回复 /冻鳗 选择 <序号> 查看详情，例如 /冻鳗 选择 1",
        )
        fallback = format_option_list(items, keyword=keyword, source=source, max_items=option_limit)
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

    async def _resolve_subject_arg(
        self, event: AstrMessageEvent, arg: str
    ) -> tuple[int | None, str]:
        """把「ID 或名称」解析为条目 ID。

        - 纯数字：直接当作 ID
        - 名称：命中唯一则返回；命中多个则已向用户发出候选清单，返回 None
        - 空：使用用户当前选中的条目
        """
        if self.bangumi is None:
            raise RuntimeError("Bangumi 查询已在插件配置中关闭")

        arg = to_text(arg).strip()
        if not arg:
            current, hint = self._current_or_hint(event)
            if current is None:
                raise ValueError(hint)
            if current.kind != KIND_BANGUMI_SUBJECT or not current.id:
                raise ValueError(
                    "你选中的是萌娘百科条目，请用 /冻鳗 萌百 查看，或先搜索 Bangumi 条目。"
                )
            return int(current.id), ""

        if arg.isdigit():
            return int(arg), ""

        matches = await self.bangumi.search(arg, limit=int(self._summary.get("option_limit", 10)))
        if not matches:
            raise HttpError(f"Bangumi 上没有找到「{arg}」")
        items = [self._bangumi_item(raw) for raw in matches]
        if len(items) == 1 and items[0].id:
            self.selection.set_current(self._scope(event), items[0])
            return int(items[0].id), ""
        # 多候选：发给用户让其选择
        async for _ in self._send_search_result(
            event, items, keyword=arg, source="Bangumi", raw_subjects=matches
        ):
            pass
        return None, ""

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

    # ------------------------------------------------------------------ WebUI
    @staticmethod
    def _mask_proxy(value: Any) -> str:
        """隐藏代理 URL 中的账号密码（只保留协议/主机/端口）。"""
        text = to_text(value).strip()
        if not text or "@" not in text:
            return text
        try:
            from urllib.parse import urlsplit, urlunsplit

            parts = urlsplit(text)
            if not parts.username and not parts.password:
                return text
            host = parts.hostname or ""
            if parts.port:
                host = f"{host}:{parts.port}"
            return urlunsplit((parts.scheme, host, parts.path, "", ""))
        except Exception:  # noqa: BLE001 - 解析失败时宁可隐藏
            return "***"

    @staticmethod
    def _astrbot_version() -> str:
        """当前 AstrBot 版本（官方 get_astrbot_version，旧版没有则返回空串）。"""
        try:
            from astrbot.api.util import get_astrbot_version

            return str(get_astrbot_version())
        except Exception:  # noqa: BLE001
            return ""

    def dashboard_status(self) -> dict[str, Any]:
        """Dashboard 面板使用的状态数据（不包含任何密钥/令牌）。"""
        summary = self._summary
        return {
            "display_name": PLUGIN_DISPLAY_NAME,
            "version": PLUGIN_VERSION,
            "astrbot_version": self._astrbot_version(),
            "enabled": bool(summary.get("enable")),
            "sources": [
                {
                    "id": "bangumi",
                    "name": "Bangumi",
                    "enabled": bool(summary.get("bangumi_enabled")),
                    "detail": f"重试 {summary.get('bangumi_retry', 2)} 次"
                    + ("，备用 API 已配置" if summary.get("bangumi_fallback") else "")
                    + ("，Access Token 已配置" if summary.get("bangumi_token") else ""),
                },
                {
                    "id": "moegirl",
                    "name": "萌娘百科",
                    "enabled": bool(summary.get("moegirl_enabled")),
                    "detail": "匿名只读 · 标题前缀匹配",
                },
            ],
            "network": {
                "proxy": self._mask_proxy(summary.get("proxy")),
                "timeout": summary.get("timeout"),
                "cache_ttl": summary.get("cache_ttl"),
                "max_concurrent": summary.get("max_concurrent"),
            },
            "render": {
                "mode": summary.get("render_mode"),
                "quality": summary.get("card_quality"),
                "show_cover": bool(summary.get("card_show_cover")),
            },
            "tools": list(self._tool_names),
            "sessions": self.selection.active_count(),
            "session_ttl": summary.get("session_ttl"),
            "option_limit": summary.get("option_limit"),
            "cover_limit": summary.get("cover_limit"),
            "links": {
                "moegirl": "https://zh.moegirl.org.cn/",
                "bangumi": "https://bgm.tv/",
            },
        }

    def _register_web_views(self) -> None:
        """向 Dashboard 注册插件 Web API（旧版 AstrBot 不支持时静默跳过）。"""
        if self._views_registered:
            return
        register = getattr(self.context, "register_web_api", None)
        if not callable(register):
            return
        try:
            register(f"/{PLUGIN_NAME}/status", self.web_api_status, ["GET"], "插件状态概览")
            register(f"/{PLUGIN_NAME}/check", self.web_api_check, ["POST"], "测试数据源连通性")
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"{LOG_PREFIX} 注册插件 Web API 失败（旧版 AstrBot？）: {exc}")
            return
        self._views_registered = True

    async def web_api_status(self, **_kwargs: Any) -> Any:
        """GET status：Dashboard 面板首屏数据。"""
        return _json_response(self.dashboard_status())

    async def web_api_check(self, **_kwargs: Any) -> Any:
        """POST check：对各数据源做一次轻量搜索，返回耗时与结果。"""

        async def probe(kind: str) -> dict[str, Any]:
            started = time.perf_counter()
            ok = False
            message = ""
            try:
                if kind == "bangumi":
                    if self.bangumi is None:
                        raise RuntimeError("未启用 Bangumi 查询")
                    rows = await self.bangumi.search("命运石之门", limit=1)
                else:
                    if self.moegirl is None:
                        raise RuntimeError("未启用萌娘百科查询")
                    rows = await self.moegirl.search("御坂美琴", limit=1)
                ok = bool(rows)
                message = f"搜索成功，返回 {len(rows)} 条" if ok else "返回 0 条结果"
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:240] or type(exc).__name__
            return {
                "ok": ok,
                "ms": int((time.perf_counter() - started) * 1000),
                "message": message,
            }

        bangumi, moegirl = await asyncio.gather(probe("bangumi"), probe("moegirl"))
        return _json_response({"results": {"bangumi": bangumi, "moegirl": moegirl}})

    # ------------------------------------------------------------------ 指令
    @filter.command_group("冻鳗", alias={"acgn"})
    def acgn(self):
        """我是冻鳗糕手：ACGN 百科查询（萌娘百科 / Bangumi）"""
        pass

    # 说明：不再使用「帮助 / help」作为指令名或别名——这类通用名容易与其他插件冲突。
    @acgn.command("指南", alias={"用法", "说明书", "guide"})
    async def cmd_help(self, event: AstrMessageEvent):
        """查看插件使用指南"""
        event.stop_event()
        text = HELP_TEXT_EN if await self._locale(event) == "en-US" else HELP_TEXT
        async for result in self._send(event, text):
            yield result

    @acgn.command("状态", alias={"status"})
    async def cmd_status(self, event: AstrMessageEvent):
        """查看插件状态"""
        event.stop_event()
        text = (
            await self._build_status_text_en()
            if await self._locale(event) == "en-US"
            else await self._build_status_text()
        )
        async for result in self._send(event, text):
            yield result

    @acgn.command("偏好", alias={"偏好设置", "pref", "preference"})
    async def cmd_pref(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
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

    @filter.permission_type(filter.PermissionType.ADMIN)
    @acgn.command("重载", alias={"reload"})
    async def cmd_reload(self, event: AstrMessageEvent):
        """重新读取配置（仅管理员）"""
        event.stop_event()
        self._apply_config()
        async for result in self._send(event, self._delta_message()):
            yield result

    @acgn.command("选择", alias={"select", "选"})
    async def cmd_select(self, event: AstrMessageEvent, index: str = ""):
        """从候选清单中选择条目并查看详情，如 /冻鳗 选择 1"""
        event.stop_event()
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

        item = self.selection.select(self._scope(event), number)
        if item is None:
            yield event.plain_result(
                f"序号超出范围：可选 1 ~ {len(state.items)}。可用 /冻鳗 列表 重新查看清单。"
            )
            return

        if item.kind == KIND_MOEGIRL_PAGE:
            async for result in self._send_moegirl_page(event, item.title):
                yield result
            return
        if item.id:
            async for result in self._send_subject_detail(
                event, int(item.id), hint=f"已选择 {number}. {item.title}"
            ):
                yield result
            return
        yield event.plain_result(f"该条目没有可用 ID，无法查询详情：{item.title}")

    @acgn.command("列表", alias={"list"})
    async def cmd_list(self, event: AstrMessageEvent):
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

        fallback = moe_fmt.format_page(page, section_hint=page.get("matched_section") or "")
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
        # 信息框/资料表（extracts 接口会丢表格）：只在要渲染卡片时抓页面 HTML 解析；
        # 失败不影响正文（facts 为空时卡片退化为旧版样式）。
        facts: dict = {}
        if self._render_mode_for(event) != "纯文本":
            try:
                facts = await self.moegirl.get_wiki_facts(to_text(page.get("title")))
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"{LOG_PREFIX} 萌百信息框解析失败: {exc}")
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

    @acgn.command("搜索", alias={"search"})
    async def cmd_search(self, event: AstrMessageEvent, keyword: GreedyStr = GreedyStr):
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

    @acgn.command("萌娘", alias={"moegirl", "萌百搜索"})
    async def cmd_moegirl_search(self, event: AstrMessageEvent, keyword: GreedyStr = GreedyStr):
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

    @acgn.command("萌百", alias={"article", "条目正文"})
    async def cmd_article(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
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

    @acgn.command("番组", alias={"bgm", "bangumi"})
    async def cmd_bgm_search(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """搜索 Bangumi 条目，支持 --类型 动画 --排序 热度"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        if not raw:
            yield event.plain_result("用法：/冻鳗 番组 <关键词> [--类型 动画] [--排序 热度]")
            return
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return

        subject_type = ""
        sort = "match"
        limit = 0
        words: list[str] = []
        tokens = raw.split()
        index = 0
        while index < len(tokens):
            token = tokens[index]
            # 同时接受中文与英文参数写法
            if token in ("--类型", "--type", "-t") and index + 1 < len(tokens):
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
            yield event.plain_result("用法：/冻鳗 番组 <关键词> [--类型 动画] [--排序 热度]")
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
        async for result in self._send_search_result(
            event, items, keyword=keyword, source="Bangumi", raw_subjects=results
        ):
            yield result

    @acgn.command("条目", alias={"subject"})
    async def cmd_subject(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看 Bangumi 条目详情；不带参数时使用上次选中的条目"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        try:
            subject_id, hint = await self._resolve_subject_arg(event, raw)
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            yield event.plain_result(f"Bangumi 查询失败：{exc}")
            return
        if subject_id is None:  # 已向用户发出候选清单
            return
        async for result in self._send_subject_detail(event, subject_id, hint=hint):
            yield result

    @acgn.command("剧集", alias={"episodes", "分集"})
    async def cmd_episodes(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看剧集列表；不带参数时使用上次选中的条目"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        tokens = raw.split()
        limit = 20
        if len(tokens) > 1 and tokens[-1].isdigit():
            limit = clamp(tokens[-1], 1, 100, 20)
            tokens = tokens[:-1]
        target = " ".join(tokens).strip()
        try:
            subject_id, hint = await self._resolve_subject_arg(event, target)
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

    @acgn.command("角色", alias={"characters", "角色声优"})
    async def cmd_characters(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看角色与声优；不带参数时使用上次选中的条目"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        try:
            subject_id, hint = await self._resolve_subject_arg(event, raw)
            if subject_id is None:
                return
            assert self.bangumi is not None
            subject = await self.bangumi.get_subject(subject_id)
            characters = await self.bangumi.get_characters(subject_id, limit=15)
            fallback = bgm_fmt.format_characters(subject, characters)
            if hint:
                fallback = f"{hint}\n\n{fallback}"
            rows = [
                {
                    "left": to_text(ch.get("relation")) or "角色",
                    "main": to_text(ch.get("name")) or "（未知）",
                    "right": ("CV " + "、".join(ch.get("actors") or []))
                    if ch.get("actors")
                    else "",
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
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    @acgn.command("相关", alias={"related", "关联"})
    async def cmd_related(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看关联作品；不带参数时使用上次选中的条目"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        try:
            subject_id, hint = await self._resolve_subject_arg(event, raw)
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

    @acgn.command("放送", alias={"calendar", "新番"})
    async def cmd_calendar(self, event: AstrMessageEvent, weekday: str = ""):
        """查看每日放送"""
        event.stop_event()
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        try:
            days = await self.bangumi.get_calendar()
            fallback = bgm_fmt.format_calendar(days, weekday or None)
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

    @acgn.command("人物", alias={"person"})
    async def cmd_person(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看 Bangumi 人物/角色资料，如 /冻鳗 人物 26106 或 /冻鳗 人物 角色 1"""
        event.stop_event()
        raw = "" if args is GreedyStr else to_text(args).strip()
        if not raw:
            yield event.plain_result("用法：/冻鳗 人物 <人物ID> 或 /冻鳗 人物 角色 <角色ID>")
            return
        if self.bangumi is None:
            yield event.plain_result("Bangumi 查询已在插件配置中关闭。")
            return
        tokens = raw.split()
        kind = "person"
        if tokens and tokens[0].lower() in ("character", "char", "角色", "person", "人物"):
            kind = "character" if tokens[0].lower() in ("character", "char", "角色") else "person"
            tokens = tokens[1:]
        if not tokens or not tokens[0].isdigit():
            yield event.plain_result("用法：/冻鳗 人物 <人物ID> 或 /冻鳗 人物 角色 <角色ID>")
            return
        try:
            target_id = int(tokens[0])
            is_character = kind == "character"
            if is_character:
                data = await self.bangumi.get_character(target_id)
                fallback = bgm_fmt.format_character_detail(data)
            else:
                data = await self.bangumi.get_person(target_id)
                fallback = bgm_fmt.format_person_detail(data)
            rows = []
            if data.get("gender"):
                rows.append({"left": "性别", "main": to_text(data["gender"]), "right": ""})
            if data.get("birthday"):
                rows.append({"left": "生日", "main": to_text(data["birthday"]), "right": ""})
            if data.get("career"):
                rows.append({"left": "职业", "main": to_text(data["career"]), "right": ""})
            if data.get("summary"):
                rows.append({"left": "简介", "main": to_text(data["summary"]), "right": ""})
            async for result in self._send_list_card(
                event,
                kind="角色档案" if is_character else "人物档案",
                title=to_text(data.get("name")) or "（未知）",
                subtitle=f"Bangumi ID {target_id}",
                rows=rows,
                url=to_text(data.get("url")),
                fallback=fallback,
            ):
                yield result
        except Exception as exc:  # noqa: BLE001
            _log_failure("Bangumi 查询", exc)
            async for result in self._send(event, f"Bangumi 查询失败：{exc}"):
                yield result

    @acgn.command("代理", alias={"proxy"})
    async def cmd_proxy(self, event: AstrMessageEvent, url: GreedyStr = GreedyStr):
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
        yield event.plain_result(f"代理已设置为：{self.http.proxy or '（直连）'}")


__all__ = ["AcgnQueryPlugin", "HELP_TEXT", "PLUGIN_VERSION"]
