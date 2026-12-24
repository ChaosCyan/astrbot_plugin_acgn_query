"""群聊互动小游戏：猜番出题的纯逻辑（便于离线测试）。"""

from __future__ import annotations

import random
from typing import Any

from .utils import parse_ascii_int, to_text

LETTERS = "ABCDEFGH"


def subject_title(item: dict[str, Any]) -> str:
    """Bangumi brief 的展示标题（中文优先）。"""
    return to_text(item.get("name_cn")).strip() or to_text(item.get("name")).strip()


def build_hint(item: dict[str, Any]) -> str:
    """不直接暴露标题的提示：年份 / 集数 / 评分 / 标签。"""
    bits: list[str] = []
    date = to_text(item.get("date"))
    if len(date) >= 4 and date[:4].isdigit():
        bits.append(f"{date[:4]} 年")
    eps = item.get("eps_count") or item.get("eps")
    try:
        if eps and int(eps) > 0:
            bits.append(f"{int(eps)} 集")
    except (TypeError, ValueError):
        pass
    rating = to_text(item.get("rating"))
    if rating:
        bits.append(rating.split("/")[0].strip())
    tags = to_text(item.get("tags"))
    if tags:
        compact = "、".join(tag.strip() for tag in tags.split("、")[:4] if tag.strip())
        if compact:
            bits.append(f"标签：{compact}")
    return " ｜ ".join(bits)


def build_quiz(
    pool: list[dict[str, Any]],
    *,
    rng: random.Random | None = None,
    option_count: int = 4,
) -> dict[str, Any] | None:
    """从作品池里出一道 4 选 1 猜番题；池子不足返回 None。"""
    randomizer = rng or random
    candidates: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    for item in pool or []:
        if not isinstance(item, dict):
            continue
        title = subject_title(item)
        if not title or not item.get("id") or title in seen_titles:
            continue
        if not item.get("image") and not item.get("cover"):
            continue
        seen_titles.add(title)
        candidates.append(item)
    if len(candidates) < option_count:
        return None
    answer = randomizer.choice(candidates)
    answer_title = subject_title(answer)
    others = [item for item in candidates if subject_title(item) != answer_title]
    randomizer.shuffle(others)
    options = [answer_title] + [subject_title(item) for item in others[: option_count - 1]]
    randomizer.shuffle(options)
    return {
        "item": answer,
        "subject_id": answer.get("id"),
        "title": answer_title,
        "options": options,
        "answer_index": options.index(answer_title),
        "hint": build_hint(answer),
    }


def parse_choice(text: Any, option_count: int = 4) -> int | None:
    """解析作答：A-D / a-d / 1-4 → 0-based 索引；非法返回 None。"""
    raw = to_text(text).strip()
    if not raw:
        return None
    letter = raw[0].upper()
    if letter in LETTERS and len(raw) == 1:
        index = LETTERS.index(letter)
        return index if index < option_count else None
    number = parse_ascii_int(raw)
    if number is not None:
        index = number - 1
        return index if 0 <= index < option_count else None
    return None


__all__ = ["LETTERS", "build_hint", "build_quiz", "parse_choice", "subject_title"]
