"""群聊互动小游戏：像素猜番的纯逻辑（便于离线测试）。

玩法参考 GuessTheGame / ShikiMatch / Anime-Master-Game 等渐进猜图游戏：
不直接展示完整封面，而是从低分辨率像素图开始，答错会揭开更多像素并排除
该选项；提示只给文字线索，但会降低本题得分。
"""

from __future__ import annotations

import random
import re
from typing import Any

from .utils import normalize, parse_ascii_int, to_text

LETTERS = "ABCDEFGH"

# 出题 / 计分参数
QUIZ_STAGES = 3
QUIZ_MAX_ATTEMPTS = 3
QUIZ_HINT_TOTAL = 3
QUIZ_BASE_SCORE = 100
QUIZ_WRONG_PENALTY = 25
QUIZ_HINT_PENALTY = 20
QUIZ_MIN_SCORE = 20

# 第 1/2/3 档像素图的横向像素数（越小越糊）
PIXEL_BLOCKS = (10, 22, 44)
# 无 Pillow 时的 CSS 模糊兜底（像素越大越模糊）
BLUR_FALLBACK = (22, 12, 5)

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def subject_title(item: dict[str, Any]) -> str:
    """Bangumi brief 的展示标题（中文优先）。"""
    return to_text(item.get("name_cn")).strip() or to_text(item.get("name")).strip()


def _plain(text: Any) -> str:
    raw = _HTML_TAG_RE.sub("", to_text(text))
    return normalize(raw).replace("\n", " ")


def _strip_title(text: str, item: dict[str, Any]) -> str:
    """去掉简介里直接出现的作品名，避免线索泄题。"""
    titles = []
    for key in ("name_cn", "name"):
        title = to_text(item.get(key)).strip()
        if len(title) >= 2:
            titles.append(title)
    cleaned = text
    for title in sorted(titles, key=len, reverse=True):
        cleaned = re.sub(re.escape(title), "这部作品", cleaned, flags=re.IGNORECASE)
    return cleaned


def _norm_for_match(text: str) -> str:
    return "".join(ch for ch in to_text(text).lower() if ch.isalnum())


def _tag_leaks_title(tag: str, item: dict[str, Any]) -> bool:
    """标签若包含/被包含于作品标题（如「浪客剑心」「追忆篇」），不能作为线索。"""
    norm = _norm_for_match(tag)
    if not norm:
        return True
    for key in ("name_cn", "name"):
        title = _norm_for_match(to_text(item.get(key)))
        if len(title) >= 2 and (norm in title or title in norm):
            return True
    return False


def _clip_text(text: str, limit: int, ellipsis: str = "……") -> str:
    raw = text.strip()
    if limit <= 0 or len(raw) <= limit:
        return raw
    return raw[:limit].rstrip("，。；、 ") + ellipsis


def build_clues(item: dict[str, Any]) -> list[str]:
    """生成最多 3 条文字线索：基础信息 / 标签评分 / 简介片段。"""
    clues: list[str] = []

    year = ""
    date = to_text(item.get("date")).strip()
    if len(date) >= 4 and date[:4].isdigit():
        year = f"{date[:4]} 年首播"
    eps: Any = item.get("eps_count") or item.get("eps")
    eps_text = ""
    try:
        if eps and int(eps) > 0:
            eps_text = f"{int(eps)} 集"
    except (TypeError, ValueError):
        pass
    platform = to_text(item.get("platform")).strip() or to_text(item.get("type")).strip()
    basic = " · ".join(part for part in (year, eps_text, platform) if part)
    if basic:
        clues.append(basic)

    rating = to_text(item.get("rating")).split("/")[0].strip()
    tags: list[str] = []
    for tag in to_text(item.get("tags")).split("、"):
        tag = tag.strip()
        if not tag or re.match(r"^\d{4}年?$", tag) or _tag_leaks_title(tag, item):
            continue
        if tag not in tags:
            tags.append(tag)
        if len(tags) >= 4:
            break
    tag_text = "、".join(tags)
    second_parts = []
    if rating:
        second_parts.append(rating)
    if tag_text:
        second_parts.append(f"标签：{tag_text}")
    if second_parts:
        clues.append(" ｜ ".join(second_parts))

    summary = _plain(item.get("summary"))
    if summary:
        cleaned = _strip_title(summary, item)
        clues.append(f"简介：{_clip_text(cleaned, 46)}")

    if len(clues) < QUIZ_HINT_TOTAL:
        rank = to_text(item.get("rank")).strip()
        if rank:
            clues.append(f"Bangumi {rank}")
    if len(clues) < QUIZ_HINT_TOTAL:
        kind = to_text(item.get("type")).strip()
        if kind:
            clues.append(f"类型：{kind}")
    return clues[:QUIZ_HINT_TOTAL]


def build_hint(item: dict[str, Any]) -> str:
    """兼容旧调用：返回第一条文字线索。"""
    clues = build_clues(item)
    return clues[0] if clues else ""


def score_for(wrong_used: int, hints_used: int) -> int:
    """按答错次数与提示次数计算本题得分。"""
    wrong = max(0, int(wrong_used or 0))
    hints = max(0, int(hints_used or 0))
    value = QUIZ_BASE_SCORE - QUIZ_WRONG_PENALTY * wrong - QUIZ_HINT_PENALTY * hints
    return max(QUIZ_MIN_SCORE, value)


def score_breakdown(wrong_used: int, hints_used: int) -> str:
    """本题得分说明，如「首答命中 +100 分」。"""
    points = score_for(wrong_used, hints_used)
    wrong = max(0, int(wrong_used or 0))
    hints = max(0, int(hints_used or 0))
    if wrong == 0 and hints == 0:
        return f"首答命中 +{points} 分"
    parts = []
    if wrong:
        parts.append(f"答错 {wrong} 次 −{QUIZ_WRONG_PENALTY * wrong}")
    if hints:
        parts.append(f"提示 {hints} 次 −{QUIZ_HINT_PENALTY * hints}")
    return f"{' / '.join(parts)}，本题 +{points} 分"


def stage_for_attempts(attempts_left: Any, *, max_attempts: int = QUIZ_MAX_ATTEMPTS) -> int:
    """剩余作答次数 → 像素揭晓档位（1 开始，答错一档揭一档）。"""
    try:
        left = int(attempts_left)
    except (TypeError, ValueError):
        left = max_attempts
    wrong = max(0, int(max_attempts) - left)
    return max(1, min(QUIZ_STAGES, wrong + 1))


def rank_scores(scores: dict[str, Any] | None) -> list[dict[str, Any]]:
    """把会话内的玩家积分整理成排行榜（降序）。"""
    rows: list[dict[str, Any]] = []
    for key, value in (scores or {}).items():
        if not isinstance(value, dict):
            continue
        try:
            score = int(value.get("score") or 0)
        except (TypeError, ValueError):
            score = 0
        try:
            correct = int(value.get("correct") or 0)
        except (TypeError, ValueError):
            correct = 0
        try:
            best_streak = int(value.get("best_streak") or 0)
        except (TypeError, ValueError):
            best_streak = 0
        rows.append(
            {
                "key": to_text(key),
                "name": to_text(value.get("name")).strip() or "群友",
                "score": score,
                "correct": correct,
                "best_streak": best_streak,
            }
        )
    rows.sort(key=lambda row: (-row["score"], -row["correct"], -row["best_streak"], row["name"]))
    return rows


def format_leaderboard(scores: dict[str, Any] | None, *, limit: int = 10) -> str:
    """排行榜文本；无人得分时返回空串。"""
    rows = rank_scores(scores)[: max(1, int(limit))]
    if not rows:
        return ""
    lines = []
    for index, row in enumerate(rows, start=1):
        medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(index, f"{index}.")
        lines.append(
            f"{medal} {row['name']} — {row['score']} 分 · 答对 {row['correct']} 题"
            f" · 最高连对 {row['best_streak']}"
        )
    return "\n".join(lines)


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
    clues = build_clues(answer)
    return {
        "item": answer,
        "subject_id": answer.get("id"),
        "title": answer_title,
        "options": options,
        "answer_index": options.index(answer_title),
        "hint": clues[0] if clues else "",
        "clues": clues,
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


__all__ = [
    "BLUR_FALLBACK",
    "LETTERS",
    "PIXEL_BLOCKS",
    "QUIZ_BASE_SCORE",
    "QUIZ_HINT_PENALTY",
    "QUIZ_HINT_TOTAL",
    "QUIZ_MAX_ATTEMPTS",
    "QUIZ_MIN_SCORE",
    "QUIZ_STAGES",
    "QUIZ_WRONG_PENALTY",
    "build_clues",
    "build_hint",
    "build_quiz",
    "format_leaderboard",
    "parse_choice",
    "rank_scores",
    "score_breakdown",
    "score_for",
    "stage_for_attempts",
    "subject_title",
]
