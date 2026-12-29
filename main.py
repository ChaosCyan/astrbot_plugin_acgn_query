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
from .core.anilist import AniListClient
from .core.bangumi import BangumiClient
from .core.http import HttpClient, HttpError  # noqa: F401 - 测试/外部兼容导出
from .core.logging_utils import log_failure
from .core.moegirl import MoegirlClient
from .core.render import CardRenderer
from .core.selection import SelectionStore
from .core.shelf import UserDataStore
from .core.storage import resolve_storage
from .core.tracemoe import TraceMoeClient
from .core.utils import clamp, to_text
from .features import FeatureCommandsMixin
from .prefs import PrefsMixin
from .texts import HELP_TEXT, HELP_TEXT_EN  # noqa: F401 - main.HELP_TEXT 兼容导出
from .tools import ToolContext, build_tools
from .webui import WebUIMixin

_log_failure = log_failure  # 兼容测试/旧引用
TEMPLATE_DIR = str(Path(__file__).resolve().parent / "templates")


class _BareCommandOnly:
    """只匹配裸 `/冻鳗` / `/acgn` 与指南入口主名 `/冻鳗指南`，避免与子指令重复触发。"""

    def __init__(self, raise_error: bool = True) -> None:
        self.raise_error = raise_error

    def filter(self, event: AstrMessageEvent, cfg: Any) -> bool:
        getter = getattr(event, "get_message_str", None)
        text = getter() if callable(getter) else getattr(event, "message_str", "")
        return str(text or "").strip() in ("冻鳗", "acgn", "冻鳗指南")


class AcgnQueryPlugin(CommandsMixin, FeatureCommandsMixin, PrefsMixin, WebUIMixin, Star):
    """插件主体。"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.context = context
        self.config: AstrBotConfig = config if config is not None else {}
        self._tool_names: list[str] = []

        self.http = HttpClient()
        self.bangumi: BangumiClient | None = None
        self.moegirl: MoegirlClient | None = None
        self.anilist: AniListClient | None = None
        self.tracemoe: TraceMoeClient | None = None
        # 兼容 AstrBot 4.30.5：context 没有 storage，使用 Star 的 KV 方法（见 core/storage.py）
        self.storage = resolve_storage(self, context)
        self.userdata = UserDataStore(self.storage)
        self.tool_ctx = ToolContext()
        self.selection = SelectionStore()
        self.renderer = CardRenderer(self, self.http, TEMPLATE_DIR)
        self._summary: dict[str, Any] = {}
        self._prefs: dict[str, str] = {}
        self._views_registered = False
        self._terminated = False
        self._quiz_states: dict[str, dict[str, Any]] = {}
        self._digest_task: Any = None
        self._closing: Any = None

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

    @staticmethod
    def _normalize_hhmm(value: Any, default: str = "08:30") -> str:
        """把 8:5 / 08：30 / 08:30 规范为 HH:MM；非法则返回 default。"""
        text = to_text(value).strip().replace("：", ":")
        parts = text.split(":")
        if len(parts) != 2:
            return default
        try:
            hour, minute = int(parts[0]), int(parts[1])
        except ValueError:
            return default
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return default
        return f"{hour:02d}:{minute:02d}"

    def _apply_config(self, initial: bool = False) -> None:
        """读取配置并（重新）构建客户端与工具。"""
        network = self._cfg_group("network")
        bangumi_cfg = self._cfg_group("bangumi")
        moegirl_cfg = self._cfg_group("moegirl")
        anilist_cfg = self._cfg_group("anilist")
        trace_cfg = self._cfg_group("trace_moe")
        subscribe_cfg = self._cfg_group("subscriptions")
        reply_cfg = self._cfg_group("reply")

        enabled = bool(self._cfg("enable", True))

        timeout = clamp(network.get("timeout", 15), 5, 60, 15)
        max_concurrent = clamp(reply_cfg.get("max_concurrent", 4), 1, 16, 4)
        cache_ttl = clamp(reply_cfg.get("cache_ttl", 600), 0, 3600, 600)
        user_agent = to_text(network.get("user_agent")).strip()
        option_limit = clamp(reply_cfg.get("search_option_limit", 10), 1, 20, 10)
        cover_limit = clamp(reply_cfg.get("search_cover_limit", 10), 0, 20, 10)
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
                user_agent=user_agent,
                max_concurrent=max_concurrent,
                cache_ttl=cache_ttl,
            )

        bangumi_enabled = enabled and bool(bangumi_cfg.get("enable", True))
        moegirl_enabled = enabled and bool(moegirl_cfg.get("enable", True))
        anilist_enabled = enabled and bool(anilist_cfg.get("enable", True))
        trace_enabled = enabled and bool(trace_cfg.get("enable", True))
        subscriptions_enabled = enabled and bool(subscribe_cfg.get("enable", True))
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

        self.anilist = AniListClient(self.http) if anilist_enabled else None
        self.tracemoe = TraceMoeClient(self.http) if trace_enabled else None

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
            "anilist_enabled": anilist_enabled,
            "trace_moe_enabled": trace_enabled,
            "subscriptions_enabled": subscriptions_enabled,
            "digest_time": self._normalize_hhmm(
                subscribe_cfg.get("default_time", "08:30"), "08:30"
            ),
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
            "bangumi_accounts": int(self._summary.get("bangumi_accounts") or 0),
            "shelf_entries": int(self._summary.get("shelf_entries") or 0),
            "subscription_count": int(self._summary.get("subscription_count") or 0),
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

    async def _migrate_legacy_cover_limit(self) -> None:
        """v1.4.9：旧默认 4 张封面会让 10 条候选后 6 条空白，一次性升级为 10 张。

        使用插件存储里的迁移标记保证只执行一次；之后用户仍可手动调回较小值。
        """
        storage = getattr(self, "storage", None)
        marker = "migration:v1.4.9:cover_limit_10"
        try:
            if storage is not None and await storage.get(marker, None):
                return
            reply = self._cfg_group("reply")
            raw = reply.get("search_cover_limit")
            try:
                current = int(raw) if raw is not None else None
            except (TypeError, ValueError):
                current = None
            if current == 4 and isinstance(self.config, dict):
                reply["search_cover_limit"] = 10
                saver = getattr(self.config, "save_config", None)
                if callable(saver):
                    saver()
                self._apply_config()
                logger.info(f"{LOG_PREFIX} 旧版候选封面默认 4 张已自动升级为 10 张")
            if storage is not None:
                await storage.set(marker, True)
        except Exception as exc:  # noqa: BLE001 - 迁移失败不能阻断启动
            logger.debug(f"{LOG_PREFIX} 候选封面默认值迁移跳过: {exc}")

    async def initialize(self) -> None:
        """插件加载完成后的钩子。"""
        await self._migrate_legacy_cover_limit()
        await self._load_prefs()
        await self._restore_selection()
        try:
            from .core.digest import SubscriptionStore, migrate_subscription_scopes

            store = SubscriptionStore(
                getattr(self, "storage", None) or getattr(self.context, "storage", None)
            )
            changed = await migrate_subscription_scopes(store)
            if changed:
                logger.info(f"{LOG_PREFIX} 订阅 scope 已迁移/合并（{changed} 项变更）")
        except Exception as exc:  # noqa: BLE001 - 迁移失败不能阻断启动
            logger.debug(f"{LOG_PREFIX} 订阅 scope 迁移跳过: {exc}")
        await self._refresh_feature_counts()
        self._start_digest_scheduler()
        logger.info(
            f"{LOG_PREFIX} 插件已加载 {PLUGIN_VERSION}；"
            f"Bangumi={'开' if self._summary.get('bangumi_enabled') else '关'}，"
            f"萌娘百科={'开' if self._summary.get('moegirl_enabled') else '关'}，"
            f"AniList={'开' if self._summary.get('anilist_enabled') else '关'}，"
            f"trace.moe={'开' if self._summary.get('trace_moe_enabled') else '关'}，"
            f"代理={self._mask_proxy(self._summary.get('proxy'))}"
        )

    async def terminate(self) -> None:
        """插件卸载/重载时释放资源。"""
        self._terminated = True
        with contextlib.suppress(Exception):
            self._unregister_web_views()
        await self._stop_digest_scheduler()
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

    # 主名避开指令组 `冻鳗`，防止被 AstrBot 指令管理页当成同名冲突；
    # 裸 `/冻鳗`、`/acgn` 仍由别名 + 精确过滤器处理。
    # 处理函数必须换新名字：AstrBot 按「模块名_函数名」持久化指令配置，
    # 旧函数名 cmd_root_help 保存的 resolved_command 可能是「冻鳗」，会覆盖新主名。
    @filter.command("冻鳗指南", alias={"冻鳗", "acgn"})
    @filter.custom_filter(_BareCommandOnly)
    async def cmd_guide_entry(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """查看插件使用指南（图片）"""
        if args is not GreedyStr and to_text(args).strip():
            return
        async for result in self._impl_cmd_help(event):
            yield result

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

    # ---------------------------------------------------------- v1.4 扩展指令
    @acgn.command("对比", alias={"compare", "评分对比"})
    async def cmd_compare(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """多站评分对比（Bangumi × AniList）"""
        async for result in self._impl_cmd_compare(event, args):
            yield result

    @acgn.command("本季", alias={"season", "新番表", "本季新番"})
    async def cmd_season(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """AniList 本季新番（按热度；可加数量，如 /冻鳗 本季 15）"""
        async for result in self._impl_cmd_season(event, args):
            yield result

    @acgn.command("推荐", alias={"recommend", "相似推荐"})
    async def cmd_recommend(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """基于 AniList 的相似作品推荐"""
        async for result in self._impl_cmd_recommend(event, args):
            yield result

    @acgn.command("随机", alias={"random", "盲盒"})
    async def cmd_random(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """随机盲盒：从 Bangumi 高分池抽一部作品"""
        async for result in self._impl_cmd_random(event, args):
            yield result

    @acgn.command("以图搜番", alias={"sauce", "搜图", "image"})
    async def cmd_image_search(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """上传/引用截图识别动画作品 / 集数 / 时间点（trace.moe；支持同条消息或引用图片）"""
        async for result in self._impl_cmd_image_search(event, args):
            yield result

    @acgn.command("登录", alias={"login"})
    async def cmd_login(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """登录 Bangumi 账号（私聊提交个人令牌）"""
        async for result in self._impl_cmd_login(event, args):
            yield result

    @acgn.command("账号", alias={"account"})
    async def cmd_account(self, event: AstrMessageEvent):
        """查看当前用户的 Bangumi 登录状态"""
        async for result in self._impl_cmd_account(event):
            yield result

    @acgn.command("登出", alias={"logout"})
    async def cmd_logout(self, event: AstrMessageEvent):
        """退出当前用户的 Bangumi 登录"""
        async for result in self._impl_cmd_logout(event):
            yield result

    @acgn.command("同步", alias={"sync", "刷新", "refresh"})
    async def cmd_sync(self, event: AstrMessageEvent):
        """从 Bangumi 重新拉取全部收藏（远端为准，单向刷新）"""
        async for result in self._impl_cmd_sync(event):
            yield result

    @acgn.command("想看", alias={"wish"})
    async def cmd_want(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """直接在 Bangumi 上把条目标记为「想看」"""
        async for result in self._impl_cmd_shelf_status(event, args, 1):
            yield result

    @acgn.command("在看", alias={"doing"})
    async def cmd_watching(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """直接在 Bangumi 上把条目标记为「在看」"""
        async for result in self._impl_cmd_shelf_status(event, args, 3):
            yield result

    @acgn.command("看过", alias={"done", "completed"})
    async def cmd_watched(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """直接在 Bangumi 上把条目标记为「看过」"""
        async for result in self._impl_cmd_shelf_status(event, args, 2):
            yield result

    @acgn.command("搁置", alias={"onhold", "on_hold"})
    async def cmd_onhold(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """直接在 Bangumi 上把条目标记为「搁置」"""
        async for result in self._impl_cmd_shelf_status(event, args, 4):
            yield result

    @acgn.command("抛弃", alias={"dropped", "drop"})
    async def cmd_dropped(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """直接在 Bangumi 上把条目标记为「抛弃」"""
        async for result in self._impl_cmd_shelf_status(event, args, 5):
            yield result

    @acgn.command("评分", alias={"rate"})
    async def cmd_rate(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """给条目评分：/冻鳗 评分 9 或 /冻鳗 评分 <ID|名称> 9"""
        async for result in self._impl_cmd_rate(event, args):
            yield result

    @acgn.command("短评", alias={"comment"})
    async def cmd_comment(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """写短评：/冻鳗 短评 <文本> 或 /冻鳗 短评 <ID> <文本>"""
        async for result in self._impl_cmd_comment(event, args):
            yield result

    @acgn.command("进度", alias={"progress"})
    async def cmd_progress(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """更新观看进度：/冻鳗 进度 12 或 /冻鳗 进度 <ID|名称> 12"""
        async for result in self._impl_cmd_progress(event, args):
            yield result

    @acgn.command("书架", alias={"shelf", "我的追番", "收藏"})
    async def cmd_shelf(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """实时从 Bangumi 拉取后查看个人书架（可筛选：想看/在看/看过/搁置/抛弃）"""
        async for result in self._impl_cmd_shelf(event, args):
            yield result

    @acgn.command("统计", alias={"stats"})
    async def cmd_stats(self, event: AstrMessageEvent):
        """把 Bangumi 个人资料 + 收藏统计渲染成个人主页图片（实时拉取）"""
        async for result in self._impl_cmd_stats(event):
            yield result

    @acgn.command("我的", alias={"资料", "个人", "profile", "me", "名片"})
    async def cmd_profile(self, event: AstrMessageEvent):
        """生成 Bangumi 个人主页图片（资料 + 收藏统计；实时拉取）"""
        async for result in self._impl_cmd_profile(event):
            yield result

    @acgn.command("订阅", alias={"subscribe"})
    async def cmd_subscribe(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """逐会话配置每日新番推送：/冻鳗 订阅 开启 [HH:MM]｜HH:MM｜关闭"""
        async for result in self._impl_cmd_subscribe(event, args):
            yield result

    @acgn.command("今日新番", alias={"today", "今日", "今日番剧"})
    async def cmd_today(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """手动立即查看/推送今日新番（名称 + 封面，一张图）"""
        async for result in self._impl_cmd_today(event, args):
            yield result

    @acgn.command("猜番", alias={"猜", "quiz"})
    async def cmd_quiz(self, event: AstrMessageEvent, args: GreedyStr = GreedyStr):
        """像素猜番：/冻鳗 猜番 开局，/冻鳗 猜 A-D 或 猜A-D 作答，/冻鳗 猜 提示/跳过/排行/规则/结束"""
        async for result in self._impl_cmd_quiz(event, args):
            yield result

    @acgn.command("猜A", alias={"猜a", "猜番A", "猜番a"})
    async def cmd_guess_a(self, event: AstrMessageEvent):
        """猜番作答 A（无需空格：/冻鳗 猜A、/冻鳗 猜番A）"""
        async for result in self._impl_cmd_quiz(event, "A"):
            yield result

    @acgn.command("猜B", alias={"猜b", "猜番B", "猜番b"})
    async def cmd_guess_b(self, event: AstrMessageEvent):
        """猜番作答 B（无需空格：/冻鳗 猜B、/冻鳗 猜番B）"""
        async for result in self._impl_cmd_quiz(event, "B"):
            yield result

    @acgn.command("猜C", alias={"猜c", "猜番C", "猜番c"})
    async def cmd_guess_c(self, event: AstrMessageEvent):
        """猜番作答 C（无需空格：/冻鳗 猜C、/冻鳗 猜番C）"""
        async for result in self._impl_cmd_quiz(event, "C"):
            yield result

    @acgn.command("猜D", alias={"猜d", "猜番D", "猜番d"})
    async def cmd_guess_d(self, event: AstrMessageEvent):
        """猜番作答 D（无需空格：/冻鳗 猜D、/冻鳗 猜番D）"""
        async for result in self._impl_cmd_quiz(event, "D"):
            yield result


# 裸 `/冻鳗` 由 cmd_guide_entry 输出图文指南：让指令组根过滤器不再抛「参数不足」帮助错误，
# 子指令仍由各自的 CommandFilter 匹配；仅在真实 AstrBot（存在 parent_group）时生效。
_acgn_commandable = getattr(AcgnQueryPlugin, "acgn", None)
_acgn_group_filter = getattr(_acgn_commandable, "parent_group", None)
if _acgn_group_filter is not None and hasattr(_acgn_group_filter, "equals"):
    _acgn_group_filter.equals = lambda _message_str: False
