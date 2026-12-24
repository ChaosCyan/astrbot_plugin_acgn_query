"""公共工具：文本处理与结果格式化。"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable, Sequence
from typing import Any

_WS_RE = re.compile(r"[ \t\u3000]+")
_BLANK_RE = re.compile(r"\n{3,}")
_TAG_RE = re.compile(r"<[^>]+>")


def to_text(value: Any) -> str:
    """把任意值安全地转换为字符串。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def strip_html(raw: str) -> str:
    """去掉 HTML 标签并反转义实体。"""
    if not raw:
        return ""
    return html.unescape(_TAG_RE.sub("", raw))


def normalize(text: str) -> str:
    """压缩空白，保持段落结构，便于在聊天窗口展示。"""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _WS_RE.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = _BLANK_RE.sub("\n\n", text)
    return text.strip()


def truncate(text: str, limit: int, note: str = "……（内容过长，已截断）") -> str:
    """按字符数截断文本，并附带说明。"""
    text = normalize(text)
    if limit <= 0 or len(text) <= limit:
        return text
    return f"{text[:limit].rstrip()}{note}"


def pick(mapping: Any, *keys: str, default: Any = None) -> Any:
    """从字典中按顺序取第一个存在且非空的键值。"""
    if not isinstance(mapping, dict):
        return default
    for key in keys:
        value = mapping.get(key)
        if value not in (None, "", [], {}):
            return value
    return default


def join_tags(tags: Sequence[Any], limit: int = 12) -> str:
    """把 Bangumi 的 tags 数组格式化为一行文本。"""
    names: list[str] = []
    for item in tags or []:
        if isinstance(item, dict):
            name = to_text(item.get("name")).strip()
        else:
            name = to_text(item).strip()
        if name and name not in names:
            names.append(name)
        if len(names) >= limit:
            break
    return "、".join(names)


def format_rating(rating: Any) -> str:
    """格式化 Bangumi 评分信息。"""
    if not isinstance(rating, dict):
        return ""
    score = rating.get("score")
    total = rating.get("total")
    if score in (None, 0) and not total:
        return ""
    parts: list[str] = []
    if score:
        try:
            parts.append(f"{float(score):.1f} 分")
        except (TypeError, ValueError):
            parts.append(f"{score} 分")
    if total:
        parts.append(f"{total} 人评分")
    return " / ".join(parts)


def format_rank(rank: Any) -> str:
    """格式化 Bangumi 排名。"""
    try:
        rank_int = int(rank)
    except (TypeError, ValueError):
        return ""
    return f"排名 #{rank_int}" if rank_int > 0 else ""


def bullet_list(items: Iterable[str], limit: int = 20) -> str:
    """生成 '-' 开头的列表文本。"""
    lines: list[str] = []
    for index, item in enumerate(items):
        if index >= limit:
            break
        item = to_text(item).strip()
        if item:
            lines.append(f"- {item}")
    return "\n".join(lines)


def section(title: str, body: str) -> str:
    """拼接一个带标题的段落；body 为空时返回空串。"""
    body = to_text(body).strip()
    if not body:
        return ""
    return f"【{title}】\n{body}"


def join_sections(*chunks: str) -> str:
    """用空行拼接多个段落，自动忽略空段。"""
    return "\n\n".join(chunk.strip() for chunk in chunks if chunk and chunk.strip())


def clamp(value: Any, low: int, high: int, default: int) -> int:
    """把配置值约束到合法区间。"""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def parse_ascii_int(value: Any, default: int | None = None) -> int | None:
    """安全解析十进制整数：仅接受可选符号 + ASCII 数字。

    ``str.isdigit()`` 对 ``²``、``①`` 等也为 True，直接 ``int()`` 会抛
    ValueError；统一用本函数，非法时返回 ``default``。
    """
    text = to_text(value).strip()
    if not text:
        return default
    body = text[1:] if text[:1] in ("+", "-") else text
    if not body or not body.isascii() or not body.isdecimal():
        return default
    try:
        return int(text, 10)
    except ValueError:
        return default
