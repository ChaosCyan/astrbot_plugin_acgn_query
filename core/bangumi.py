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
import urllib.parse
from collections.abc import Iterable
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
    pick,
    section,
    to_text,
    truncate,
)

# 条目类型编号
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
    if text.isdigit():
        number = int(text)
        return number if number in SUBJECT_TYPE_NAMES else None
    return TYPE_ALIASES.get(text)


def resolve_sort(value: Any) -> str:
    """规范化排序参数。"""
    text = to_text(value).strip().lower()
    return SORT_ALIASES.get(text, "match")


def strip_html_tags(raw: str) -> str:
    """Bangumi 简介中可能内嵌 <br> 等标签。"""
    return to_text(raw).replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")


class BangumiClient:
    """封装 Bangumi v0 API。"""

    # 网关/限流类错误值得重试（Bangumi 走代理时常见 nginx 500/502）
    RETRYABLE_STATUS = {429, 500, 502, 503, 504}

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
    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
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
    ) -> Any:
        """带重试与备用地址的请求。

        - 5xx/429 按指数退避重试 ``retry_times`` 次；
        - 主地址仍失败时尝试 ``fallback_api_base``；
        - 全部失败时抛出**可读**的 HttpError（不再把整页 HTML 丢给用户）。
        """
        last_error: Exception | None = None
        for base in self._bases():
            url = f"{base}{path}"
            for attempt in range(self.retry_times + 1):
                try:
                    if method.upper() == "POST":
                        return await self.http.post_json(
                            url,
                            params=params,
                            json_body=json_body,
                            headers=self._headers(),
                            cache_key=cache_key,
                        )
                    return await self.http.get_json(
                        url,
                        params=params,
                        headers=self._headers(),
                        cache_key=cache_key,
                    )
                except HttpError as exc:
                    last_error = exc
                    status = getattr(exc, "status", None)
                    # 5xx/429 重试；超时/网络错误（status 为 None）只额外重试一次，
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
                    "relation": to_text(item.get("relation")),
                    "type": SUBJECT_TYPE_NAMES.get(item.get("type"), to_text(item.get("type"))),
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
        for item in items:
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
                items.append(
                    {
                        "id": item.get("id"),
                        "name": pick(item, "name_cn", "name", default=""),
                        "air_date": to_text(item.get("air_date")),
                        "rating": format_rating(item.get("rating")),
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
            "birthday": self._format_birthday(item),
            "career": "、".join(to_text(c) for c in (item.get("career") or []) if c),
            "summary": truncate(strip_html_tags(item.get("summary")), self.summary_max_chars),
        }
        if full:
            brief["url"] = f"https://bgm.tv/person/{item.get('id')}"
        return brief

    def _brief_character(self, item: dict, *, full: bool = False) -> dict:
        brief = {
            "id": item.get("id"),
            "name": to_text(item.get("name")),
            "gender": to_text(item.get("gender")),
            "birthday": self._format_birthday(item),
            "summary": truncate(strip_html_tags(item.get("summary")), self.summary_max_chars),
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
    if text.isdigit():
        number = int(text)
        return number if number in WEEKDAY_NAMES else None
    for key, name in WEEKDAY_NAMES.items():
        if text in (name, name.replace("星期", "周"), str(key)):
            return key
    return None


def format_calendar(days: list[dict], weekday: Any = None) -> str:
    """格式化每日放送，可指定星期。"""
    if not days:
        return "暂无每日放送数据。"
    target_id = resolve_weekday(weekday)
    lines: list[str] = []
    for day in days:
        if target_id is not None and day.get("weekday_id") != target_id:
            continue
        header = f"{day.get('weekday', '')} 更新（{len(day.get('items') or [])} 部）"
        lines.append(header)
        for item in day.get("items") or []:
            rating = f"  {item['rating']}" if item.get("rating") else ""
            date = f"  {item['air_date']}" if item.get("air_date") else ""
            lines.append(f"- {item.get('name', '')}（ID {item.get('id')}）{date}{rating}")
        lines.append("")
    if not lines:
        return f"没有找到{weekday}的放送数据。"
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
