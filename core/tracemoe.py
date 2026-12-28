"""trace.moe 以图搜番客户端（匿名公共接口，配额约 100 次/24h/IP）。

上传截图（multipart ``file``）→ trace.moe 返回最可能的动画场景：
AniList 作品、集数、时间点、相似度、预览图。这里做安全过滤（跳过成人条目）与
结构化整理，供指令/卡片使用。
"""

from __future__ import annotations

import time
import urllib.parse
from typing import Any

from .http import HttpClient, HttpError
from .utils import parse_ascii_int, to_text

TRACEMOE_API = "https://api.trace.moe"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
PREVIEW_SIZES = ("s", "m", "l")


def sniff_image_type(data: bytes) -> tuple[str, str]:
    """根据文件头判断图片类型，返回 (filename, content_type)。"""
    if data.startswith(b"\xff\xd8\xff"):
        return "image.jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image.png", "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image.gif", "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image.webp", "image/webp"
    return "image.jpg", "image/jpeg"


def preview_image_url(url: Any, size: str = "l") -> str:
    """把 trace.moe 的命中帧预览地址调整为指定尺寸（s=160 / m=320 / l=640）。"""
    raw = to_text(url).strip()
    if not raw or size not in PREVIEW_SIZES:
        return raw
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return raw
    if parsed.netloc.lower() not in ("api.trace.moe", "media.trace.moe"):
        return raw
    if not parsed.path.startswith("/image/"):
        return raw
    query = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
    query["size"] = size
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(query), "")
    )


def _normalize_match(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    anilist = raw.get("anilist")
    anilist_id: Any = None
    mal_id: Any = None
    title = ""
    title_english = ""
    title_romaji = ""
    title_native = ""
    synonyms: list[str] = []
    is_adult = False
    site_url = ""
    if isinstance(anilist, dict):
        anilist_id = anilist.get("id")
        mal_id = anilist.get("idMal")
        titles = anilist.get("title") or {}
        title_english = to_text(titles.get("english"))
        title_romaji = to_text(titles.get("romaji"))
        title_native = to_text(titles.get("native"))
        synonyms = [
            to_text(item).strip()
            for item in (anilist.get("synonyms") or [])
            if to_text(item).strip()
        ]
        title = title_english or title_romaji or title_native or f"AniList #{anilist_id}"
        is_adult = bool(anilist.get("isAdult"))
        site_url = to_text(anilist.get("siteUrl")) or (
            f"https://anilist.co/anime/{anilist_id}" if anilist_id else ""
        )
    elif isinstance(anilist, (int, str)) and parse_ascii_int(anilist) is not None:
        anilist_id = parse_ascii_int(anilist)
        title = f"AniList #{anilist_id}"
        site_url = f"https://anilist.co/anime/{anilist_id}"
    try:
        similarity = float(raw.get("similarity") or 0.0)
    except (TypeError, ValueError):
        similarity = 0.0
    episode = raw.get("episode")
    return {
        "anilist_id": anilist_id,
        "mal_id": mal_id,
        "title": title,
        "title_english": title_english,
        "title_romaji": title_romaji,
        "title_native": title_native,
        "synonyms": synonyms,
        "is_adult": is_adult,
        "site_url": site_url,
        "similarity": similarity,
        "episode": episode,
        "from_time": raw.get("from"),
        "to_time": raw.get("to"),
        "at_time": raw.get("at"),
        "image": to_text(raw.get("image")),
        "video": to_text(raw.get("video")),
        "filename": to_text(raw.get("filename")),
    }


class TraceMoeClient:
    """trace.moe 以图搜番。"""

    def __init__(self, http: HttpClient, *, api_base: str = TRACEMOE_API) -> None:
        self.http = http
        self.api_base = (api_base or TRACEMOE_API).rstrip("/")

    async def me(self) -> dict[str, Any]:
        """查询当前配额（也用于 Dashboard 连通性检测）。"""
        payload = await self.http.get_json(f"{self.api_base}/me", cache_key=None)
        if not isinstance(payload, dict):
            raise HttpError("trace.moe 配额响应格式异常")
        return {
            "quota": payload.get("quota"),
            "quota_used": payload.get("quotaUsed"),
            "priority": payload.get("priority"),
        }

    async def search_image(
        self,
        data: bytes,
        *,
        filename: str = "",
        content_type: str = "",
        max_results: int = 3,
        min_similarity: float = 0.0,
    ) -> dict[str, Any]:
        """上传截图并返回整理后的匹配结果与配额。"""
        if not data:
            raise HttpError("图片内容为空")
        if len(data) > MAX_IMAGE_BYTES:
            raise HttpError(f"图片过大（>{MAX_IMAGE_BYTES // (1024 * 1024)}MB），请压缩后再试")
        sniffed_name, sniffed_type = sniff_image_type(data)
        payload = await self.http.post_multipart(
            f"{self.api_base}/search?anilistInfo=1&cutBorders=1",
            files={
                "file": (
                    filename or sniffed_name,
                    data,
                    content_type or sniffed_type,
                )
            },
            cache_key=None,
        )
        if not isinstance(payload, dict):
            raise HttpError("trace.moe 搜索响应格式异常")
        if payload.get("error"):
            raise HttpError(f"trace.moe：{payload['error']}")
        raw_result = payload.get("result")
        rows: list[Any] = []
        if isinstance(raw_result, list):
            # 单图搜索通常返回 [match, ...]；多图搜索可能是嵌套列表
            if raw_result and isinstance(raw_result[0], list):
                for group in raw_result:
                    if isinstance(group, list):
                        rows.extend(group)
            else:
                rows = raw_result
        elif isinstance(raw_result, dict):
            rows = [raw_result]

        matches: list[dict[str, Any]] = []
        for raw in rows:
            match = _normalize_match(raw)
            if match is None or match["is_adult"]:
                continue
            if match["similarity"] < min_similarity:
                continue
            matches.append(match)
        matches.sort(key=lambda item: item["similarity"], reverse=True)
        return {
            "matches": matches[: max(1, int(max_results))],
            "quota": payload.get("quota"),
            "quota_used": payload.get("quotaUsed"),
            "frame_count": payload.get("frameCount"),
            "fetched_at": time.time(),
        }


__all__ = [
    "TRACEMOE_API",
    "TraceMoeClient",
    "preview_image_url",
    "sniff_image_type",
]
