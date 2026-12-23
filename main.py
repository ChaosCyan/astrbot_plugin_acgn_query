"""我是冻鳗糕手（ACGN 百科查询）插件主入口。

提供两种使用方式：
1. 自然语言：向 LLM 注册 function tools（moegirl_* / bangumi_*），用户随口提问即可触发；
2. 指令：/冻鳗（/acgn）指令组，覆盖搜索/选择/条目/作品/人物/萌百等。

结构说明：
- 本文件保留插件生命周期、配置与 ``@acgn.command`` **注册壳**（AstrBot 按模块路径绑定 handler）；
- 指令实现体在 ``commands.py``，偏好持久化在 ``prefs.py``，Dashboard Web API 在 ``webui.py``。
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star
from astrbot.core.star.filter.command import GreedyStr

from .commands import CommandsMixin
from .constants import (  # noqa: F401 - 兼容 main.PLUGIN_* / HELP_TEXT 导出
    LOG_PREFIX,
    PLUGIN_DISPLAY_NAME,
    PLUGIN_NAME,
    PLUGIN_VERSION,
)
from .core.bangumi import BangumiClient
from .core.http import HttpClient, HttpError  # noqa: F401 - 测试/外部兼容导出
from .core.logging_utils import log_failure
from .core.moegirl import MoegirlClient
from .core.render import CardRenderer
from .core.selection import SelectionStore
from .core.utils import clamp, to_text
from .prefs import PrefsMixin
from .texts import HELP_TEXT, HELP_TEXT_EN  # noqa: F401 - main.HELP_TEXT 兼容导出
from .tools import ToolContext, build_tools
from .webui import WebUIMixin

_log_failure = log_failure  # 兼容测试/旧引用
TEMPLATE_DIR = str(Path(__file__).resolve().parent / "templates")


class AcgnQueryPlugin(CommandsMixin, PrefsMixin, WebUIMixin, Star):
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
                facts_ttl=cache_ttl,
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
        # 只更新 TTL，保留内存里的候选状态（避免热重载清空用户选择）
        self.selection.ttl = session_ttl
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
        await self._restore_selection()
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

    @filter.command_group("冻鳗", alias={"acgn"})
    def acgn(self):
        """我是冻鳗糕手：ACGN 百科查询（萌娘百科 / Bangumi）"""
        pass

    @acgn.command("指南", alias={"用法", "说明书", "guide"})
    async def cmd_help(self, event: AstrMessageEvent):
        """查看插件使用指南"""
        async for result in self._impl_cmd_help(event):
            yield result

    @acgn.command("状态", alias={"status"})
    async def cmd_status(self, event: AstrMessageEvent):
        """查看插件状态"""
        async for result in self._impl_cmd_status(event):
            yield result

    @acgn.command("偏好", alias={"偏好设置", "pref", "preference"})
    async def cmd_pref(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看/设置当前会话的输出形式偏好（用 context.storage 持久化）"""
        async for result in self._impl_cmd_pref(event, args):
            yield result

    @filter.permission_type(filter.PermissionType.ADMIN)
    @acgn.command("重载", alias={"reload"})
    async def cmd_reload(self, event: AstrMessageEvent):
        """重新读取配置（仅管理员）"""
        async for result in self._impl_cmd_reload(event):
            yield result

    @acgn.command("选择", alias={"select", "选"})
    async def cmd_select(self, event: AstrMessageEvent, index: str = ""):
        """从候选清单中选择条目并查看详情，如 /冻鳗 选择 1"""
        async for result in self._impl_cmd_select(event, index):
            yield result

    @acgn.command("列表", alias={"list"})
    async def cmd_list(self, event: AstrMessageEvent):
        """重新显示上一次的候选清单"""
        async for result in self._impl_cmd_list(event):
            yield result

    @acgn.command("搜索", alias={"search"})
    async def cmd_search(self, event: AstrMessageEvent, keyword: GreedyStr = GreedyStr):
        """同时搜索萌娘百科与 Bangumi"""
        async for result in self._impl_cmd_search(event, keyword):
            yield result

    @acgn.command("萌娘", alias={"moegirl", "萌百搜索"})
    async def cmd_moegirl_search(self, event: AstrMessageEvent, keyword: GreedyStr = GreedyStr):
        """搜索萌娘百科条目"""
        async for result in self._impl_cmd_moegirl_search(event, keyword):
            yield result

    @acgn.command("萌百", alias={"article", "条目正文"})
    async def cmd_article(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """获取萌娘百科条目正文，可加 --章节 章节名 / --简介"""
        async for result in self._impl_cmd_article(event, args):
            yield result

    @acgn.command("番组", alias={"bgm", "bangumi"})
    async def cmd_bgm_search(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """搜索 Bangumi 条目，支持 --类型 动画 --排序 热度"""
        async for result in self._impl_cmd_bgm_search(event, args):
            yield result

    @acgn.command("动画", alias={"anime"})
    async def cmd_anime(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """在 Bangumi 动画分类中搜索（支持 --排序 / --数量）"""
        async for result in self._impl_cmd_bgm_search(event, args, "动画"):
            yield result

    @acgn.command("书籍", alias={"book", "books"})
    async def cmd_book(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """在 Bangumi 书籍分类中搜索（支持 --排序 / --数量）"""
        async for result in self._impl_cmd_bgm_search(event, args, "书籍"):
            yield result

    @acgn.command("游戏", alias={"game", "games"})
    async def cmd_game(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """在 Bangumi 游戏分类中搜索（支持 --排序 / --数量）"""
        async for result in self._impl_cmd_bgm_search(event, args, "游戏"):
            yield result

    @acgn.command("音乐", alias={"music"})
    async def cmd_music(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """在 Bangumi 音乐分类中搜索（支持 --排序 / --数量）"""
        async for result in self._impl_cmd_bgm_search(event, args, "音乐"):
            yield result

    @acgn.command("三次元", alias={"real", "真人"})
    async def cmd_real(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """在 Bangumi 三次元（真人剧）分类中搜索（支持 --排序 / --数量）"""
        async for result in self._impl_cmd_bgm_search(event, args, "三次元"):
            yield result

    @acgn.command("条目", alias={"subject"})
    async def cmd_subject(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看 Bangumi 条目详情；不带参数时使用上次选中的条目"""
        async for result in self._impl_cmd_subject(event, args):
            yield result

    @acgn.command("剧集", alias={"episodes", "分集"})
    async def cmd_episodes(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看剧集列表；不带参数时使用上次选中的条目"""
        async for result in self._impl_cmd_episodes(event, args):
            yield result

    @acgn.command("角色", alias={"characters", "角色声优"})
    async def cmd_characters(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看角色与声优；不带参数时使用上次选中的条目"""
        async for result in self._impl_cmd_characters(event, args):
            yield result

    @acgn.command("相关", alias={"related", "关联"})
    async def cmd_related(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看关联作品；不带参数时使用上次选中的条目"""
        async for result in self._impl_cmd_related(event, args):
            yield result

    @acgn.command("放送", alias={"calendar", "新番"})
    async def cmd_calendar(self, event: AstrMessageEvent, weekday: str = ""):
        """查看每日放送"""
        async for result in self._impl_cmd_calendar(event, weekday):
            yield result

    @acgn.command("人物", alias={"person"})
    async def cmd_person(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看 Bangumi 人物/角色资料，如 /冻鳗 人物 26106 或 /冻鳗 人物 角色 1"""
        async for result in self._impl_cmd_person(event, args):
            yield result

    @acgn.command("作品", alias={"参与作品", "登场作品", "works", "appearances"})
    async def cmd_works(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看 Bangumi 人物参与作品 / 角色登场作品，如 /冻鳗 作品 200 或 /冻鳗 作品 角色 12392"""
        async for result in self._impl_cmd_works(event, args):
            yield result

    @acgn.command("代理", alias={"proxy"})
    async def cmd_proxy(self, event: AstrMessageEvent, url: GreedyStr = GreedyStr):
        """临时切换代理（仅管理员，留空则恢复配置值）"""
        async for result in self._impl_cmd_proxy(event, url):
            yield result
