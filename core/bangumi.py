"""Bangumi (bgm.tv) API 客户端。

实测可用接口（2026-10）：
  POST /v0/search/subjects?limit=N      搜索条目
  GET  /v0/subjects/{id}                条目详情
  GET  /v0/subjects/{id}/subjects       关联条目
  GET  /v0/subjects/{id}/characters     角色列表
  GET  /v0/subjects/{id}/persons        制作人员
  GET  /v0/episodes?subject_id={id}     剧集列表
  GET  /v0/persons/{id}                 人物详情
  GET  /v0/characters/{id}              角色详情
  GET  /calendar                        每日放送
"""

from __future__ import annotations

import asyncio
import re
import urllib.parse
from collections.abc import Iterable
from html.parser import HTMLParser
from typing import Any

from astrbot.api import logger

from .http import HttpClient, HttpError
from .utils import (
    clamp,
    format_rank,
    format_rating,
    join_sections,
    join_tags,
    normalize,
    parse_ascii_int,
    pick,
    section,
    to_text,
    truncate,
)

# 条目类型编号
MAX_USER_COLLECTIONS = 3000
"""单次全量拉取用户收藏的上限（50 条/页；覆盖常见的 1000~2000+ 收藏）。"""

SUBJECT_TYPE_NAMES = {
    1: "书籍",
    2: "动画",
    3: "音乐",
    4: "游戏",
    5: "真人剧",
    6: "同人",
}

TYPE_ALIASES = {
    "书籍": 1,
    "book": 1,
    "books": 1,
    "动画": 2,
    "番剧": 2,
    "anime": 2,
    "tv": 2,
    "音乐": 3,
    "music": 3,
    "游戏": 4,
    "game": 4,
    "galgame": 4,
    "真人": 5,
    "三次元": 5,
    "real": 5,
    "同人": 6,
    "doujin": 6,
}

WEEKDAY_NAMES = {
    1: "星期一",
    2: "星期二",
    3: "星期三",
    4: "星期四",
    5: "星期五",
    6: "星期六",
    7: "星期日",
}

SORT_ALIASES = {
    "match": "match",
    "匹配": "match",
    "heat": "heat",
    "热度": "heat",
    "热门": "heat",
    "rank": "rank",
    "排名": "rank",
    "score": "score",
    "评分": "score",
}

# 角色/人物名称常见日文旧字体、繁体与简体写法归一化（名称搜索匹配用）
_ENTITY_NAME_VARIANTS = str.maketrans(
    {
        "瀬": "濑",
        "瀨": "濑",
        "紅": "红",
        "澤": "泽",
        "沢": "泽",
        "櫻": "樱",
        "桜": "樱",
        "廣": "广",
        "島": "岛",
        "嶋": "岛",
        "國": "国",
        "學": "学",
        "園": "园",
        "氣": "气",
        "龍": "龙",
        "鳳": "凤",
        "黒": "黑",
        "貓": "猫",
        "戰": "战",
        "鬥": "斗",
        "羅": "罗",
        "蘭": "兰",
        "亞": "亚",
        "爾": "尔",
        "絲": "丝",
        "緋": "绯",
        "蒼": "苍",
        "優": "优",
        "涼": "凉",
        "宮": "宫",
        "東": "东",
        "葉": "叶",
        "華": "华",
        "橋": "桥",
        "辺": "边",
        "邊": "边",
        "斎": "斋",
        "齋": "斋",
        "塚": "冢",
        "姫": "姬",
        "樂": "乐",
        "夢": "梦",
        "愛": "爱",
        "戀": "恋",
        "歲": "岁",
        "聲": "声",
        "藝": "艺",
        "術": "术",
        "獸": "兽",
        "無": "无",
        "雙": "双",
        "變": "变",
        "轉": "转",
        "傳": "传",
        "說": "说",
        "記": "记",
        "錄": "录",
        "門": "门",
        "間": "间",
        "關": "关",
        "陽": "阳",
        "靜": "静",
        "風": "风",
        "飛": "飞",
        "劍": "剑",
        "體": "体",
        "點": "点",
        "臺": "台",
        "灣": "湾",
        "為": "为",
        "與": "与",
        "於": "于",
        "裡": "里",
        "裏": "里",
        "從": "从",
        "來": "来",
        "時": "时",
        "會": "会",
        "車": "车",
        "馬": "马",
        "鳥": "鸟",
        "魚": "鱼",
        "書": "书",
        "畫": "画",
        "話": "话",
        "語": "语",
        "讀": "读",
        "寫": "写",
        "買": "买",
        "賣": "卖",
    }
)
_ENTITY_NAME_STRIP = re.compile(
    r"[\s\u3000·・•.\-_/\\()（）\[\]【】「」『』:：,，。!?！？'\"“”‘’~～]+"
)


def normalize_entity_name(text: Any) -> str:
    """归一化角色/人物名：统一常见日文/繁体字形，去掉空白与标点。"""
    value = to_text(text).strip().casefold().translate(_ENTITY_NAME_VARIANTS)
    return _ENTITY_NAME_STRIP.sub("", value)


def entity_name_score(name: Any, keyword: Any) -> int:
    """名称匹配分：3=归一化后完全相等，2=包含关系，0=无关。"""
    target = normalize_entity_name(name)
    query = normalize_entity_name(keyword)
    if not target or not query:
        return 0
    if target == query:
        return 3
    if query in target or target in query:
        return 2
    return 0


RANK_ORDER = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]


def resolve_subject_type(value: Any) -> int | None:
    """把中文/英文类型名转换为 Bangumi 类型编号。"""
    if value in (None, "", "全部", "all", "*"):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value in SUBJECT_TYPE_NAMES else None
    text = to_text(value).strip().lower()
    number = parse_ascii_int(text)
    if number is not None:
        return number if number in SUBJECT_TYPE_NAMES else None
    return TYPE_ALIASES.get(text)


def resolve_sort(value: Any) -> str:
    """规范化排序参数。"""
    text = to_text(value).strip().lower()
    return SORT_ALIASES.get(text, "match")


class _SummaryHTMLParser(HTMLParser):
    """把 Bangumi 简介中的 HTML 片段转为可读纯文本（保留换行、解码实体）。"""

    _BLOCK_TAGS = {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag.lower() in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: Any) -> None:
        if tag.lower() in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def strip_html_tags(raw: str) -> str:
    """Bangumi 简介可能是 HTML 片段：去标签、解码实体，并保留段落/换行。"""
    text = to_text(raw)
    if not text:
        return ""
    parser = _SummaryHTMLParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # noqa: BLE001 - 解析异常时退回原文，避免丢简介
        return text.strip()
    lines = [line.strip() for line in "".join(parser.parts).splitlines()]
    return "\n".join(line for line in lines if line)


class BangumiClient:
    """封装 Bangumi v0 API。"""

    # 网关错误值得换基址/重试；429 由 HttpClient 统一按 Retry-After 重试，这里不再放大。
    RETRYABLE_STATUS = {500, 502, 503, 504}

    def __init__(
        self,
        http: HttpClient,
        *,
        api_base: str = "https://api.bgm.tv",
        fallback_api_base: str = "",
        access_token: str = "",
        search_limit: int = 5,
        summary_max_chars: int = 300,
        retry_times: int = 2,
        retry_delay: float = 0.8,
    ) -> None:
        self.http = http
        self.api_base = (api_base or "https://api.bgm.tv").rstrip("/")
        self.fallback_api_base = (fallback_api_base or "").rstrip("/")
        self.access_token = (access_token or "").strip()
        self.search_limit = clamp(search_limit, 1, 20, 5)
        self.summary_max_chars = clamp(summary_max_chars, 80, 2000, 300)
        self.retry_times = clamp(retry_times, 0, 5, 2)
        self.retry_delay = max(0.0, float(retry_delay))

    # ------------------------------------------------------------- 基础请求
    def _headers(self, access_token: str | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        token = self.access_token if access_token is None else access_token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _bases(self) -> list[str]:
        """主地址 + 可选备用地址（去重，保持顺序）。"""
        bases = [self.api_base]
        if self.fallback_api_base and self.fallback_api_base not in bases:
            bases.append(self.fallback_api_base)
        return bases

    @staticmethod
    def _friendly(exc: Exception) -> str:
        """把网关类错误翻译成可操作的建议。"""
        status = getattr(exc, "status", None)
        if status in (500, 502, 503, 504):
            return (
                f"Bangumi 网关暂时不可用（HTTP {status}）。"
                "通常是代理节点到 Bangumi 的链路异常，可稍后重试、切换 Clash 节点，"
                "或在插件配置里设置「Bangumi 备用 API 地址」。"
            )
        if status == 429:
            return "Bangumi 提示请求过于频繁（HTTP 429），请稍后再试。"
        if status == 404:
            return (
                "Bangumi 没有找到对应条目或资源（HTTP 404）。"
                "请确认条目 ID / 用户名是否正确；若刚看到候选清单，"
                "可发送 /冻鳗 选择 <序号> 或 /冻鳗 想看 <序号> 按候选序号操作。"
            )
        if status == 401:
            return "Bangumi 登录状态无效或已过期（HTTP 401），请重新私聊 /冻鳗 登录 <个人令牌>。"
        if status == 403:
            return "Bangumi 拒绝了本次请求（HTTP 403）；请确认令牌权限，或稍后重试。"
        if status is None:
            return f"Bangumi 请求超时或网络异常，可稍后重试或切换代理节点。（{exc}）"
        return str(exc)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        cache_key: str | None = None,
        access_token: str | None = None,
        expect_json: bool = True,
    ) -> Any:
        """带重试与备用地址的请求。

          - 5xx 按指数退避重试 ``retry_times`` 次；429 由 HttpClient 统一重试，这里直接抛出；
        - 主地址仍失败时尝试 ``fallback_api_base``；
        - 全部失败时抛出**可读**的 HttpError（不再把整页 HTML 丢给用户）；
        - ``access_token`` 非 None 时覆盖默认 token（用于每用户 Bangumi 登录）；
        - 写接口返回 204 无内容时传 ``expect_json=False``。
        """
        last_error: Exception | None = None
        method_upper = method.upper()
        for base in self._bases():
            url = f"{base}{path}"
            for attempt in range(self.retry_times + 1):
                try:
                    headers = self._headers(access_token)
                    if method_upper == "POST":
                        return await self.http.post_json(
                            url,
                            params=params,
                            json_body=json_body,
                            headers=headers,
                            cache_key=cache_key,
                            expect_json=expect_json,
                        )
                    if method_upper == "PATCH":
                        return await self.http.request(
                            "PATCH",
                            url,
                            params=params,
                            json_body=json_body,
                            headers=headers,
                            cache_key=cache_key,
                            expect_json=expect_json,
                        )
                    return await self.http.get_json(
                        url,
                        params=params,
                        headers=headers,
                        cache_key=cache_key,
                        expect_json=expect_json,
                    )
                except HttpError as exc:
                    last_error = exc
                    status = getattr(exc, "status", None)
                    if status == 429:
                        # HttpClient 已按 Retry-After 做过限流重试；再叠加 BangumiClient
                        # 重试 × 主备地址会放大成最多 18 次请求并等待数分钟。
                        raise HttpError(
                            self._friendly(exc), status=429, url=getattr(exc, "url", "")
                        ) from exc
                    # 5xx 重试；超时/网络错误（status 为 None）只额外重试一次，
                    # 避免把用户等待时间放大到 timeout × (retry_times+1)。
                    retryable = status in self.RETRYABLE_STATUS or (
                        status is None and attempt == 0 and self.retry_times > 0
                    )
                    logger.debug(
                        f"[冻鳗] Bangumi 请求失败 base={base} attempt={attempt + 1} "
                        f"status={status} retryable={retryable}"
                    )
                    if not retryable or attempt >= self.retry_times:
                        break
                    await asyncio.sleep(self.retry_delay * (2**attempt))
        if last_error is None:
            raise HttpError("Bangumi 请求失败：未获得任何响应")
        raise HttpError(self._friendly(last_error), status=getattr(last_error, "status", None))

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        query = urllib.parse.urlencode(params) if params else ""
        cache_key = f"bgm:GET:{path}?{query}"
        return await self._request("GET", path, params=params, cache_key=cache_key)

    async def _search_raw(
        self, keyword: str, subject_type: int | None, sort: str, limit: int
    ) -> list[dict]:
        body: dict[str, Any] = {"keyword": keyword, "sort": sort}
        if subject_type:
            body["filter"] = {"type": [subject_type]}
        cache_key = f"bgm:search:{keyword}:{subject_type}:{sort}:{limit}"
        payload = await self._request(
            "POST",
            "/v0/search/subjects",
            params={"limit": max(1, min(limit, 50))},
            json_body=body,
            cache_key=cache_key,
        )
        data = (payload or {}).get("data")
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict)]

    # ------------------------------------------------------------- 对外接口
    async def search(
        self,
        keyword: str,
        subject_type: Any = None,
        sort: Any = "match",
        limit: int | None = None,
    ) -> list[dict]:
        """搜索条目，返回精简后的列表。"""
        keyword = to_text(keyword).strip()
        if not keyword:
            return []
        count = clamp(limit if limit is not None else self.search_limit, 1, 20, self.search_limit)
        type_id = resolve_subject_type(subject_type)
        results = await self._search_raw(keyword, type_id, resolve_sort(sort), count)
        return [self._brief_subject(item) for item in results[:count]]

    def _brief_entity_search(self, kind: str, item: dict) -> dict:
        """角色/人物搜索结果 -> 带封面与类型标签的 brief。"""
        if kind == "character":
            brief = self._brief_character(item)
            brief["kind"] = "character"
            brief["type_label"] = {1: "角色", 2: "机体", 3: "舰船", 4: "组织"}.get(
                item.get("type"), "角色"
            )
        else:
            brief = self._brief_person(item)
            brief["kind"] = "person"
            brief["type_label"] = {1: "人物", 2: "公司", 3: "组合"}.get(item.get("type"), "人物")
        brief["image"] = pick(
            item.get("images") or {}, "large", "common", "medium", "grid", "small", default=""
        )
        return brief

    async def _search_entities(self, kind: str, keyword: str, *, limit: int) -> list[dict]:
        keyword = to_text(keyword).strip()
        if not keyword:
            return []
        count = clamp(limit, 1, 20, 10)
        endpoint = "characters" if kind == "character" else "persons"
        payload = await self._request(
            "POST",
            f"/v0/search/{endpoint}",
            params={"limit": count, "offset": 0},
            json_body={"keyword": keyword},
            cache_key=f"bgm:search:{endpoint}:{keyword}:{count}",
        )
        data = (payload or {}).get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            return []
        return [
            self._brief_entity_search(kind, item)
            for item in data
            if isinstance(item, dict) and item.get("id")
        ]

    async def search_characters(self, keyword: str, *, limit: int | None = None) -> list[dict]:
        """搜索 Bangumi 角色（``POST /v0/search/characters``，实验性接口）。"""
        return await self._search_entities(
            "character", keyword, limit=limit if limit is not None else 10
        )

    async def search_persons(self, keyword: str, *, limit: int | None = None) -> list[dict]:
        """搜索 Bangumi 人物/从业者（``POST /v0/search/persons``，实验性接口）。"""
        return await self._search_entities(
            "person", keyword, limit=limit if limit is not None else 10
        )

    async def get_subject(self, subject_id: int) -> dict:
        """获取条目详情（原始结构）。"""
        payload = await self._get(f"/v0/subjects/{int(subject_id)}")
        if not isinstance(payload, dict):
            raise HttpError("Bangumi 条目响应格式异常")
        return payload

    async def get_subject_detailed(self, subject_id: int) -> dict:
        """获取条目详情并补充剧集、角色、制作人员。"""
        detail = await self.get_subject(subject_id)
        result = {"subject": self._brief_subject(detail, full=True)}

        try:
            result["episodes"] = await self.get_episodes(subject_id, limit=15)
        except HttpError:
            result["episodes"] = []
        try:
            result["characters"] = await self.get_characters(subject_id, limit=12)
        except HttpError:
            result["characters"] = []
        try:
            result["persons"] = await self.get_persons(subject_id, limit=10)
        except HttpError:
            result["persons"] = []
        return result

    async def get_episodes(
        self, subject_id: int, *, limit: int = 20, ep_type: int | None = None
    ) -> list[dict]:
        """获取剧集列表。"""
        params: dict[str, Any] = {
            "subject_id": int(subject_id),
            "limit": clamp(limit, 1, 100, 20),
        }
        if ep_type is not None:
            params["type"] = int(ep_type)
        payload = await self._get("/v0/episodes", params)
        data = (payload or {}).get("data")
        if not isinstance(data, list):
            return []
        episodes: list[dict] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            episodes.append(
                {
                    "id": item.get("id"),
                    "sort": item.get("sort"),
                    "name": pick(item, "name_cn", "name", default=""),
                    "name_jp": to_text(item.get("name")),
                    "airdate": to_text(item.get("airdate")),
                    "duration": to_text(item.get("duration")),
                }
            )
        return episodes

    async def get_characters(self, subject_id: int, *, limit: int = 12) -> list[dict]:
        """获取角色及其声优。"""
        payload = await self._get(f"/v0/subjects/{int(subject_id)}/characters")
        if not isinstance(payload, list):
            return []
        characters: list[dict] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            actors: list[str] = []
            for actor in item.get("actors") or []:
                if isinstance(actor, dict):
                    name = to_text(actor.get("name")).strip()
                    if name:
                        actors.append(name)
            characters.append(
                {
                    "id": item.get("id"),
                    "name": to_text(item.get("name")),
                    "relation": to_text(item.get("relation")),
                    "actors": actors[:3],
                    "image": pick(
                        item.get("images") or {},
                        "large",
                        "common",
                        "medium",
                        default="",
                    ),
                }
            )
            if len(characters) >= clamp(limit, 1, 50, 12):
                break
        return characters

    async def get_persons(self, subject_id: int, *, limit: int = 10) -> list[dict]:
        """获取制作人员。"""
        payload = await self._get(f"/v0/subjects/{int(subject_id)}/persons")
        if not isinstance(payload, list):
            return []
        persons: list[dict] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            persons.append(
                {
                    "id": item.get("id"),
                    "name": to_text(item.get("name")),
                    "relation": to_text(item.get("relation")),
                }
            )
            if len(persons) >= clamp(limit, 1, 50, 10):
                break
        return persons

    async def get_related(self, subject_id: int, *, limit: int = 10) -> list[dict]:
        """获取关联条目。"""
        payload = await self._get(f"/v0/subjects/{int(subject_id)}/subjects")
        if not isinstance(payload, list):
            return []
        related: list[dict] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            related.append(
                {
                    "id": item.get("id"),
                    "name": pick(item, "name_cn", "name", default=""),
                    "original": to_text(item.get("name")),
                    "relation": to_text(item.get("relation")),
                    "type": SUBJECT_TYPE_NAMES.get(item.get("type"), to_text(item.get("type"))),
                    "image": pick(
                        item.get("images") or {},
                        "large",
                        "common",
                        "medium",
                        default="",
                    ),
                }
            )
            if len(related) >= clamp(limit, 1, 50, 10):
                break
        return related

    async def get_person(self, person_id: int) -> dict:
        """获取人物详情。"""
        payload = await self._get(f"/v0/persons/{int(person_id)}")
        if not isinstance(payload, dict):
            raise HttpError("Bangumi 人物响应格式异常")
        return self._brief_person(payload, full=True)

    async def get_character(self, character_id: int) -> dict:
        """获取角色详情。"""
        payload = await self._get(f"/v0/characters/{int(character_id)}")
        if not isinstance(payload, dict):
            raise HttpError("Bangumi 角色响应格式异常")
        return self._brief_character(payload, full=True)

    async def get_person_subjects(
        self, person_id: int, *, limit: int = 20, offset: int = 0
    ) -> list[dict]:
        """人物参与的作品（``/v0/persons/{id}/subjects``，接口返回纯列表、无 total）。"""
        return await self._subjects_of("/v0/persons", person_id, limit=limit, offset=offset)

    async def get_character_subjects(
        self, character_id: int, *, limit: int = 20, offset: int = 0
    ) -> list[dict]:
        """角色登场作品（``/v0/characters/{id}/subjects``）。"""
        return await self._subjects_of("/v0/characters", character_id, limit=limit, offset=offset)

    async def _subjects_of(
        self, prefix: str, target_id: int, *, limit: int, offset: int
    ) -> list[dict]:
        count = clamp(limit, 1, 50, 20)
        payload = await self._get(
            f"{prefix}/{int(target_id)}/subjects",
            {"limit": count, "offset": max(0, int(offset))},
        )
        items = (
            payload
            if isinstance(payload, list)
            else (payload.get("data") if isinstance(payload, dict) else None)
        )
        if not isinstance(items, list):
            return []
        results: list[dict] = []
        for item in items[:count]:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            results.append(
                {
                    "id": item.get("id"),
                    "name": to_text(item.get("name_cn")) or to_text(item.get("name")),
                    "original": to_text(item.get("name")),
                    "type": SUBJECT_TYPE_NAMES.get(item.get("type"), to_text(item.get("type"))),
                    "staff": to_text(item.get("staff")),
                    "eps": to_text(item.get("eps")),
                    "image": to_text(item.get("image")),
                }
            )
        return results

    # ------------------------------------------------- 用户登录 / 收藏同步 / 浏览
    async def get_me(self, access_token: str) -> dict:
        """用个人令牌校验身份并返回当前 Bangumi 用户（``/v0/me``）。"""
        token = to_text(access_token).strip()
        if not token:
            raise HttpError("缺少 Bangumi 个人令牌")
        payload = await self._request("GET", "/v0/me", access_token=token, cache_key=None)
        if not isinstance(payload, dict) or not payload.get("username"):
            raise HttpError("Bangumi 用户信息响应格式异常")
        avatar = payload.get("avatar") or {}
        avatar_medium = to_text(avatar.get("medium")) if isinstance(avatar, dict) else ""
        avatar_large = to_text(avatar.get("large")) if isinstance(avatar, dict) else ""
        return {
            "id": payload.get("id"),
            "username": to_text(payload.get("username")),
            "nickname": to_text(payload.get("nickname")) or to_text(payload.get("username")),
            "avatar": avatar_medium,
            "avatar_large": avatar_large or avatar_medium,
            "sign": to_text(payload.get("sign")),
            "reg_time": to_text(payload.get("reg_time")),
            "user_group": payload.get("user_group"),
            "time_offset": payload.get("time_offset"),
        }

    async def get_user_collections(
        self,
        username: str,
        access_token: str,
        *,
        limit: int = 30,
        offset: int = 0,
        subject_type: int | None = None,
        collection_type: int | None = None,
    ) -> dict:
        """获取用户收藏分页；带个人 token 时包含私有收藏。"""
        params: dict[str, Any] = {
            "limit": clamp(limit, 1, 50, 30),
            "offset": max(0, int(offset)),
        }
        if subject_type:
            params["subject_type"] = int(subject_type)
        if collection_type:
            params["type"] = int(collection_type)
        payload = await self._request(
            "GET",
            f"/v0/users/{urllib.parse.quote(str(username), safe='')}/collections",
            params=params,
            access_token=to_text(access_token).strip(),
            cache_key=None,
        )
        return payload if isinstance(payload, dict) else {"data": [], "total": 0}

    async def get_user_collection(
        self, username: str, subject_id: int, access_token: str
    ) -> dict | None:
        """读取当前用户对某条目的收藏（不存在返回 None；写前读，避免覆盖评分/短评）。"""
        token = to_text(access_token).strip()
        if not token:
            raise HttpError("缺少 Bangumi 个人令牌")
        try:
            payload = await self._request(
                "GET",
                f"/v0/users/{urllib.parse.quote(str(username), safe='')}/collections/{int(subject_id)}",
                access_token=token,
                cache_key=None,
            )
        except HttpError as exc:
            if int(getattr(exc, "status", 0) or 0) == 404:
                return None
            raise
        return payload if isinstance(payload, dict) else None

    async def get_user_collection_total(self, username: str, access_token: str) -> int:
        """轻量获取用户收藏总数（仅 1 次请求，供 WebUI 账号页展示，不翻页）。"""
        payload = await self.get_user_collections(username, access_token, limit=1, offset=0)
        try:
            total = int(payload.get("total") or 0)
        except (TypeError, ValueError):
            total = 0
        if total <= 0:
            data = payload.get("data")
            total = len(data) if isinstance(data, list) else 0
        return max(0, total)

    async def fetch_all_user_collections_with_total(
        self,
        username: str,
        access_token: str,
        *,
        max_items: int = MAX_USER_COLLECTIONS,
        page_size: int = 50,
    ) -> tuple[list[dict], int]:
        """分页拉取用户全部收藏，返回 ``(items, remote_total)``。

        只取前 ``max_items`` 条；``remote_total`` 为 Bangumi 返回的真实总数，
        用于准确判断是否真的超过上限（恰好 3000 条不应误报）。``page_size``
        按 API 上限 clamp 到 50，避免传 100 时只拿第一页 50 条就误判结束。
        """
        items: list[dict] = []
        offset = 0
        remote_total = 0
        size_limit = clamp(int(page_size or 50), 1, 50, 50)
        while len(items) < max_items:
            size = min(size_limit, max_items - len(items))
            payload = await self.get_user_collections(
                username, access_token, limit=size, offset=offset
            )
            data = payload.get("data")
            try:
                total = int(payload.get("total") or 0)
            except (TypeError, ValueError):
                total = 0
            if total > 0:
                remote_total = max(remote_total, total)
            if not isinstance(data, list) or not data:
                break
            items.extend(item for item in data if isinstance(item, dict))
            if total > 0 and len(items) >= total:
                break
            if len(data) < size:
                break
            offset += len(data)
        items = items[:max_items]
        return items, max(remote_total, len(items))

    async def fetch_all_user_collections(
        self,
        username: str,
        access_token: str,
        *,
        max_items: int = MAX_USER_COLLECTIONS,
        page_size: int = 50,
    ) -> list[dict]:
        """分页拉取用户全部收藏（最多 ``max_items`` 条）。"""
        items, _total = await self.fetch_all_user_collections_with_total(
            username, access_token, max_items=max_items, page_size=page_size
        )
        return items

    async def post_user_collection(
        self, subject_id: int, payload: dict[str, Any], access_token: str
    ) -> None:
        """新增或更新当前用户对条目的收藏（POST 为 upsert，成功返回 204）。"""
        await self._request(
            "POST",
            f"/v0/users/-/collections/{int(subject_id)}",
            json_body=dict(payload),
            access_token=to_text(access_token).strip(),
            cache_key=None,
            expect_json=False,
        )

    async def get_episode_collections(
        self, subject_id: int, access_token: str, *, limit: int = 1000
    ) -> list[dict]:
        """当前用户对某条目各章节的收藏状态（含 episode.id / type）。"""
        payload = await self._request(
            "GET",
            f"/v0/users/-/collections/{int(subject_id)}/episodes",
            params={"limit": clamp(limit, 1, 1000, 1000)},
            access_token=to_text(access_token).strip(),
            cache_key=None,
        )
        data = payload.get("data") if isinstance(payload, dict) else None
        return [item for item in data or [] if isinstance(item, dict)]

    async def patch_subject_episode_collection(
        self,
        subject_id: int,
        episode_ids: list[int],
        episode_type: int,
        access_token: str,
    ) -> None:
        """批量设置条目某些章节的收藏状态（2=看过，0=未收藏）。"""
        parsed_ids = [parse_ascii_int(item) for item in episode_ids]
        ids = [item for item in parsed_ids if item is not None and item > 0]
        if not ids:
            return
        await self._request(
            "PATCH",
            f"/v0/users/-/collections/{int(subject_id)}/episodes",
            json_body={"episode_id": ids, "type": int(episode_type)},
            access_token=to_text(access_token).strip(),
            cache_key=None,
            expect_json=False,
        )

    async def get_all_episodes(self, subject_id: int, *, max_items: int = 1000) -> list[dict]:
        """分页获取条目的全部章节（用于按集数同步观看进度）。"""
        result: list[dict] = []
        offset = 0
        while len(result) < max_items:
            size = min(100, max_items - len(result))
            payload = await self._get(
                "/v0/episodes", {"subject_id": int(subject_id), "limit": size, "offset": offset}
            )
            data = (payload or {}).get("data") if isinstance(payload, dict) else None
            if not isinstance(data, list) or not data:
                break
            for item in data:
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                result.append(
                    {
                        "id": item.get("id"),
                        "sort": item.get("sort"),
                        "type": item.get("type"),
                    }
                )
            total = int((payload or {}).get("total") or 0)
            if len(data) < size or (total and offset + len(data) >= total):
                break
            offset += len(data)
        return result[:max_items]

    async def browse_subjects(
        self,
        subject_type: int = 2,
        *,
        sort: str = "rank",
        limit: int = 20,
        offset: int = 0,
        year: int | None = None,
        month: int | None = None,
    ) -> dict[str, Any]:
        """浏览 Bangumi 条目（``/v0/subjects``，按排名/日期）；用于随机/猜番池。"""
        params: dict[str, Any] = {
            "type": int(subject_type),
            "limit": clamp(limit, 1, 50, 20),
            "offset": max(0, int(offset)),
        }
        if sort in ("rank", "date"):
            params["sort"] = sort
        if year:
            params["year"] = int(year)
        if month:
            params["month"] = int(month)
        payload = await self._get("/v0/subjects", params)
        data = payload.get("data") if isinstance(payload, dict) else None
        items: list[dict] = []
        for raw in data or []:
            if not isinstance(raw, dict):
                continue
            brief = self._brief_subject(raw, full=True)
            brief["subject_type"] = raw.get("type")
            items.append(brief)
        return {"total": int((payload or {}).get("total") or 0), "items": items}

    async def get_calendar(self) -> list[dict]:
        """获取每日放送。"""
        payload = await self._get("/calendar")
        if not isinstance(payload, list):
            return []
        days: list[dict] = []
        for day in payload:
            if not isinstance(day, dict):
                continue
            weekday = day.get("weekday") or {}
            items = []
            for item in day.get("items") or []:
                if not isinstance(item, dict):
                    continue
                rating = item.get("rating") if isinstance(item.get("rating"), dict) else {}
                collection = (
                    item.get("collection") if isinstance(item.get("collection"), dict) else {}
                )
                items.append(
                    {
                        "id": item.get("id"),
                        "name": pick(item, "name_cn", "name", default=""),
                        "name_original": to_text(item.get("name")),
                        "air_date": to_text(item.get("air_date")),
                        "rating": format_rating(item.get("rating")),
                        "rating_score": rating.get("score"),
                        "rating_total": rating.get("total"),
                        "watching": collection.get("doing") or 0,
                        "summary": truncate(
                            strip_html_tags(item.get("summary")), self.summary_max_chars
                        ),
                        "url": to_text(item.get("url")),
                        "image": pick(
                            item.get("images") or {},
                            "large",
                            "common",
                            "medium",
                            default="",
                        ),
                    }
                )
            days.append(
                {
                    "weekday_id": weekday.get("id"),
                    "weekday": to_text(weekday.get("cn") or weekday.get("en")),
                    "items": items,
                }
            )
        return days

    # ------------------------------------------------------------- 精简结构
    def _brief_subject(self, item: dict, *, full: bool = False) -> dict:
        summary = strip_html_tags(item.get("summary"))
        brief = {
            "id": item.get("id"),
            "name": to_text(item.get("name")),
            "name_cn": to_text(item.get("name_cn")),
            "type": SUBJECT_TYPE_NAMES.get(item.get("type"), to_text(item.get("type"))),
            "date": to_text(item.get("date")),
            "platform": to_text(item.get("platform")),
            "rating": format_rating(item.get("rating")),
            "rank": format_rank(
                (item.get("rating") or {}).get("rank")
                if isinstance(item.get("rating"), dict)
                else None
            ),
            "tags": join_tags(item.get("tags")),
            "summary": truncate(summary, self.summary_max_chars),
            "image": pick(item.get("images") or {}, "large", "common", "medium", default=""),
        }
        if full:
            brief["eps_count"] = item.get("eps") or item.get("total_episodes")
            brief["volumes"] = item.get("volumes")
            brief["collection"] = self._format_collection(item.get("collection"))
            brief["url"] = f"https://bgm.tv/subject/{item.get('id')}"
        return brief

    def brief_subject(self, subject: dict[str, Any], *, full: bool = True) -> dict[str, Any]:
        """把 ``/v0/subjects/{id}`` 原始结构归一化为展示 brief（type/rating/tags 等）。"""
        return self._brief_subject(subject, full=full)

    @staticmethod
    def _format_collection(collection: Any) -> str:
        if not isinstance(collection, dict):
            return ""
        labels = {
            "wish": "想看",
            "collect": "在看",
            "doing": "在看",
            "on_hold": "搁置",
            "dropped": "抛弃",
            "completed": "看过",
        }
        parts = []
        for key, label in labels.items():
            value = collection.get(key)
            if value:
                parts.append(f"{label} {value}")
        return " / ".join(parts)

    def _brief_person(self, item: dict, *, full: bool = False) -> dict:
        brief = {
            "id": item.get("id"),
            "name": to_text(item.get("name")),
            "type": "人物" if item.get("type") in (None, 1, 2, 3) else to_text(item.get("type")),
            "gender": to_text(item.get("gender")),
            "blood_type": to_text(item.get("blood_type")),
            "birthday": self._format_birthday(item),
            "career": "、".join(to_text(c) for c in (item.get("career") or []) if c),
            "summary": truncate(strip_html_tags(item.get("summary")), self.summary_max_chars),
            "image": pick(
                item.get("images") or {},
                "large",
                "common",
                "medium",
                default="",
            ),
        }
        if full:
            brief["url"] = f"https://bgm.tv/person/{item.get('id')}"
        return brief

    def _brief_character(self, item: dict, *, full: bool = False) -> dict:
        brief = {
            "id": item.get("id"),
            "name": to_text(item.get("name")),
            "gender": to_text(item.get("gender")),
            "blood_type": to_text(item.get("blood_type")),
            "birthday": self._format_birthday(item),
            "summary": truncate(strip_html_tags(item.get("summary")), self.summary_max_chars),
            "image": pick(
                item.get("images") or {},
                "large",
                "common",
                "medium",
                default="",
            ),
        }
        if full:
            brief["url"] = f"https://bgm.tv/character/{item.get('id')}"
        return brief

    @staticmethod
    def _format_birthday(item: dict) -> str:
        year, month, day = item.get("birth_year"), item.get("birth_mon"), item.get("birth_day")
        if not month and not day:
            return ""
        parts = []
        if year:
            parts.append(f"{int(year)}年")
        if month:
            parts.append(f"{int(month)}月")
        if day:
            parts.append(f"{int(day)}日")
        return "".join(parts)


# ------------------------------------------------------------------ 格式化器
def format_search_results(
    results: Iterable[dict], keyword: str, source_label: str = "Bangumi"
) -> str:
    """把搜索结果格式化为适合聊天/LLM 的文本。"""
    items = list(results)
    if not items:
        return f"在 {source_label} 中没有找到与「{keyword}」相关的条目。"
    lines = [f"在 {source_label} 中搜索「{keyword}」，找到 {len(items)} 个条目：", ""]
    for index, item in enumerate(items, start=1):
        title = item.get("name_cn") or item.get("name") or "（无标题）"
        meta = []
        if item.get("type"):
            meta.append(to_text(item["type"]))
        if item.get("date"):
            meta.append(to_text(item["date"]))
        if item.get("platform"):
            meta.append(to_text(item["platform"]))
        lines.append(f"{index}. {title}  [ID {item.get('id')}]")
        if item.get("name") and item.get("name") != title:
            meta.insert(0, to_text(item["name"]))
        if meta:
            lines.append(f"   {' | '.join(meta)}")
        if item.get("rating"):
            lines.append(
                f"   评分：{item['rating']}" + (f"（{item['rank']}）" if item.get("rank") else "")
            )
        if item.get("tags"):
            lines.append(f"   标签：{item['tags']}")
        if item.get("summary"):
            lines.append(f"   简介：{item['summary']}")
        lines.append("")
    lines.append("提示：需要详情可继续查询对应 ID。")
    return "\n".join(lines).strip()


def format_subject_detail(data: dict) -> str:
    """格式化条目详情（含剧集/角色/制作人员）。"""
    subject = data.get("subject") or {}
    title = subject.get("name_cn") or subject.get("name") or "（无标题）"
    head_lines = [f"《{title}》"]
    if subject.get("name") and subject.get("name") != title:
        head_lines.append(f"原名：{subject['name']}")
    meta = []
    if subject.get("type"):
        meta.append(f"类型：{subject['type']}")
    if subject.get("date"):
        meta.append(f"首播/发售：{subject['date']}")
    if subject.get("platform"):
        meta.append(f"平台：{subject['platform']}")
    if subject.get("eps_count"):
        meta.append(f"集数：{subject['eps_count']}")
    if subject.get("rating"):
        meta.append(f"评分：{subject['rating']}")
    if subject.get("rank"):
        meta.append(subject["rank"])
    if subject.get("collection"):
        meta.append(f"收藏：{subject['collection']}")
    if meta:
        head_lines.append(" | ".join(meta))
    if subject.get("tags"):
        head_lines.append(f"标签：{subject['tags']}")
    head_lines.append(f"Bangumi ID：{subject.get('id')}")

    chunks = ["\n".join(head_lines)]
    chunks.append(section("简介", to_text(subject.get("summary"))))

    episodes = data.get("episodes") or []
    if episodes:
        lines = []
        for ep in episodes:
            sort_no = ep.get("sort")
            prefix = f"第{int(sort_no)}话" if isinstance(sort_no, (int, float)) else "特别篇"
            name = ep.get("name") or ep.get("name_jp") or ""
            date = f"（{ep['airdate']}）" if ep.get("airdate") else ""
            lines.append(f"{prefix} {name}{date}".strip())
        chunks.append(section(f"剧集（前 {len(lines)} 集）", "\n".join(lines)))

    characters = data.get("characters") or []
    if characters:
        lines = []
        for ch in characters:
            actors = f"（CV：{'、'.join(ch['actors'])}）" if ch.get("actors") else ""
            relation = f"[{ch['relation']}]" if ch.get("relation") else ""
            lines.append(f"{ch.get('name', '')}{relation}{actors}")
        chunks.append(section("主要角色", "\n".join(lines)))

    persons = data.get("persons") or []
    if persons:
        lines = []
        for person in persons:
            relation = f"[{person['relation']}]" if person.get("relation") else ""
            lines.append(f"{person.get('name', '')}{relation}")
        chunks.append(section("制作人员", "\n".join(lines)))

    if subject.get("url"):
        chunks.append(f"链接：{subject['url']}")
    return join_sections(*chunks)


def format_episodes(subject: dict, episodes: list[dict]) -> str:
    """格式化剧集列表。"""
    title = (subject or {}).get("name_cn") or (subject or {}).get("name") or "该条目"
    if not episodes:
        return f"《{title}》暂无剧集信息。"
    lines = [f"《{title}》剧集列表（共 {len(episodes)} 条）：", ""]
    for ep in episodes:
        sort_no = ep.get("sort")
        prefix = f"第{int(sort_no)}话" if isinstance(sort_no, (int, float)) else "SP"
        name = ep.get("name") or ep.get("name_jp") or ""
        date = f"  {ep['airdate']}" if ep.get("airdate") else ""
        duration = f"  {ep['duration']}" if ep.get("duration") else ""
        lines.append(f"{prefix} {name}{date}{duration}".rstrip())
    return "\n".join(lines)


def format_characters(subject: dict, characters: list[dict]) -> str:
    """格式化角色+声优列表。"""
    title = (subject or {}).get("name_cn") or (subject or {}).get("name") or "该条目"
    if not characters:
        return f"《{title}》暂无角色信息。"
    lines = [f"《{title}》角色列表（{len(characters)} 位，按官方顺序）：", ""]
    for ch in characters:
        actors = f"（CV：{'、'.join(ch['actors'])}）" if ch.get("actors") else ""
        relation = f"[{ch['relation']}]" if ch.get("relation") else ""
        lines.append(f"- {ch.get('name', '')}{relation}{actors}")
    return "\n".join(lines)


def format_persons(subject: dict, persons: list[dict]) -> str:
    """格式化制作人员列表。"""
    title = (subject or {}).get("name_cn") or (subject or {}).get("name") or "该条目"
    if not persons:
        return f"《{title}》暂无制作人员信息。"
    lines = [f"《{title}》制作人员（{len(persons)} 位）：", ""]
    for person in persons:
        relation = f"[{person['relation']}]" if person.get("relation") else ""
        lines.append(f"- {person.get('name', '')}{relation}")
    return "\n".join(lines)


def format_related(subject: dict, related: list[dict]) -> str:
    """格式化关联条目。"""
    title = (subject or {}).get("name_cn") or (subject or {}).get("name") or "该条目"
    if not related:
        return f"《{title}》暂无关联条目。"
    lines = [f"《{title}》关联条目（{len(related)} 个）：", ""]
    for item in related:
        relation = f"[{item['relation']}] " if item.get("relation") else ""
        lines.append(
            f"- {relation}{item.get('name', '')}（{item.get('type', '')}，ID {item.get('id')}）"
        )
    return "\n".join(lines)


def resolve_weekday(value: Any) -> int | None:
    """把「星期三 / 周三 / 3」解析为 Bangumi 的 weekday_id(1-7)，无法识别返回 None。"""
    if value in (None, "", "全部", "all"):
        return None
    text = to_text(value).strip()
    number = parse_ascii_int(text)
    if number is not None:
        return number if number in WEEKDAY_NAMES else None
    for key, name in WEEKDAY_NAMES.items():
        if text in (name, name.replace("星期", "周"), str(key)):
            return key
    return None


def format_calendar(days: list[dict], weekday: Any = None, *, max_items: int | None = None) -> str:
    """格式化每日放送，可指定星期；max_items 限制总条数（与图卡一致，避免文本刷屏）。"""
    if not days:
        return "暂无每日放送数据。"
    target_id = resolve_weekday(weekday)
    selected: list[tuple[dict, list[dict]]] = []
    for day in days:
        if target_id is not None and day.get("weekday_id") != target_id:
            continue
        items = [item for item in (day.get("items") or []) if isinstance(item, dict)]
        selected.append((day, items))
    total_items = sum(len(items) for _day, items in selected)
    limit = max_items if isinstance(max_items, int) and max_items > 0 else None
    lines: list[str] = []
    remaining = limit
    for day, items in selected:
        if limit is not None:
            if remaining <= 0:
                break
            shown = items[:remaining]
            remaining -= len(shown)
        else:
            shown = items
        if limit is not None and not shown:
            continue
        lines.append(f"{day.get('weekday', '')} 更新（{len(items)} 部）")
        for item in shown:
            rating = f"  {item['rating']}" if item.get("rating") else ""
            date = f"  {item['air_date']}" if item.get("air_date") else ""
            lines.append(f"- {item.get('name', '')}（ID {item.get('id')}）{date}{rating}")
        lines.append("")
    if not lines:
        return f"没有找到{weekday}的放送数据。"
    if limit is not None and total_items > limit:
        lines.append(f"（还有 {total_items - limit} 部未显示；可指定星期缩小范围）")
    return "\n".join(lines).strip()


def format_person_detail(person: dict) -> str:
    """格式化人物详情。"""
    lines = [f"人物：{person.get('name', '')}（Bangumi ID {person.get('id')}）"]
    meta = []
    if person.get("gender"):
        meta.append(f"性别：{person['gender']}")
    if person.get("birthday"):
        meta.append(f"生日：{person['birthday']}")
    if person.get("career"):
        meta.append(f"职业：{person['career']}")
    if meta:
        lines.append(" | ".join(meta))
    chunks = ["\n".join(lines)]
    chunks.append(section("简介", to_text(person.get("summary"))))
    if person.get("url"):
        chunks.append(f"链接：{person['url']}")
    return join_sections(*chunks)


def format_character_detail(character: dict) -> str:
    """格式化角色详情。"""
    lines = [f"角色：{character.get('name', '')}（Bangumi ID {character.get('id')}）"]
    meta = []
    if character.get("gender"):
        meta.append(f"性别：{character['gender']}")
    if character.get("birthday"):
        meta.append(f"生日：{character['birthday']}")
    if meta:
        lines.append(" | ".join(meta))
    chunks = ["\n".join(lines)]
    chunks.append(section("简介", to_text(character.get("summary"))))
    if character.get("url"):
        chunks.append(f"链接：{character['url']}")
    return join_sections(*chunks)


def format_person_subjects(subjects: list[dict], *, name: str = "", kind: str = "person") -> str:
    """格式化人物参与作品 / 角色登场作品。"""
    heading = "角色登场作品" if kind == "character" else "人物参与作品"
    if not subjects:
        return f"{heading}：{name or '该条目'} 暂无作品记录。"
    lines = [f"{heading}：{name}（显示 {len(subjects)} 部）", ""]
    for index, item in enumerate(subjects, start=1):
        bits = []
        if item.get("staff"):
            bits.append(to_text(item["staff"]))
        if item.get("type"):
            bits.append(to_text(item["type"]))
        suffix = (
            f"（{'，'.join(bits)}，ID {item.get('id')}）" if bits else f"（ID {item.get('id')}）"
        )
        lines.append(f"{index}. 《{to_text(item.get('name'))}》{suffix}")
    return "\n".join(lines)


def format_ranking(items: Iterable[dict], weekday: Any = None) -> str:
    """占位：保留给扩展（当前未使用）。"""
    return normalize("\n".join(to_text(i) for i in items))
