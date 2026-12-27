"""AniList GraphQL 客户端（匿名公共接口，无 API Key）。

用于补足 Bangumi 之外的第二个评分/发现源：
- 多站评分对比（Bangumi × AniList）；
- 本季新番（seasonal，按热度）；
- 相似作品推荐（recommendations）；
- 英文/罗马音搜索与跨站标题匹配。

所有内容默认 ``isAdult: false``；GraphQL 错误统一转成 ``HttpError`` 以便走插件日志。
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from .http import HttpClient, HttpError
from .utils import clamp, to_text

ANILIST_API = "https://graphql.anilist.co"

_MEDIA_FIELDS = """
  id
  title { romaji english native }
  synonyms
  averageScore
  meanScore
  episodes
  format
  status
  season
  seasonYear
  genres
  isAdult
  siteUrl
  popularity
  favourites
  description(asHtml: false)
  duration
  source
  startDate { year month day }
  endDate { year month day }
  tags { name rank isMediaSpoiler }
  coverImage { extraLarge large medium color }
  studios(isMain: true) { nodes { name } }
  nextAiringEpisode { episode airingAt }
"""

_SEARCH_QUERY = (
    """
query ($search: String, $type: MediaType, $perPage: Int) {
  Page(perPage: $perPage) {
    media(search: $search, type: $type, isAdult: false, sort: SEARCH_MATCH) {
"""
    + _MEDIA_FIELDS
    + """
    }
  }
}
"""
)

_SEASONAL_QUERY = (
    """
query ($season: MediaSeason, $year: Int, $perPage: Int) {
  Page(perPage: $perPage) {
    media(
      season: $season, seasonYear: $year, type: ANIME,
      sort: POPULARITY_DESC, isAdult: false
    ) {
"""
    + _MEDIA_FIELDS
    + """
    }
  }
}
"""
)

_GET_BY_ID_QUERY = (
    """
query ($id: Int) {
  Media(id: $id, type: ANIME) {
"""
    + _MEDIA_FIELDS
    + """
  }
}
"""
)

_RECOMMENDATIONS_QUERY = """
query ($id: Int, $perPage: Int) {
  Media(id: $id) {
    id
    title { romaji english native }
    recommendations(sort: RATING_DESC, perPage: $perPage) {
      nodes {
        rating
        mediaRecommendation {
          id
          type
          title { romaji english native }
          averageScore
          episodes
          format
          seasonYear
          isAdult
          siteUrl
          coverImage { medium }
        }
      }
    }
  }
}
"""

SEASON_NAMES = ("WINTER", "SPRING", "SUMMER", "FALL")


def current_season(now: dt.datetime | None = None) -> tuple[str, int]:
    """按月份给出 AniList 当前季度与年份。"""
    moment = now or dt.datetime.now()
    month = moment.month
    if month in (1, 2, 3):
        return "WINTER", moment.year
    if month in (4, 5, 6):
        return "SPRING", moment.year
    if month in (7, 8, 9):
        return "SUMMER", moment.year
    return "FALL", moment.year


def _normalize_media(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not raw.get("id"):
        return None
    title = raw.get("title") or {}
    english = to_text(title.get("english"))
    romaji = to_text(title.get("romaji"))
    native = to_text(title.get("native"))
    display = english or romaji or native or f"AniList #{raw.get('id')}"
    studios = []
    for node in (raw.get("studios") or {}).get("nodes") or []:
        if isinstance(node, dict) and node.get("name"):
            studios.append(to_text(node["name"]))
    next_airing = raw.get("nextAiringEpisode")
    if isinstance(next_airing, dict) and next_airing.get("airingAt"):
        next_airing = {
            "episode": next_airing.get("episode"),
            "airing_at": int(next_airing["airingAt"]),
        }
    else:
        next_airing = None

    def _date_text(value: Any) -> str:
        if not isinstance(value, dict):
            return ""
        year, month, day = value.get("year"), value.get("month"), value.get("day")
        if not year:
            return ""
        if month and day:
            return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
        if month:
            return f"{int(year):04d}-{int(month):02d}"
        return str(year)

    raw_tags = []
    for tag in raw.get("tags") or []:
        if not isinstance(tag, dict) or not tag.get("name") or tag.get("isMediaSpoiler"):
            continue
        raw_tags.append((int(tag.get("rank") or 0), to_text(tag["name"])))
    raw_tags.sort(key=lambda item: -item[0])
    start_text = _date_text(raw.get("startDate"))
    cover_image = raw.get("coverImage") if isinstance(raw.get("coverImage"), dict) else {}
    start_raw = raw.get("startDate") if isinstance(raw.get("startDate"), dict) else {}
    return {
        "id": raw.get("id"),
        "type": to_text(raw.get("type")) or "ANIME",
        "title": display,
        "title_english": english,
        "title_romaji": romaji,
        "title_native": native,
        "synonyms": [to_text(item) for item in (raw.get("synonyms") or []) if item],
        "score": raw.get("averageScore"),
        "mean_score": raw.get("meanScore"),
        "episodes": raw.get("episodes"),
        "format": to_text(raw.get("format")),
        "status": to_text(raw.get("status")),
        "season": to_text(raw.get("season")),
        "season_year": raw.get("seasonYear"),
        "genres": [to_text(item) for item in (raw.get("genres") or []) if item],
        "is_adult": bool(raw.get("isAdult")),
        "site_url": to_text(raw.get("siteUrl")) or f"https://anilist.co/anime/{raw.get('id')}",
        "cover": to_text(cover_image.get("medium")),
        "cover_large": to_text(cover_image.get("extraLarge"))
        or to_text(cover_image.get("large"))
        or to_text(cover_image.get("medium")),
        "cover_color": to_text(cover_image.get("color")),
        "popularity": raw.get("popularity"),
        "favourites": raw.get("favourites"),
        "description": to_text(raw.get("description")),
        "tags": [name for _rank, name in raw_tags[:12]],
        "start_date": start_text,
        "start_year": start_raw.get("year"),
        "end_date": _date_text(raw.get("endDate")),
        "duration": raw.get("duration"),
        "source": to_text(raw.get("source")),
        "studios": studios,
        "next_airing": next_airing,
    }


def _norm_title(text: str) -> str:
    return "".join(ch for ch in to_text(text).lower() if ch.isalnum())


def pick_best_media(
    candidates: list[dict[str, Any]], query: str, *, year: int | None = None
) -> dict[str, Any] | None:
    """从 AniList 搜索结果里挑出和 Bangumi 标题/年份最匹配的一条。"""
    if not candidates:
        return None
    q = _norm_title(query)
    if not q:
        return candidates[0]
    best: dict[str, Any] | None = None
    best_score = -1.0
    for media in candidates:
        names = [
            media.get("title"),
            media.get("title_english"),
            media.get("title_romaji"),
            media.get("title_native"),
            *(media.get("synonyms") or []),
        ]
        score = 0.0
        for name in names:
            n = _norm_title(str(name or ""))
            if not n:
                continue
            if n == q:
                score = max(score, 100.0)
            elif n.startswith(q) or q.startswith(n):
                score = max(score, 70.0 + 20.0 * min(len(n), len(q)) / max(len(n), len(q)))
            elif q in n or n in q:
                score = max(score, 50.0)
        if year and media.get("season_year"):
            delta = abs(int(media["season_year"]) - int(year))
            score += max(0.0, 15.0 - 5.0 * delta)
        if score > best_score:
            best_score = score
            best = media
    return best if best_score > 0 else candidates[0]


class AniListClient:
    """AniList GraphQL 匿名客户端。"""

    def __init__(
        self,
        http: HttpClient,
        *,
        api_base: str = ANILIST_API,
        timeout: int | None = None,
    ) -> None:
        self.http = http
        self.api_base = (api_base or ANILIST_API).rstrip("/")
        self.timeout = timeout

    async def _query(
        self,
        query: str,
        variables: dict[str, Any],
        *,
        cache_key: str | None = None,
    ) -> dict[str, Any]:
        payload = await self.http.request(
            "POST",
            self.api_base,
            json_body={"query": query, "variables": variables},
            headers={"Accept": "application/json"},
            cache_key=cache_key,
        )
        if not isinstance(payload, dict):
            raise HttpError("AniList 响应格式异常（非 JSON 对象）")
        errors = payload.get("errors")
        if errors:
            first = errors[0] if isinstance(errors, list) and errors else {}
            message = first.get("message") if isinstance(first, dict) else str(first)
            raise HttpError(f"AniList GraphQL 错误：{message or '未知错误'}")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise HttpError("AniList 响应缺少 data")
        return data

    async def search(
        self, query: str, *, media_type: str = "ANIME", limit: int = 5
    ) -> list[dict[str, Any]]:
        """搜索 AniList 动画/漫画（英文、罗马音、日文标题匹配较好）。"""
        keyword = to_text(query).strip()
        if not keyword:
            return []
        count = clamp(limit, 1, 20, 5)
        data = await self._query(
            _SEARCH_QUERY,
            {"search": keyword, "type": media_type, "perPage": count},
            cache_key=f"anilist:search:{media_type}:{count}:{keyword}",
        )
        rows = ((data.get("Page") or {}).get("media")) or []
        return [media for raw in rows if (media := _normalize_media(raw))]

    async def seasonal(
        self,
        *,
        season: str | None = None,
        year: int | None = None,
        limit: int = 10,
    ) -> tuple[str, int, list[dict[str, Any]]]:
        """本季新番（按 AniList 热度）；不传则取当前季度。"""
        default_season, default_year = current_season()
        season_name = (season or default_season).upper()
        if season_name not in SEASON_NAMES:
            season_name = default_season
        year_value = int(year or default_year)
        count = clamp(limit, 1, 25, 10)
        data = await self._query(
            _SEASONAL_QUERY,
            {"season": season_name, "year": year_value, "perPage": count},
            cache_key=f"anilist:season:{year_value}:{season_name}:{count}",
        )
        rows = ((data.get("Page") or {}).get("media")) or []
        items = [media for raw in rows if (media := _normalize_media(raw))]
        return season_name, year_value, items

    async def get_media(self, media_id: int) -> dict[str, Any] | None:
        """按 AniList ID 取媒体详情。"""
        data = await self._query(
            _GET_BY_ID_QUERY,
            {"id": int(media_id)},
            cache_key=f"anilist:media:{int(media_id)}",
        )
        return _normalize_media(data.get("Media"))

    async def recommendations(self, media_id: int, *, limit: int = 8) -> list[dict[str, Any]]:
        """AniList 相似作品推荐（过滤成人内容）。"""
        count = clamp(limit, 1, 25, 8)
        data = await self._query(
            _RECOMMENDATIONS_QUERY,
            {"id": int(media_id), "perPage": count},
            cache_key=f"anilist:recs:{int(media_id)}:{count}",
        )
        nodes = (((data.get("Media") or {}).get("recommendations") or {}).get("nodes")) or []
        results: list[dict[str, Any]] = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            media = _normalize_media(node.get("mediaRecommendation"))
            if media is None or media.get("is_adult"):
                continue
            media["recommend_rating"] = node.get("rating")
            results.append(media)
            if len(results) >= count:
                break
        return results


__all__ = [
    "ANILIST_API",
    "SEASON_NAMES",
    "AniListClient",
    "current_season",
    "pick_best_media",
]
