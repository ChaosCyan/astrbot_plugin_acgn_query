"""注册给 LLM 的函数工具（自然语言查询入口）。

设计说明
--------
AstrBot 的 ``FunctionTool`` 是 **pydantic dataclass**，在其子类上携带运行时
依赖容易出现字段/方法语义冲突。因此这里采用官方推荐的 ``handler`` 闭包方式：

* 直接用普通 ``FunctionTool(...)`` 构造，不继承；
* 依赖通过 ``functools.partial`` 绑定进 handler，运行时零副作用；
* 每个 handler 都是 ``async def (event, **kwargs) -> str``。

工具描述的原则（对应"模型不主动查资料"的问题）
------------------------------------------------
描述里必须显式写明**何时必须调用**、**两个站点各自擅长什么**、以及
**不要依赖自身记忆**。模型选择工具主要依据 ``description``，因此这些约束
都写进描述而不是只放在 README 里。

站点分工（来自实测的接口能力差异）：
  Bangumi   —— 结构化元数据：评分/排名/收藏数、首播与放送日、集数、平台、
              角色与声优(CV)、制作人员、关联作品(前作/续作)、每日放送表、人物/角色档案。
  Moegirl   —— 叙述性内容：角色设定与经历、剧情梗概、名台词、梗与用语、
              作品世界观、声优/Staff 的人物经历、跨作品同名角色消歧。
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent
from pydantic.dataclasses import dataclass as pydantic_dataclass

try:  # AstrBot >= 4.30 官方公开 API
    from astrbot.api import FunctionTool
except ImportError:  # 兼容 v4.30.0 之前的旧布局
    from astrbot.core.agent.tool import FunctionTool

from ..core import bangumi as bgm_fmt
from ..core import moegirl as moe_fmt
from ..core.http import HttpError
from ..core.utils import to_text

LOG_PREFIX = "[ACGN]"

# 反复出现在多个工具描述里的公共约束，抽出来复用，保证措辞一致。
_COMMON_RULES = "规则：ACGN 事实必须先查证，不要凭记忆作答；没查到就换关键词/站点/工具，不得编造。"


@dataclass
class ToolContext:
    """工具共享的运行时依赖。"""

    bangumi: Any = field(default=None, repr=False)
    moegirl: Any = field(default=None, repr=False)
    bangumi_enabled: bool = True
    moegirl_enabled: bool = True
    show_source_link: bool = True

    def bangumi_ready(self):
        if not self.bangumi_enabled or self.bangumi is None:
            raise RuntimeError("Bangumi 查询已在插件配置中关闭")
        return self.bangumi

    def moegirl_ready(self):
        if not self.moegirl_enabled or self.moegirl is None:
            raise RuntimeError("萌娘百科查询已在插件配置中关闭")
        return self.moegirl

    def with_link(self, text: str, url: str) -> str:
        if self.show_source_link and url:
            return f"{text}\n\n链接：{url}"
        return text


@pydantic_dataclass
class ContextFunctionTool(FunctionTool):
    """归属本插件的 FunctionTool：通过 ``call`` 调用绑定了 ToolContext 的 handler。

    使用普通 ``FunctionTool(handler=partial(...))`` 时，实例 ``__module__`` 是
    astrbot 自带模块，AstrBot 会把工具归属/权限/资源身份都算到 astrbot 自己，
    且重载时可能错误重绑 partial。这里改为插件模块内定义的子类 + ``call``，
    由 AstrBot 官方执行器按 ``call(context, **kwargs)`` 调用。
    """

    tool_ctx: Any = None
    tool_handler: Any = None

    async def call(self, context: Any, **kwargs: Any) -> str:
        event = getattr(getattr(context, "context", None), "event", None)
        return await self.tool_handler(self.tool_ctx, event, **kwargs)


def _error(exc: Exception, what: str) -> str:
    """把异常转成给 LLM 看的可读文本（永不抛出）。"""
    if isinstance(exc, (HttpError, RuntimeError, ValueError)):
        logger.warning(f"{LOG_PREFIX} {what}失败: {exc}")
        return f"查询失败：{exc}"
    logger.error(f"{LOG_PREFIX} {what}异常: {type(exc).__name__}: {exc}", exc_info=True)
    return f"查询失败：{type(exc).__name__}: {exc}"


# ============================================================ 萌娘百科 handlers
async def _moegirl_search(
    ctx: ToolContext, event: AstrMessageEvent, keyword: str = "", limit: int = 5
) -> str:
    keyword = str(keyword or "").strip()
    if not keyword:
        return "请提供要搜索的关键词。"
    try:
        client = ctx.moegirl_ready()
        results = await client.search(keyword, limit=limit or 5)
        return moe_fmt.format_search_results(results, keyword)
    except Exception as exc:  # noqa: BLE001
        return _error(exc, f"萌娘百科搜索「{keyword}」")


async def _moegirl_article(
    ctx: ToolContext,
    event: AstrMessageEvent,
    title: str = "",
    section: str = "",
    intro_only: bool = False,
    max_chars: int = 0,
) -> str:
    title = str(title or "").strip()
    if not title:
        return "请提供萌娘百科条目名。"
    try:
        client = ctx.moegirl_ready()
        page = await client.get_page_resolved(
            title,
            intro_only=bool(intro_only),
            max_chars=int(max_chars) if max_chars else None,
            section=str(section or ""),
        )
        facts = {}
        try:
            facts = await client.get_wiki_facts(str(page.get("title") or title))
        except Exception as exc:  # noqa: BLE001 - 信息框失败不影响正文
            logger.debug(f"{LOG_PREFIX} 萌百信息框获取失败: {exc}")
        return moe_fmt.format_page(
            page,
            section_hint=page.get("matched_section") or "",
            include_link=ctx.show_source_link,
            facts=facts,
        )
    except Exception as exc:  # noqa: BLE001
        return _error(exc, f"萌娘百科条目「{title}」")


# =============================================================== Bangumi handlers
async def _resolve_subject_id(ctx: ToolContext, subject_id: int, name: str) -> tuple[int, str]:
    """把 ID 或名称解析为条目 ID，返回 (id, 提示)。"""
    client = ctx.bangumi_ready()
    if subject_id:
        return int(subject_id), ""
    name = str(name or "").strip()
    if not name:
        raise ValueError("需要提供 subject_id 或 name 之一。")
    matches = await client.search(name, limit=1)
    if not matches:
        raise HttpError(f"Bangumi 上没有找到「{name}」")
    item = matches[0]
    title = item.get("name_cn") or item.get("name") or name
    return int(item["id"]), f"（按名称匹配到：{title}，ID {item['id']}）"


async def _bangumi_search(
    ctx: ToolContext,
    event: AstrMessageEvent,
    keyword: str = "",
    type: str = "",
    sort: str = "match",
    limit: int = 0,
) -> str:
    keyword = str(keyword or "").strip()
    if not keyword:
        return "请提供要搜索的关键词。"
    try:
        client = ctx.bangumi_ready()
        results = await client.search(
            keyword,
            subject_type=(str(type).strip() or None),
            sort=(str(sort).strip() or "match"),
            limit=int(limit) if limit else None,
        )
        return bgm_fmt.format_search_results(results, keyword)
    except Exception as exc:  # noqa: BLE001
        return _error(exc, f"Bangumi 搜索「{keyword}」")


async def _bangumi_subject(
    ctx: ToolContext, event: AstrMessageEvent, subject_id: int = 0, name: str = ""
) -> str:
    try:
        sid, hint = await _resolve_subject_id(ctx, int(subject_id or 0), name)
        client = ctx.bangumi_ready()
        data = await client.get_subject_detailed(sid)
        text = bgm_fmt.format_subject_detail(data)
        if hint:
            text = f"{hint}\n\n{text}"
        return ctx.with_link(text, (data.get("subject") or {}).get("url") or "")
    except Exception as exc:  # noqa: BLE001
        return _error(exc, f"Bangumi 条目 {subject_id or name}")


async def _bangumi_episodes(
    ctx: ToolContext,
    event: AstrMessageEvent,
    subject_id: int = 0,
    name: str = "",
    limit: int = 20,
) -> str:
    try:
        sid, hint = await _resolve_subject_id(ctx, int(subject_id or 0), name)
        client = ctx.bangumi_ready()
        subject = await client.get_subject(sid)
        episodes = await client.get_episodes(sid, limit=int(limit) or 20)
        text = bgm_fmt.format_episodes(subject, episodes)
        return f"{hint}\n\n{text}" if hint else text
    except Exception as exc:  # noqa: BLE001
        return _error(exc, f"Bangumi 剧集 {subject_id or name}")


async def _bangumi_characters(
    ctx: ToolContext,
    event: AstrMessageEvent,
    subject_id: int = 0,
    name: str = "",
    limit: int = 12,
) -> str:
    try:
        sid, hint = await _resolve_subject_id(ctx, int(subject_id or 0), name)
        client = ctx.bangumi_ready()
        subject = await client.get_subject(sid)
        characters = await client.get_characters(sid, limit=int(limit) or 12)
        text = bgm_fmt.format_characters(subject, characters)
        return f"{hint}\n\n{text}" if hint else text
    except Exception as exc:  # noqa: BLE001
        return _error(exc, f"Bangumi 角色 {subject_id or name}")


async def _bangumi_related(
    ctx: ToolContext,
    event: AstrMessageEvent,
    subject_id: int = 0,
    name: str = "",
    limit: int = 10,
) -> str:
    try:
        sid, hint = await _resolve_subject_id(ctx, int(subject_id or 0), name)
        client = ctx.bangumi_ready()
        subject = await client.get_subject(sid)
        related = await client.get_related(sid, limit=int(limit) or 10)
        text = bgm_fmt.format_related(subject, related)
        return f"{hint}\n\n{text}" if hint else text
    except Exception as exc:  # noqa: BLE001
        return _error(exc, f"Bangumi 关联条目 {subject_id or name}")


async def _bangumi_calendar(ctx: ToolContext, event: AstrMessageEvent, weekday: str = "") -> str:
    try:
        client = ctx.bangumi_ready()
        days = await client.get_calendar()
        return bgm_fmt.format_calendar(days, str(weekday or "").strip() or None)
    except Exception as exc:  # noqa: BLE001
        return _error(exc, "Bangumi 每日放送")


async def _bangumi_person(
    ctx: ToolContext, event: AstrMessageEvent, id: int = 0, kind: str = "person"
) -> str:
    try:
        if not id:
            return "请提供 Bangumi 人物或角色 ID。"
        client = ctx.bangumi_ready()
        is_character = str(kind or "person").strip().lower() == "character"
        if is_character:
            data = await client.get_character(int(id))
            detail = bgm_fmt.format_character_detail(data)
            try:
                subjects = await client.get_character_subjects(int(id), limit=12)
            except Exception:  # noqa: BLE001 - 作品列表失败不影响档案本身
                subjects = []
        else:
            data = await client.get_person(int(id))
            detail = bgm_fmt.format_person_detail(data)
            try:
                subjects = await client.get_person_subjects(int(id), limit=12)
            except Exception:  # noqa: BLE001
                subjects = []
        if subjects:
            detail += "\n\n" + bgm_fmt.format_person_subjects(
                subjects,
                name=to_text(data.get("name")),
                kind="character" if is_character else "person",
            )
        return ctx.with_link(detail, data.get("url") or "")
    except Exception as exc:  # noqa: BLE001
        return _error(exc, f"Bangumi {kind} {id}")


# ==================================================================== 工具定义
Handler = Callable[..., Coroutine[Any, Any, str]]


def _make_tool(
    *,
    name: str,
    description: str,
    parameters: dict,
    ctx: ToolContext,
    handler: Handler,
) -> FunctionTool:
    """构造一个绑定了运行时依赖的 FunctionTool。"""
    return ContextFunctionTool(
        name=name,
        description=description,
        parameters=parameters,
        tool_ctx=ctx,
        tool_handler=handler,
    )


def build_tools(ctx: ToolContext) -> list[FunctionTool]:
    """按配置启用情况构建工具列表。"""
    tools: list[FunctionTool] = []

    if ctx.moegirl_enabled:
        tools.append(
            _make_tool(
                name="moegirl_search",
                description=(
                    "【萌娘百科·搜索】按条目名搜索萌娘百科，返回候选清单。"
                    "名字不确定或同名角色多时先搜（建议同时带上作品名）；"
                    "再用 moegirl_article 打开最匹配的条目。\n" + _COMMON_RULES
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "keyword": {
                            "type": "string",
                            "description": "搜索关键词，如「御坂美琴」「贝阿朵莉切」「魔法使之夜」",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "返回条数，默认 5，范围 1-20",
                        },
                    },
                    "required": ["keyword"],
                },
                ctx=ctx,
                handler=_moegirl_search,
            )
        )
        tools.append(
            _make_tool(
                name="moegirl_article",
                description=(
                    "【萌娘百科·正文】读取条目的叙述性内容：角色设定、经历、剧情、台词/梗出处、世界观。"
                    "比 Bangumi 详细；但评分/集数/放送等数据类问题用 bangumi_*。"
                    "同名角色带括号（如「某某(作品名)」）；标题找不到会自动回退并给候选；"
                    "可用 section 看某章节，或 intro_only 取简介。\n" + _COMMON_RULES
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "title": {
                            "type": "string",
                            "description": "条目标题，如「御坂美琴」「贝阿朵莉切(魔女)」",
                        },
                        "section": {
                            "type": "string",
                            "description": "可选。只看标题含该关键词的章节，如「简介」「人物经历」「原典」",
                        },
                        "intro_only": {
                            "type": "boolean",
                            "description": "可选。只返回条目开头简介，用于快速了解概要",
                        },
                        "max_chars": {
                            "type": "integer",
                            "description": "可选。返回的最大字符数，默认取插件配置值",
                        },
                    },
                    "required": ["title"],
                },
                ctx=ctx,
                handler=_moegirl_article,
            )
        )

    if ctx.bangumi_enabled:
        tools.append(
            _make_tool(
                name="bangumi_search",
                description=(
                    "【Bangumi·搜索作品】按名称搜索 Bangumi 条目，返回条目 ID、中文名、类型、首播日期、"
                    "评分、排名、标签等结构化数据。评分/排名/集数/声优/放送时间等可量化事实用它查证；"
                    "查详情前先用它拿到 ID，避免同名作品搞错。\n" + _COMMON_RULES
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "keyword": {
                            "type": "string",
                            "description": "搜索关键词，如「命运石之门」「海猫鸣泣之时」",
                        },
                        "type": {
                            "type": "string",
                            "description": "可选。条目类型：动画/书籍/游戏/音乐/真人/同人，留空为全部",
                        },
                        "sort": {
                            "type": "string",
                            "description": "可选。排序：match（匹配度，默认）/heat（热度）/rank（排名）/score（评分）",
                        },
                        "limit": {"type": "integer", "description": "返回条数，默认取插件配置值"},
                    },
                    "required": ["keyword"],
                },
                ctx=ctx,
                handler=_bangumi_search,
            )
        )
        tools.append(
            _make_tool(
                name="bangumi_subject",
                description=(
                    "【Bangumi·作品详情】一次获取简介、评分与排名、播出日期、集数、前若干剧集、"
                    "角色与声优、制作人员。回答「评分多少/一共几集/谁配音/何时播」用这一个工具就够，"
                    "无需再调 bangumi_characters／bangumi_episodes。输入条目 ID（推荐，先用 bangumi_search）或作品名称。\n"
                    + _COMMON_RULES
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "subject_id": {
                            "type": "integer",
                            "description": "Bangumi 条目 ID，如 10380",
                        },
                        "name": {
                            "type": "string",
                            "description": "作品名称，未提供 ID 时按名称匹配",
                        },
                    },
                    "required": [],
                },
                ctx=ctx,
                handler=_bangumi_subject,
            )
        )
        tools.append(
            _make_tool(
                name="bangumi_episodes",
                description=(
                    "【Bangumi·剧集表】完整分集列表：每集中日文标题、播出日期、时长。"
                    "用于「第 8 集何时播」「有哪些特别篇」；只看概况用 bangumi_subject（已含前几集）。\n"
                    + _COMMON_RULES
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "subject_id": {"type": "integer", "description": "Bangumi 条目 ID"},
                        "name": {"type": "string", "description": "作品名称，未提供 ID 时使用"},
                        "limit": {"type": "integer", "description": "返回集数，默认 20，最大 100"},
                    },
                    "required": [],
                },
                ctx=ctx,
                handler=_bangumi_episodes,
            )
        )
        tools.append(
            _make_tool(
                name="bangumi_characters",
                description=(
                    "【Bangumi·角色与声优】获取作品的角色名单、角色关系与配音演员（CV）。"
                    "回答「谁配音的」「有哪些角色」用它。只提供名单与 CV，不含角色设定与剧情——"
                    "设定/剧情请用 moegirl_article 查萌百。\n" + _COMMON_RULES
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "subject_id": {"type": "integer", "description": "Bangumi 条目 ID"},
                        "name": {"type": "string", "description": "作品名称，未提供 ID 时使用"},
                        "limit": {"type": "integer", "description": "返回角色数量，默认 12"},
                    },
                    "required": [],
                },
                ctx=ctx,
                handler=_bangumi_characters,
            )
        )
        tools.append(
            _make_tool(
                name="bangumi_related",
                description=(
                    "【Bangumi·关联作品】前作、续作、外传、改编、同系列的关联关系。"
                    "回答「有没有第二季」「该按什么顺序看」「还有哪些同系列作品」时用它。\n"
                    + _COMMON_RULES
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "subject_id": {"type": "integer", "description": "Bangumi 条目 ID"},
                        "name": {"type": "string", "description": "作品名称，未提供 ID 时使用"},
                        "limit": {"type": "integer", "description": "返回条数，默认 10"},
                    },
                    "required": [],
                },
                ctx=ctx,
                handler=_bangumi_related,
            )
        )
        tools.append(
            _make_tool(
                name="bangumi_calendar",
                description=(
                    "【Bangumi·每日放送】当季新番的每周更新表（哪部动画星期几更新）。"
                    "回答「今天有什么新番」「周三更新哪些」「本季在播什么」时用它。"
                    "只覆盖当季正在播出的动画，不含历史与已完结作品。\n" + _COMMON_RULES
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "weekday": {
                            "type": "string",
                            "description": "可选。星期几：星期一…星期日，或 1-7。留空返回整周",
                        }
                    },
                    "required": [],
                },
                ctx=ctx,
                handler=_bangumi_calendar,
            )
        )
        tools.append(
            _make_tool(
                name="bangumi_person",
                description=(
                    "【Bangumi·人物/角色档案】按 ID 查询从业者（声优/动画师/脚本/音乐等）"
                    "或角色（kind=character）的基础档案（性别、生日、简介），"
                    "并附带其参与/登场作品（staff 关系）。"
                    "适合「声优生日是哪天」「这位声优配过哪些动画」；"
                    "人物经历与作品轶事请用 moegirl_article 查萌百。\n" + _COMMON_RULES
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer", "description": "Bangumi 人物/角色 ID"},
                        "kind": {
                            "type": "string",
                            "description": "类型：person（人物/从业者，默认）或 character（角色）",
                        },
                    },
                    "required": ["id"],
                },
                ctx=ctx,
                handler=_bangumi_person,
            )
        )

    return tools


__all__ = ["ToolContext", "build_tools"]
