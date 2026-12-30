"""图片卡片渲染器。

实现要点（参考 astrbot_plugin_bilibili 等高质量插件）
----------------------------------------------------
1. 模板以独立 HTML 文件存放，启动时读入内存，避免每轮读盘；
2. 调用 ``Star.html_render(tmpl=..., data=..., return_url=False, options=...)``
   拿到**本地文件路径**，再用 ``event.image_result(path)`` 发送；
3. 卡内图片**下载后内嵌 base64**，渲染服务无需联网抓图（避免 T2I 容器网络受限）；
4. 渲染失败（例如 AstrBot 使用 local/Pillow 策略时不支持 HTML 模板）
   返回 ``None``，由调用方降级为文本，插件不会因此报错。
"""

from __future__ import annotations

import base64
import os
from typing import Any

from astrbot.api import logger

from .http import HttpClient

LOG_PREFIX = "[冻鳗]"

# 卡片类型 -> 模板文件
TEMPLATE_FILES = {
    "subject": "card_subject.html",
    "moegirl": "card_moegirl.html",
    "options": "card_options.html",
    "quiz": "card_quiz.html",
    "digest": "card_digest.html",
    "profile": "card_profile.html",
    "guide": "card_guide.html",
    "compare": "card_compare.html",
    "image_search": "card_image_search.html",
    "schedule": "card_schedule.html",
    "season": "card_season.html",
    "recommend": "card_recommend.html",
    "works": "card_works.html",
    "episodes": "card_episodes.html",
    "characters": "card_characters.html",
    "related": "card_related.html",
    "entity": "card_entity.html",
    "shelf": "card_shelf.html",
}

# html_render 的截图选项（remote T2I 服务支持这些键）
# - viewport_width 与模板 <meta name="viewport"> 一致，避免画布比卡片宽导致右侧大片留白；
# - viewport_height=1 + full_page，让截图高度贴合内容，避免底部空白。
DEFAULT_OPTIONS = {
    "full_page": True,
    "viewport_width": 820,
    "viewport_height": 1,
    "type": "jpeg",
    "scale": "device",
    "device_scale_factor_level": "high",
}


def _is_image(data: bytes) -> str:
    """根据魔数判断图片类型，返回 MIME；不是图片返回空串。"""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"GIF":
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


class CardRenderer:
    """把卡片数据渲染成图片。"""

    def __init__(
        self,
        star: Any,
        http: HttpClient,
        template_dir: str,
        *,
        quality: int = 92,
        show_cover: bool = True,
        max_cover_width: int = 460,
    ) -> None:
        self.star = star
        self.http = http
        self.template_dir = template_dir
        self.quality = max(40, min(100, int(quality)))
        self.show_cover = bool(show_cover)
        self.max_cover_width = max(120, int(max_cover_width))
        self._templates: dict[str, str] = {}
        self._image_cache: dict[str, str] = {}
        self._warned = False

    # ----------------------------------------------------------------- 模板
    def _template(self, kind: str) -> str:
        filename = TEMPLATE_FILES.get(kind)
        if not filename:
            raise ValueError(f"未知卡片类型: {kind}")
        cached = self._templates.get(filename)
        if cached is not None:
            return cached
        path = os.path.join(self.template_dir, filename)
        with open(path, encoding="utf-8") as handle:
            content = handle.read()
        self._templates[filename] = content
        return content

    def reload_templates(self) -> None:
        """清空模板缓存（模板文件改动后调用）。"""
        self._templates.clear()

    # ----------------------------------------------------------------- 图片
    async def image_uri(self, url: str, *, max_width: int | None = None) -> str:
        """下载图片并编码为 data URI；失败返回空串。

        ``max_width`` 可按用途覆盖缩放宽度（例如候选卡缩略图只需 260px）。
        """
        url = (url or "").strip()
        if not url or not self.show_cover:
            return ""
        width = max(80, int(max_width or self.max_cover_width))
        cache_key = f"{width}|{url}"
        cached = self._image_cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            data = await self.http.get_bytes(url, max_size=8 * 1024 * 1024)
        except Exception as exc:  # noqa: BLE001 - 图片失败不影响整卡
            logger.debug(f"{LOG_PREFIX} 卡片配图下载失败 {url}: {exc}")
            return ""
        uri = self._encode(data, max_width=width)
        if uri:
            if len(self._image_cache) > 48:
                self._image_cache.clear()
            self._image_cache[cache_key] = uri
        return uri

    def _encode(self, data: bytes, *, max_width: int | None = None) -> str:
        """压缩（若可用）并编码为 data URI。"""
        mime = _is_image(data)
        if not mime:
            return ""
        width_limit = max(80, int(max_width or self.max_cover_width))
        try:  # 有 Pillow 时统一缩放并转 JPEG，显著减小 payload
            from io import BytesIO

            from PIL import Image

            with Image.open(BytesIO(data)) as img:
                img = img.convert("RGB")
                if img.width > width_limit:
                    ratio = width_limit / float(img.width)
                    img = img.resize((width_limit, max(1, int(img.height * ratio))))
                buffer = BytesIO()
                # 卡片内封面按 2x 缩放显示，q80 足够清晰且显著减小 POST 体积
                img.save(buffer, format="JPEG", quality=80, optimize=True)
                payload = buffer.getvalue()
            encoded = base64.b64encode(payload).decode("ascii")
            return f"data:image/jpeg;base64,{encoded}"
        except Exception:  # pragma: no cover - Pillow 缺失或解码失败时退回原图
            encoded = base64.b64encode(data).decode("ascii")
            return f"data:{mime};base64,{encoded}"

    def bytes_uri(self, data: bytes, *, max_width: int | None = None) -> str:
        """把内存中的图片字节编码为 data URI（如以图搜番的用户截图）。

        与 :meth:`image_uri` 共用缩放/压缩逻辑；``show_cover`` 关闭时返回空串。
        """
        if not data or not self.show_cover:
            return ""
        try:
            return self._encode(data, max_width=max_width)
        except Exception as exc:  # noqa: BLE001 - 缩略图失败不影响整卡
            logger.debug(f"{LOG_PREFIX} 内存图片编码失败: {exc}")
            return ""

    async def pixelated_uri(self, url: str, *, blocks: int, max_width: int = 420) -> str:
        """下载封面并按 ``blocks`` 宽度做像素化，返回 data URI。

        用于猜番：先展示低分辨率像素图，答错后再逐步增加像素宽度。
        无 Pillow 或图片下载失败时返回空串，由调用方改用 CSS 模糊兜底。
        """
        raw = (url or "").strip()
        if not raw or not self.show_cover:
            return ""
        if not raw.startswith(("http://", "https://", "data:image/")):
            return ""
        count = max(4, min(160, int(blocks or 0)))
        width = max(80, int(max_width or self.max_cover_width))
        cache_key = f"px|{count}|{width}|{raw}"
        cached = self._image_cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            if raw.startswith("data:image/"):
                data = base64.b64decode(raw.partition(",")[2])
            else:
                data = await self.http.get_bytes(raw, max_size=8 * 1024 * 1024)
        except Exception as exc:  # noqa: BLE001 - 像素图失败不影响整卡
            logger.debug(f"{LOG_PREFIX} 猜番封面下载失败 {raw}: {exc}")
            return ""
        uri = self._encode_pixelated(data, blocks=count, max_width=width)
        if uri:
            if len(self._image_cache) > 48:
                self._image_cache.clear()
            self._image_cache[cache_key] = uri
        return uri

    def _encode_pixelated(self, data: bytes, *, blocks: int, max_width: int) -> str:
        """把图片缩放为低分辨率色块再用最近邻放大，得到清晰像素风。"""
        mime = _is_image(data)
        if not mime:
            return ""
        try:
            from io import BytesIO

            from PIL import Image

            count = max(4, min(160, int(blocks or 0)))
            width = max(80, int(max_width or self.max_cover_width))
            with Image.open(BytesIO(data)) as img:
                img = img.convert("RGB")
                height = max(1, int(round(width * img.height / img.width)))
                small_h = max(1, int(round(count * img.height / img.width)))
                small = img.resize((count, small_h), Image.Resampling.BOX)
                upscaled = small.resize((width, height), Image.Resampling.NEAREST)
                buffer = BytesIO()
                upscaled.save(buffer, format="JPEG", quality=88, optimize=True)
                payload = buffer.getvalue()
            encoded = base64.b64encode(payload).decode("ascii")
            return f"data:image/jpeg;base64,{encoded}"
        except Exception:  # pragma: no cover - Pillow 缺失时由 CSS 模糊兜底
            return ""

    # ----------------------------------------------------------------- 渲染
    async def render(self, kind: str, card: dict) -> str | None:
        """渲染卡片，成功返回本地图片路径，失败返回 None。"""
        try:
            tmpl = self._template(kind)
        except Exception as exc:  # noqa: BLE001
            logger.error(f"{LOG_PREFIX} 读取卡片模板失败（{kind}）: {exc}")
            return None

        options = dict(DEFAULT_OPTIONS)
        options["quality"] = self.quality

        try:
            output = await self.star.html_render(
                tmpl=tmpl,
                data={"card": card},
                return_url=False,
                options=options,
            )
        except Exception as exc:  # noqa: BLE001 - 交由调用方降级
            if not self._warned:
                self._warned = True
                logger.warning(
                    f"{LOG_PREFIX} 图片卡片渲染不可用，将自动改用文本输出: {exc}\n"
                    "  提示：图片卡片需要 AstrBot 使用 remote（自建 T2I 服务）渲染策略；"
                    "local/Pillow 策略不支持 HTML 模板。"
                )
            else:
                logger.debug(f"{LOG_PREFIX} 卡片渲染失败: {exc}")
            return None

        if not output:
            return None
        if isinstance(output, str) and os.path.exists(output) and os.path.getsize(output) > 1024:
            return output
        # 某些实现会返回 URL 或已上传的地址
        if isinstance(output, str) and output.startswith(("http://", "https://")):
            return output
        logger.debug(f"{LOG_PREFIX} 卡片渲染输出无效: {output!r}")
        return None
