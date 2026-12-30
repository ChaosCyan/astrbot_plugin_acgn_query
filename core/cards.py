"""卡片数据整形：把原始数据裁剪成「关键信息」，供 HTML 模板渲染。

设计原则
--------
1. **只保留关键信息**：图片卡片空间有限，标题/类型/日期/评分/标签/简介要点/
   主要角色/前几集，其余一律丢弃（命令行文本输出仍保留完整信息）。
2. **纯数据、不含逻辑**：模板只做展示，所有截断、排序、空值处理都在这里完成，
   便于离线单元测试。
3. **图片用 data URI**：卡片里的配图由调用方下载后编码成 base64 传入，
   这样渲染服务无需联网抓图（避免 T2I 容器网络受限导致图片空白）。
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable
from typing import Any

from .utils import normalize, strip_html, to_text


def esc(text: Any) -> str:
    """转义为 HTML 安全文本。

    模板可能运行在不启用 autoescape 的 Jinja2 环境里，因此这里统一预转义，
    避免 wiki 正文里的 ``<`` ``&`` 破坏排版。
    """
    return html.escape(to_text(text), quote=False)


def clip(text: Any, limit: int, *, ellipsis: str = "……") -> str:
    """按字符数截断，尽量在句读处收尾，返回**已转义**文本。"""
    raw = normalize(to_text(text))
    if not raw or limit <= 0:
        return ""
    if len(raw) > limit:
        cut = raw[:limit]
        # 尽量在标点处断开，避免把句子切成两半
        for sep in ("。", "！", "？", "；", "\n", "，", "、"):
            pos = cut.rfind(sep)
            if pos >= limit * 0.55:
                cut = cut[: pos + 1]
                break
        raw = cut.rstrip() + ellipsis
    return esc(raw)


# MediaWiki extracts 里混入的界面噪声与章节标记
_WIKI_NOISE_RE = re.compile(r"^[↑↓↖↗←→].{0,16}(点这里|点此|燃起来).*$")
_WIKI_HEAD_RE = re.compile(r"^={2,6}\s*(.+?)\s*={2,6}$")


def wiki_clean(text: Any) -> str:
    """清洗 wiki 正文：去掉「↑点这里燃起来」这类界面提示与 `== 标题 ==` 标记。"""
    lines: list[str] = []
    for raw_line in normalize(to_text(text)).split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if _WIKI_NOISE_RE.match(line) or line in ("↑点这里燃起来",):
            continue
        if _WIKI_HEAD_RE.match(line):
            continue
        lines.append(line)
    return "\n".join(lines)


def pretty_url(url: Any) -> str:
    """把百分号编码的 URL 还原成可读形式（仅用于展示）。"""
    text = to_text(url).strip()
    if not text:
        return ""
    try:
        from urllib.parse import unquote

        return unquote(text)
    except Exception:  # pragma: no cover
        return text


def _split_rating(rating: Any) -> tuple[str, str]:
    """把「8.8 分 / 40819 人评分」拆成 (分数, 人数)。"""
    text = to_text(rating).strip()
    if not text:
        return "", ""
    score_match = re.search(r"([\d.]+)\s*分", text)
    count_match = re.search(r"(\d[\d,]*)\s*人", text)
    score = score_match.group(1) if score_match else ""
    count = count_match.group(1) if count_match else ""
    if not score and not count:
        return text, ""
    return score, count


def _chip(label: Any, icon: str = "") -> dict:
    return {"icon": icon, "label": esc(label)}


def subject_card(
    data: dict,
    *,
    cover: str = "",
    note: str = "",
    max_summary: int = 170,
    max_tags: int = 8,
    max_episodes: int = 6,
    max_characters: int = 6,
    max_staff: int = 8,
) -> dict:
    """Bangumi 条目详情卡。``data`` 为 ``get_subject_detailed()`` 的返回值。"""
    subject = data.get("subject") or {}
    title = to_text(subject.get("name_cn") or subject.get("name") or "（无标题）")
    original = to_text(subject.get("name"))
    if original == title:
        original = ""

    chips: list[dict] = []
    if subject.get("type"):
        chips.append(_chip(subject["type"], "🎬"))
    if subject.get("platform"):
        chips.append(_chip(subject["platform"], "📺"))
    if subject.get("date"):
        chips.append(_chip(subject["date"], "📅"))
    if subject.get("eps_count"):
        chips.append(_chip(f"{subject['eps_count']} 集", "▶"))

    score, count = _split_rating(subject.get("rating"))
    rank = to_text(subject.get("rank")).replace("排名 ", "")

    tags: list[str] = []
    for tag in to_text(subject.get("tags")).split("、"):  # fmt: skip
        tag = tag.strip()
        if tag and tag not in tags:
            tags.append(tag)
        if len(tags) >= max_tags:
            break

    episodes: list[dict] = []
    for index, ep in enumerate(data.get("episodes") or []):
        if index >= max_episodes:
            break
        no = ep.get("sort")
        label = f"第{int(no)}话" if isinstance(no, (int, float)) else "SP"
        episodes.append(
            {
                "no": esc(label),
                "name": esc(to_text(ep.get("name") or ep.get("name_jp")) or "（未命名）"),
                "date": esc(to_text(ep.get("airdate"))),
            }
        )
    episode_total = len(data.get("episodes") or [])

    characters: list[dict] = []
    for index, ch in enumerate(data.get("characters") or []):
        if index >= max_characters:
            break
        actors = ch.get("actors") or []
        characters.append(
            {
                "name": esc(to_text(ch.get("name")) or "（未知）"),
                "relation": esc(to_text(ch.get("relation"))),
                "cv": esc("、".join(to_text(a) for a in actors[:2])),
            }
        )
    character_total = len(data.get("characters") or [])

    staff: list[dict] = []
    for index, person in enumerate(data.get("persons") or []):
        if index >= max_staff:
            break
        staff.append(
            {
                "name": esc(to_text(person.get("name")) or "（未知）"),
                "relation": esc(to_text(person.get("relation"))),
            }
        )
    staff_total = len(data.get("persons") or [])

    return {
        "kind": "subject",
        "source": "Bangumi",
        "title": esc(title),
        "original": esc(original),
        "cover": cover,
        "chips": chips,
        "score": esc(score),
        "rating_count": esc(count),
        "rank": esc(rank),
        "tags": [esc(t) for t in tags],
        "summary": clip(subject.get("summary"), max_summary),
        "episodes": episodes,
        "episode_more": max(0, episode_total - len(episodes)),
        "characters": characters,
        "character_more": max(0, character_total - len(characters)),
        "staff": staff,
        "staff_more": max(0, staff_total - len(staff)),
        "url": to_text(subject.get("url")),
        "subject_id": esc(subject.get("id")),
        "note": clip(note, 100),
    }


def _fact_rows(items: Any, *, max_items: int, max_value_chars: int) -> tuple[list[dict], int]:
    """把 [{label, value}] 裁剪成卡片行：条数上限 + 每条值截断 + 长字段整行。"""
    rows: list[dict] = []
    total = 0
    for item in items or []:
        if not isinstance(item, dict):
            continue
        label = to_text(item.get("label")).strip()
        value = to_text(item.get("value")).strip()
        if not label or not value:
            continue
        total += 1
        if len(rows) >= max_items:
            continue
        rows.append(
            {
                "label": esc(label),
                "value": clip(value, max_value_chars),
                # 长值（如萌点/声优）横跨两列，避免被挤成窄窄一列
                "wide": len(value) > 24,
            }
        )
    return rows, max(0, total - len(rows))


def moegirl_card(
    page: dict,
    *,
    cover: str = "",
    facts: dict | None = None,
    max_excerpt: int = 260,
    max_sections: int = 6,
    max_facts: int = 12,
    max_extra_facts: int = 12,
) -> dict:
    """萌娘百科条目卡。``page`` 为 ``get_page_resolved()`` 的返回值。

    ``facts`` 为 ``get_wiki_facts()`` 的返回值（信息框 + 资料表）；
    没有传时卡片与旧版一致，只显示正文节选。
    """
    title = to_text(page.get("title") or "（无标题）")
    sections = [to_text(s) for s in (page.get("sections") or []) if to_text(s)]
    chips: list[dict] = []
    if sections:
        chips.append(_chip(f"{len(sections)} 个章节", "📚"))
    length = page.get("full_length") or 0
    if length:
        chips.append(_chip(f"约 {int(length)} 字", "✍"))
    if page.get("matched_section"):
        chips.append(_chip(f"定位：{page['matched_section']}", "📍"))

    facts = facts if isinstance(facts, dict) else {}
    fact_rows, facts_more = _fact_rows(facts.get("basic"), max_items=max_facts, max_value_chars=52)
    extra_rows, extra_more = _fact_rows(
        facts.get("extra"), max_items=max_extra_facts, max_value_chars=64
    )

    return {
        "kind": "moegirl",
        "source": "萌娘百科",
        "title": esc(title),
        "cover": cover,
        "chips": chips,
        "sections": [esc(s) for s in sections[:max_sections]],
        "section_more": max(0, len(sections) - max_sections),
        "excerpt": clip(wiki_clean(page.get("content")), max_excerpt),
        "note": clip(page.get("note"), 120),
        "truncated": bool(page.get("truncated")),
        "url": pretty_url(page.get("url")),
        "facts": fact_rows,
        "facts_more": facts_more,
        "extra_facts": extra_rows,
        "extra_more": extra_more,
        "extra_title": esc(to_text(facts.get("extra_title")) or "资料表"),
    }


def options_card(
    items: Iterable[Any],
    *,
    keyword: str,
    source: str,
    covers: dict[int, str] | None = None,
    max_items: int = 10,
    hint: str = "",
) -> dict:
    """候选清单卡。``items`` 为 SelectionItem 或含 index/title/subtitle 的字典。"""
    covers = covers or {}
    rows: list[dict] = []
    for position, item in enumerate(items):
        if position >= max_items:
            break
        if isinstance(item, dict):
            title = item.get("title")
            subtitle = item.get("subtitle")
        else:  # SelectionItem
            title = getattr(item, "title", "")
            subtitle = getattr(item, "subtitle", "")
        rows.append(
            {
                "index": position + 1,
                "title": esc(to_text(title) or "（无标题）"),
                "subtitle": clip(subtitle, 70),
                "cover": covers.get(position + 1, ""),
            }
        )
    total = len(list(items)) if not isinstance(items, list) else len(items)
    return {
        "kind": "options",
        "source": esc(source),
        "keyword": esc(keyword),
        "count": total,
        # 注意：键名不能叫 items —— Jinja2 里 {{ card.items }} 会取到 dict.items 方法
        "options": rows,
        "hidden": max(0, total - len(rows)),
        "hint": esc(hint),
    }


_SUBJECT_TYPE_LABELS = {1: "书籍", 2: "动画", 3: "音乐", 4: "游戏", 6: "三次元"}
_ANILIST_FORMAT_LABELS = {
    "TV": "TV 动画",
    "TV_SHORT": "TV 短片",
    "OVA": "OVA",
    "ONA": "网络动画",
    "MOVIE": "剧场版",
    "SPECIAL": "特别篇",
    "MUSIC": "音乐影像",
}
_ANILIST_STATUS_LABELS = {
    "FINISHED": "已完结",
    "RELEASING": "连载中",
    "NOT_YET_RELEASED": "未开播",
    "CANCELLED": "已取消",
    "HIATUS": "停更",
}
_SHELF_STATUS_LABELS = {1: "想看", 2: "看过", 3: "在看", 4: "搁置", 5: "抛弃"}
_GENDER_LABELS = {"male": "男", "female": "女", "male/female": "双性"}
_CAREER_LABELS = {
    "artist": "艺人",
    "seiyu": "声优",
    "singer": "歌手",
    "musician": "音乐人",
    "actor": "演员",
    "director": "导演",
    "producer": "制作人",
    "scriptwriter": "编剧",
    "mangaka": "漫画家",
    "illustrator": "插画师",
    "animator": "动画师",
    "composer": "作曲家",
    "lyricist": "作词",
    "arranger": "编曲",
}


def _fmt_count(value: Any) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return to_text(value).strip()
    return f"{number:,}" if number > 0 else ""


def _fmt_score(value: Any, digits: int = 1) -> str:
    if value in (None, "", 0):
        return ""
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return to_text(value).strip()


def _image_url(value: Any) -> str:
    """从字符串或 Bangumi images 字典中取一张优先封面。"""
    if isinstance(value, dict):
        return to_text(
            value.get("large")
            or value.get("common")
            or value.get("medium")
            or value.get("small")
            or value.get("grid")
            or ""
        ).strip()
    return to_text(value).strip()


def _gender_label(value: Any) -> str:
    text = to_text(value).strip()
    return _GENDER_LABELS.get(text.lower(), text)


def _career_label(value: Any) -> str:
    parts = [part.strip() for part in to_text(value).split("、") if part.strip()]
    return "、".join(_CAREER_LABELS.get(part.lower(), part) for part in parts)


def _rating_parts(rating: Any) -> tuple[str, str, str]:
    """兼容 Bangumi 原始 rating dict 与格式化字符串。"""
    if isinstance(rating, dict):
        score = _fmt_score(rating.get("score"))
        count = _fmt_count(rating.get("total"))
        rank = rating.get("rank")
        try:
            rank_text = f"#{int(rank)}" if int(rank) > 0 else ""
        except (TypeError, ValueError):
            rank_text = ""
        return score, count, rank_text
    score, count = _split_rating(rating)
    return score, count, ""


def _subject_header(subject: dict, *, cover: str = "", max_tags: int = 8) -> dict:
    """条目头部数据：用于剧集、角色、关联作品等派生卡片。"""
    subject = subject if isinstance(subject, dict) else {}
    title = to_text(subject.get("name_cn") or subject.get("name") or "（无标题）")
    original = to_text(subject.get("name"))
    if original == title:
        original = ""
    raw_type = subject.get("type")
    type_label = (
        _SUBJECT_TYPE_LABELS.get(raw_type, to_text(raw_type))
        if isinstance(raw_type, (int, float))
        else to_text(raw_type)
    )
    score, count, rank = _rating_parts(subject.get("rating"))
    raw_tags = subject.get("tags")
    tags: list[str] = []
    if isinstance(raw_tags, list):
        for item in raw_tags:
            name = to_text(item.get("name") if isinstance(item, dict) else item).strip()
            if name and name not in tags:
                tags.append(name)
            if len(tags) >= max_tags:
                break
    elif isinstance(raw_tags, str):
        tags = [part.strip() for part in raw_tags.replace("、", ",").split(",") if part.strip()]
        tags = tags[:max_tags]
    chips: list[dict] = []
    if type_label:
        chips.append(_chip(type_label, "🎬"))
    if subject.get("platform"):
        chips.append(_chip(subject["platform"], "📺"))
    if subject.get("date"):
        chips.append(_chip(subject["date"], "📅"))
    eps = subject.get("eps_count") or subject.get("eps")
    if eps:
        chips.append(_chip(f"{eps} 集", "▶"))
    image_url = _image_url(subject.get("image") or subject.get("images"))
    subject_id = subject.get("id")
    url = to_text(subject.get("url"))
    if not url and subject_id:
        url = f"https://bgm.tv/subject/{subject_id}"
    return {
        "title": esc(title),
        "original": esc(original),
        "cover": cover,
        "image_url": image_url,
        "chips": chips,
        "score": esc(score),
        "rating_count": esc(count),
        "rank": esc(rank),
        "tags": [esc(tag) for tag in tags],
        "url": url,
        "id": subject_id,
    }


def _anilist_title_parts(item: dict) -> tuple[str, str]:
    title = to_text(item.get("title") or "（无标题）")
    original = ""
    for candidate in (
        item.get("title_romaji"),
        item.get("title_native"),
        item.get("title_english"),
    ):
        text = to_text(candidate).strip()
        if text and text != title:
            original = text
            break
    return title, original


def _anilist_entry(item: dict, rank: int) -> dict:
    title, original = _anilist_title_parts(item)
    score = _fmt_score(item.get("score"), 0)
    score_bar = 0
    if score:
        try:
            score_bar = max(0, min(100, int(round(float(score)))))
        except (TypeError, ValueError):
            score_bar = 0
    status = to_text(item.get("status")).upper()
    format_label = _ANILIST_FORMAT_LABELS.get(
        to_text(item.get("format")).upper(), to_text(item.get("format"))
    )
    next_airing = item.get("next_airing") if isinstance(item.get("next_airing"), dict) else {}
    next_episode = next_airing.get("episode")
    next_label = f"下集 第{int(next_episode)}集" if isinstance(next_episode, (int, float)) else ""
    episodes = item.get("episodes")
    duration = item.get("duration")
    genres = [to_text(genre) for genre in (item.get("genres") or []) if to_text(genre).strip()]
    studios = [to_text(name) for name in (item.get("studios") or []) if to_text(name).strip()]
    summary = strip_html(to_text(item.get("description")))
    votes = item.get("recommend_rating")
    return {
        "rank": rank,
        "id": item.get("id"),
        "title": esc(title),
        "original": esc(original),
        "cover": "",
        "image_url": _image_url(item.get("cover_large") or item.get("cover")),
        "score": esc(score),
        "score_bar": score_bar,
        "popularity": esc(_fmt_count(item.get("popularity"))),
        "favourites": esc(_fmt_count(item.get("favourites"))),
        "format": esc(format_label),
        "episodes": esc(f"{episodes} 集" if episodes else ""),
        "duration": esc(f"{duration} 分钟/集" if duration else ""),
        "year": esc(item.get("season_year") or ""),
        "status": esc(_ANILIST_STATUS_LABELS.get(status, to_text(item.get("status")))),
        "next_label": esc(next_label),
        "studio": esc(studios[0] if studios else ""),
        "genres": [esc(genre) for genre in genres[:5]],
        "summary": clip(summary, 118),
        "votes": esc(_fmt_count(votes)),
        "site_url": to_text(item.get("site_url")),
    }


def schedule_card(
    days: Iterable[dict],
    *,
    weekday_id: int | None = None,
    max_per_day: int = 4,
) -> dict:
    """本周放送表 / 指定星期放送表。"""
    selected: list[tuple[dict, list[dict]]] = []
    total_in_scope = 0
    for day in days or []:
        if not isinstance(day, dict):
            continue
        if weekday_id is not None and day.get("weekday_id") != weekday_id:
            continue
        items = [item for item in (day.get("items") or []) if isinstance(item, dict)]

        def sort_key(item: dict) -> tuple[float, int, str]:
            raw_score = item.get("rating_score")
            if raw_score in (None, "", 0):
                raw_score, _ = _split_rating(item.get("rating"))
            try:
                score_value = float(raw_score or 0)
            except (TypeError, ValueError):
                score_value = 0.0
            try:
                watching = int(item.get("watching") or 0)
            except (TypeError, ValueError):
                watching = 0
            return (-score_value, -watching, to_text(item.get("name")))

        items.sort(key=sort_key)
        selected.append((day, items))
        total_in_scope += len(items)
    single = weekday_id is not None
    groups: list[dict] = []
    shown_total = 0
    for day, items in selected:
        limit = len(items) if single else max(0, max_per_day)
        shown = items[:limit]
        shown_total += len(shown)
        entries: list[dict] = []
        for index, item in enumerate(shown, start=1):
            score = _fmt_score(item.get("rating_score"))
            count = _fmt_count(item.get("rating_total"))
            if not score and not count:
                score, count = _split_rating(item.get("rating"))
            watching = item.get("watching") or 0
            try:
                watching_int = int(watching)
            except (TypeError, ValueError):
                watching_int = 0
            name = to_text(item.get("name") or "（未知）")
            original = to_text(item.get("name_original"))
            if original == name:
                original = ""
            entries.append(
                {
                    "rank": index,
                    "id": item.get("id"),
                    "title": esc(name),
                    "original": esc(original),
                    "cover": "",
                    "image_url": _image_url(item.get("image")),
                    "score": esc(score),
                    "rating_count": esc(count),
                    "watching": esc(_fmt_count(watching_int)),
                    "air_date": esc(item.get("air_date") or ""),
                    "summary": clip(item.get("summary"), 86),
                    "url": to_text(item.get("url")),
                }
            )
        groups.append(
            {
                "weekday": esc(day.get("weekday") or ""),
                "weekday_id": day.get("weekday_id"),
                "count": len(items),
                "more": max(0, len(items) - len(entries)),
                "items": entries,
            }
        )
    selected_label = groups[0]["weekday"] if single and groups else ""
    if not groups:
        return {
            "kind": "schedule",
            "badge": "📺 每日放送",
            "source": "Bangumi 每日放送",
            "title": "每日放送",
            "subtitle": "",
            "empty": True,
            "empty_text": "没有找到对应的放送数据。",
            "days": [],
            "groups": 0,
            "total": 0,
            "shown": 0,
            "single": single,
            "selected_label": esc(selected_label),
            "stats": [],
            "note": "",
            "url": "https://bgm.tv/calendar",
            "market_hint": "插件市场搜「我是冻鳗糕手」",
        }
    title = f"{selected_label}放送表" if single else "本季新番 · 本周放送表"
    subtitle = (
        f"共 {total_in_scope} 部 · 按评分与在看人数排序"
        if single
        else f"{len(groups)} 天 · 共 {total_in_scope} 部在播 · 每天展示评分最高的 {max_per_day} 部"
    )
    hidden_total = max(0, total_in_scope - shown_total)
    note = ""
    if not single and hidden_total:
        note = f"这里每天展示 {max_per_day} 部；发送 /冻鳗 放送 周X 查看当天完整列表。"
    elif single and hidden_total:
        note = f"还有 {hidden_total} 部未显示。"
    stats = [
        {"label": "在播" if not single else "当日", "value": f"{total_in_scope} 部"},
        {"label": "展示", "value": f"{shown_total} 部"},
    ]
    return {
        "kind": "schedule",
        "badge": "📺 每日放送",
        "source": "Bangumi 每日放送",
        "title": esc(title),
        "subtitle": esc(subtitle),
        "empty": False,
        "days": groups,
        "groups": len(groups),
        "total": total_in_scope,
        "shown": shown_total,
        "single": single,
        "selected_label": esc(selected_label),
        "stats": stats,
        "note": esc(note),
        "url": "https://bgm.tv/calendar",
        "market_hint": "插件市场搜「我是冻鳗糕手」",
    }


def season_card(season_cn: str, year: int, items: Iterable[dict]) -> dict:
    """AniList 本季新番：排名、封面、评分、热度、类型与简介。"""
    source_items = [item for item in (items or []) if isinstance(item, dict)]
    entries = [_anilist_entry(item, index) for index, item in enumerate(source_items, start=1)]
    scores = []
    genre_counter: dict[str, int] = {}
    for item in source_items:
        try:
            score = float(item.get("score"))
        except (TypeError, ValueError):
            score = 0.0
        if score > 0:
            scores.append(score)
        for genre in item.get("genres") or []:
            name = to_text(genre).strip()
            if name:
                genre_counter[name] = genre_counter.get(name, 0) + 1
    average = sum(scores) / len(scores) if scores else 0
    stats = [{"label": "收录", "value": f"{len(entries)} 部"}]
    if average:
        stats.append({"label": "均分", "value": f"{average:.1f}"})
    top_genres = [
        esc(name) for name, _count in sorted(genre_counter.items(), key=lambda pair: -pair[1])[:5]
    ]
    return {
        "kind": "season",
        "badge": "🍂 本季新番",
        "source": "AniList · 按热度",
        "title": esc(f"{year} {season_cn}新番"),
        "subtitle": esc(f"共 {len(entries)} 部 · 按 AniList 热度排序"),
        "entries": entries,
        "stats": stats,
        "top_genres": top_genres,
        "note": "评分与热度为 AniList 数据（百分制）；已过滤成人内容。",
        "url": "https://anilist.co/search/anime/this-season",
        "market_hint": "插件市场搜「我是冻鳗糕手」",
    }


def recommend_card(
    source: dict, recommendations: Iterable[dict], *, display_title: str = ""
) -> dict:
    """相似推荐卡：以当前作品为线索，列出有推荐票和简介的候选。"""
    source = source if isinstance(source, dict) else {}
    source_title, source_original = _anilist_title_parts(source)
    title = to_text(display_title).strip() or source_title
    source_score = _fmt_score(source.get("score"), 0)
    source_genres = [
        esc(to_text(genre)) for genre in (source.get("genres") or []) if to_text(genre).strip()
    ][:4]
    source_format = _ANILIST_FORMAT_LABELS.get(
        to_text(source.get("format")).upper(), to_text(source.get("format"))
    )
    entries = [
        _anilist_entry(item, index)
        for index, item in enumerate(
            [item for item in (recommendations or []) if isinstance(item, dict)], start=1
        )
    ]
    source_info = {
        "title": esc(source_title),
        "original": esc(source_original),
        "score": esc(source_score),
        "genres": source_genres,
        "format": esc(source_format),
        "year": esc(source.get("season_year") or ""),
        "cover": "",
        "image_url": _image_url(source.get("cover_large") or source.get("cover")),
        "url": to_text(source.get("site_url")),
    }
    scores = []
    for entry in entries:
        try:
            scores.append(float(entry["score"]))
        except (TypeError, ValueError):
            continue
    stats = [{"label": "推荐", "value": f"{len(entries)} 部"}]
    if scores:
        stats.append({"label": "均分", "value": f"{sum(scores) / len(scores):.1f}"})
    return {
        "kind": "recommend",
        "badge": "✨ 相似推荐",
        "source": "AniList 推荐",
        "title": esc(f"喜欢《{title}》的人还喜欢"),
        "subtitle": "按 AniList 推荐排序 · 附作品评分、类型与简介",
        "source_info": source_info,
        "entries": entries,
        "stats": stats,
        "note": "推荐来自 AniList 用户；评分为 AniList 平均分（百分制），已过滤成人内容。",
        "url": to_text(source.get("site_url")),
        "market_hint": "插件市场搜「我是冻鳗糕手」",
    }


def works_card(
    profile: dict,
    subjects: Iterable[dict],
    *,
    kind: str = "person",
    note: str = "",
) -> dict:
    """人物参与作品 / 角色登场作品卡。"""
    profile = profile if isinstance(profile, dict) else {}
    works = [item for item in (subjects or []) if isinstance(item, dict)]
    name = to_text(profile.get("name") or "（未知）")
    heading = "角色登场作品" if kind == "character" else "人物参与作品"
    label = "角色" if kind == "character" else "人物"
    entries = [
        {
            "id": item.get("id"),
            "title": esc(to_text(item.get("name")) or "（未知）"),
            "original": esc(
                to_text(item.get("original"))
                if to_text(item.get("original")) != to_text(item.get("name"))
                else ""
            ),
            "type": esc(item.get("type") or ""),
            "staff": esc(item.get("staff") or ""),
            "eps": esc(f"{item.get('eps')} 集" if item.get("eps") else ""),
            "cover": "",
            "image_url": _image_url(item.get("image")),
        }
        for item in works
    ]
    type_counts: dict[str, int] = {}
    role_counts: dict[str, int] = {}
    for item in works:
        type_name = to_text(item.get("type")).strip() or "其他"
        type_counts[type_name] = type_counts.get(type_name, 0) + 1
        role = to_text(item.get("staff")).strip()
        if role:
            role_counts[role] = role_counts.get(role, 0) + 1
    stats = [{"label": "作品", "value": f"{len(entries)} 部"}]
    stats.extend(
        {"label": esc(type_name), "value": f"{count} 部"}
        for type_name, count in sorted(type_counts.items(), key=lambda pair: -pair[1])[:4]
    )
    facts = []
    if profile.get("gender"):
        facts.append({"label": "性别", "value": esc(_gender_label(profile["gender"]))})
    if profile.get("birthday"):
        facts.append({"label": "生日", "value": esc(profile["birthday"])})
    if profile.get("career"):
        facts.append({"label": "职业", "value": esc(_career_label(profile["career"]))})
    profile_info = {
        "name": esc(name),
        "label": label,
        "facts": facts,
        "roles": [
            {"name": esc(role), "count": count}
            for role, count in sorted(role_counts.items(), key=lambda pair: -pair[1])[:4]
        ],
        "cover": "",
        "image_url": _image_url(profile.get("image")),
        "url": to_text(profile.get("url")),
    }
    return {
        "kind": "works",
        "badge": "🎬 作品一览",
        "source": "Bangumi",
        "title": esc(f"{name} · {heading}"),
        "subtitle": esc(f"共 {len(entries)} 部 · 封面、原名、类型与参与角色"),
        "profile": profile_info,
        "entries": entries,
        "stats": stats,
        "note": clip(note, 120),
        "url": profile_info["url"],
        "market_hint": "插件市场搜「我是冻鳗糕手」",
    }


def entity_card(profile: dict, *, kind: str = "person", note: str = "") -> dict:
    """Bangumi 人物 / 角色档案卡。"""
    profile = profile if isinstance(profile, dict) else {}
    type_label = "角色" if kind == "character" else "人物"
    name = to_text(profile.get("name") or "（未知）")
    facts = []
    for key, title, icon in (
        ("gender", "性别", "🚻"),
        ("birthday", "生日", "🎂"),
        ("blood_type", "血型", "🩸"),
        ("career", "职业", "💼"),
    ):
        value = to_text(profile.get(key)).strip()
        if value:
            if key == "gender":
                value = _gender_label(value)
            elif key == "career":
                value = _career_label(value)
            facts.append({"label": title, "icon": icon, "value": esc(value)})
    entity_id = profile.get("id")
    action = f"/冻鳗 作品 {type_label} {entity_id}" if entity_id else ""
    return {
        "kind": "entity",
        "badge": "🎭 角色档案" if kind == "character" else "👤 人物档案",
        "source": "Bangumi",
        "title": esc(name),
        "type_label": esc(type_label),
        "original": esc(to_text(profile.get("name"))),
        "facts": facts,
        "summary": clip(profile.get("summary"), 360),
        "cover": "",
        "image_url": _image_url(profile.get("image")),
        "url": to_text(profile.get("url")),
        "note": clip(note, 120),
        "market_hint": "插件市场搜「我是冻鳗糕手」",
        "actions": [{"label": "查看作品", "value": esc(action)}] if action else [],
    }


def episodes_card(subject: dict, episodes: Iterable[dict], *, note: str = "") -> dict:
    """剧集表卡：条目头部 + 剧集时间线。"""
    subject = subject if isinstance(subject, dict) else {}
    subject_info = _subject_header(subject)
    entries = []
    for index, ep in enumerate(
        [item for item in (episodes or []) if isinstance(item, dict)], start=1
    ):
        no = ep.get("sort")
        number = f"第{int(no)}话" if isinstance(no, (int, float)) else "特别篇"
        name = to_text(ep.get("name") or ep.get("name_jp")) or "（未命名）"
        name_jp = to_text(ep.get("name_jp"))
        if name_jp == name:
            name_jp = ""
        entries.append(
            {
                "index": index,
                "no": esc(number),
                "title": esc(name),
                "original": esc(name_jp),
                "air_date": esc(ep.get("airdate") or ""),
                "duration": esc(ep.get("duration") or ""),
            }
        )
    return {
        "kind": "episodes",
        "badge": "📽 剧集表",
        "source": "Bangumi",
        "subject": subject_info,
        "entries": entries,
        "subtitle": esc(f"共 {len(entries)} 集 · 按放送顺序"),
        "note": clip(note, 120),
        "url": subject_info["url"],
        "market_hint": "插件市场搜「我是冻鳗糕手」",
    }


def characters_card(subject: dict, characters: Iterable[dict], *, note: str = "") -> dict:
    """作品角色与声优卡。"""
    subject = subject if isinstance(subject, dict) else {}
    subject_info = _subject_header(subject)
    entries = []
    for index, item in enumerate(
        [item for item in (characters or []) if isinstance(item, dict)], start=1
    ):
        actors = [to_text(actor) for actor in (item.get("actors") or []) if to_text(actor).strip()]
        entries.append(
            {
                "index": index,
                "id": item.get("id"),
                "name": esc(to_text(item.get("name")) or "（未知）"),
                "relation": esc(to_text(item.get("relation")) or "角色"),
                "cv": esc("、".join(actors[:3])),
                "cover": "",
                "image_url": _image_url(item.get("image")),
            }
        )
    return {
        "kind": "characters",
        "badge": "🎭 角色与声优",
        "source": "Bangumi",
        "subject": subject_info,
        "entries": entries,
        "subtitle": esc(f"共 {len(entries)} 位角色 · 按官方顺序"),
        "note": clip(note, 120),
        "url": subject_info["url"],
        "market_hint": "插件市场搜「我是冻鳗糕手」",
    }


def related_card(subject: dict, related: Iterable[dict], *, note: str = "") -> dict:
    """关联作品卡：按关系分组，带封面与作品类型。"""
    subject = subject if isinstance(subject, dict) else {}
    subject_info = _subject_header(subject)
    groups: list[dict] = []
    group_map: dict[str, dict] = {}
    total = 0
    for item in related or []:
        if not isinstance(item, dict):
            continue
        relation = to_text(item.get("relation")).strip() or "其他关联"
        if relation not in group_map:
            group_map[relation] = {"relation": esc(relation), "items": []}
            groups.append(group_map[relation])
        entry = {
            "id": item.get("id"),
            "title": esc(to_text(item.get("name")) or "（未知）"),
            "original": esc(
                to_text(item.get("original"))
                if to_text(item.get("original")) != to_text(item.get("name"))
                else ""
            ),
            "type": esc(item.get("type") or ""),
            "cover": "",
            "image_url": _image_url(item.get("image")),
        }
        group_map[relation]["items"].append(entry)
        total += 1
    return {
        "kind": "related",
        "badge": "🔗 关联作品",
        "source": "Bangumi",
        "subject": subject_info,
        "groups": groups,
        "total": total,
        "subtitle": esc(f"共 {total} 个关联条目 · 分为 {len(groups)} 组"),
        "note": clip(note, 120),
        "url": subject_info["url"],
        "market_hint": "插件市场搜「我是冻鳗糕手」",
    }


def shelf_card(
    account: dict,
    entries: Iterable[dict],
    stats: dict,
    *,
    label: str = "全部",
    note: str = "",
) -> dict:
    """个人书架卡：状态、评分、进度与封面。"""
    account = account if isinstance(account, dict) else {}
    stats = stats if isinstance(stats, dict) else {}
    cards: list[dict] = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        status_code = int(entry.get("status") or 0)
        cards.append(
            {
                "subject_id": entry.get("subject_id"),
                "title": esc(to_text(entry.get("title")) or f"ID {entry.get('subject_id')}"),
                "status": esc(_SHELF_STATUS_LABELS.get(status_code, "—")),
                "status_code": status_code,
                "rate": esc(f"★{int(entry.get('rate'))}" if int(entry.get("rate") or 0) else ""),
                "progress": esc(
                    f"看到 {int(entry.get('ep_status'))} 集"
                    if int(entry.get("ep_status") or 0)
                    else ""
                ),
                "cover": "",
                "image_url": _image_url(entry.get("image")),
            }
        )
    nickname = to_text(account.get("nickname") or account.get("username") or "我的")
    by_status = stats.get("by_status") if isinstance(stats.get("by_status"), dict) else {}
    status_pills = [
        {"label": _SHELF_STATUS_LABELS[code], "value": int(by_status.get(code, 0))}
        for code in (3, 1, 2, 4, 5)
        if code in _SHELF_STATUS_LABELS
    ]
    return {
        "kind": "shelf",
        "badge": "📚 我的书架",
        "source": "Bangumi",
        "title": esc(f"📚 {nickname} 的书架"),
        "subtitle": esc(f"{label} · {int(stats.get('total') or 0)} 部收藏"),
        "status_pills": status_pills,
        "entries": cards,
        "count": len(cards),
        "note": clip(note, 160),
        "url": "",
        "market_hint": "插件市场搜「我是冻鳗糕手」",
    }


def _fmt_clock(value: Any) -> str:
    """秒数 -> mm:ss；无效值返回空串。"""
    try:
        total = int(float(value))
    except (TypeError, ValueError):
        return ""
    return f"{total // 60:02d}:{total % 60:02d}"


def _episode_label(value: Any) -> str:
    if value in (None, "", 0):
        return "集数未知"
    try:
        number = float(value)
        if number.is_integer():
            return f"第 {int(number)} 集"
    except (TypeError, ValueError):
        pass
    return f"第 {to_text(value).strip()} 集"


def _short_url(url: Any) -> str:
    text = to_text(url).strip()
    for prefix in ("https://", "http://"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
    return text.rstrip("/")


def _clean_synopsis(text: Any, limit: int) -> str:
    raw = strip_html(to_text(text))
    raw = re.sub(r"\(\s*Source\s*:[^)]*\)", "", raw, flags=re.I)
    raw = re.sub(r"\s+", " ", raw).strip()
    return clip(raw, limit)


_KANA_RE = re.compile(r"[\u3040-\u30ff]")


def _norm_title(text: Any) -> str:
    return "".join(ch for ch in to_text(text).lower() if ch.isalnum())


def _format_label(value: Any) -> str:
    raw = to_text(value).strip()
    return {
        "TV": "TV",
        "TV_SHORT": "TV 短片",
        "MOVIE": "剧场版",
        "OVA": "OVA",
        "ONA": "ONA",
        "SPECIAL": "特别篇",
        "MUSIC": "音乐",
        "UNKNOWN": "",
    }.get(raw.upper(), raw)


def image_search_card(
    *,
    result: dict,
    bgm: dict | None = None,
    anilist: dict | None = None,
    query_image: str = "",
    preview_images: Iterable[str] = (),
    covers: dict[str, Any] | None = None,
    extra_note: str = "",
    max_alternates: int = 3,
) -> dict:
    """trace.moe 以图搜番专属卡片。

    ``result`` 为 ``TraceMoeClient.search_image()`` 的返回值；``bgm`` / ``anilist``
    为可选的补充档案；``query_image`` 为用户截图缩略图，``preview_images`` 为与
    ``result["matches"]`` 对齐的命中帧预览图。
    """
    matches = [item for item in (result.get("matches") or []) if isinstance(item, dict)]
    top: dict[str, Any] = matches[0] if matches else {}
    previews = list(preview_images or [])
    bgm = bgm if isinstance(bgm, dict) else {}
    anilist = anilist if isinstance(anilist, dict) else {}
    cover_map = covers or {}

    bgm_title = to_text(bgm.get("name_cn") or bgm.get("name")).strip()
    al_title = to_text(anilist.get("title")).strip()
    trace_title = (
        to_text(
            top.get("title_english")
            or top.get("title_romaji")
            or top.get("title_native")
            or top.get("title")
        ).strip()
        or "未知作品"
    )
    primary_title = bgm_title or al_title or trace_title

    originals: list[str] = []
    candidates = [
        bgm.get("name"),
        anilist.get("title_english"),
        anilist.get("title_romaji"),
        anilist.get("title_native"),
        top.get("title"),
        top.get("title_english"),
        top.get("title_romaji"),
        top.get("title_native"),
        *(top.get("synonyms") or []),
    ]
    seen_norm = {_norm_title(primary_title)}
    for candidate in candidates:
        text = to_text(candidate).strip()
        key = _norm_title(text)
        if not text or not key or key in seen_norm:
            continue
        seen_norm.add(key)
        originals.append(text)
        if len(originals) >= 2:
            break
    original = " / ".join(originals)

    chips: list[dict] = []
    format_label = _format_label(anilist.get("format") or bgm.get("platform"))
    if format_label:
        chips.append(_chip(format_label, "🎞"))
    year = to_text(bgm.get("date"))[:4] or to_text(anilist.get("season_year"))
    if year:
        chips.append(_chip(year, "📅"))
    episodes = anilist.get("episodes") or bgm.get("eps_count")
    if episodes:
        chips.append(_chip(f"{episodes} 集", "📺"))
    duration = anilist.get("duration")
    if duration:
        chips.append(_chip(f"{duration} 分钟/集", "⏱"))
    studios = [to_text(item).strip() for item in (anilist.get("studios") or []) if item]
    if studios:
        chips.append(_chip(" / ".join(studios[:2]), "🎬"))
    chips = chips[:5]

    similarity_raw = 0.0
    try:
        similarity_raw = float(top.get("similarity") or 0.0)
    except (TypeError, ValueError):
        similarity_raw = 0.0
    similarity_raw = max(0.0, min(1.0, similarity_raw))
    similarity_pct = int(round(similarity_raw * 100))

    start_text = _fmt_clock(top.get("from_time"))
    end_text = _fmt_clock(top.get("to_time"))
    if start_text and end_text:
        time_label = f"{start_text} – {end_text}"
    else:
        time_label = start_text or end_text or "时间未知"

    # ------------------------------------------------------------ Bangumi 面板
    bgm_panel: dict[str, Any] | None = None
    if bgm:
        score, count = _split_rating(bgm.get("rating"))
        rank = to_text(bgm.get("rank")).strip()
        stats: list[dict] = []
        if rank:
            stats.append({"label": "排名", "value": esc(rank.replace("排名 ", ""))})
        if bgm.get("date"):
            stats.append({"label": "首播", "value": esc(bgm["date"])})
        if bgm.get("eps_count"):
            stats.append({"label": "集数", "value": esc(f"{bgm['eps_count']} 集")})
        try:
            bar = max(0, min(100, int(round(float(score) * 10))))
        except (TypeError, ValueError):
            bar = 0
        bgm_url = to_text(bgm.get("url")) or (
            f"https://bgm.tv/subject/{bgm['id']}" if bgm.get("id") else ""
        )
        bgm_panel = {
            "key": "bgm",
            "name": "Bangumi",
            "tone": "pink",
            "score": esc(score or "—"),
            "unit": "/ 10" if score else "",
            "note": esc(f"{count} 人评分" if count else "暂无评分"),
            "bar": bar,
            "stats": stats,
            "url": esc(bgm_url),
            "link_text": esc(_short_url(bgm_url)),
        }

    # ------------------------------------------------------------ AniList 面板
    al_panel: dict[str, Any] | None = None
    if anilist:
        score_value = anilist.get("score")
        if score_value is None:
            score_value = anilist.get("mean_score")
        try:
            al_bar = max(0, min(100, int(round(float(score_value)))))
            al_score = str(int(round(float(score_value))))
        except (TypeError, ValueError):
            al_bar = 0
            al_score = "—"
        note_parts = []
        mean_score = anilist.get("mean_score")
        if mean_score is not None:
            note_parts.append(f"均分 {mean_score}")
        popularity = anilist.get("popularity")
        if popularity:
            try:
                note_parts.append(f"热度 {int(popularity):,}")
            except (TypeError, ValueError):
                note_parts.append(f"热度 {popularity}")
        al_stats: list[dict] = []
        if anilist.get("episodes"):
            al_stats.append({"label": "集数", "value": esc(f"{anilist['episodes']} 集")})
        if anilist.get("duration"):
            al_stats.append({"label": "单集", "value": esc(f"{anilist['duration']} 分钟")})
        start_date = to_text(anilist.get("start_date")) or to_text(anilist.get("start_year"))
        if start_date:
            al_stats.append({"label": "开播", "value": esc(start_date)})
        al_studios = [to_text(item).strip() for item in (anilist.get("studios") or []) if item]
        if al_studios:
            al_stats.append({"label": "制作", "value": esc(" / ".join(al_studios[:2]))})
        al_url = to_text(anilist.get("site_url"))
        if not al_url and anilist.get("id"):
            al_url = f"https://anilist.co/anime/{anilist['id']}"
        al_panel = {
            "key": "anilist",
            "name": "AniList",
            "tone": "blue",
            "score": al_score,
            "unit": "/ 100" if al_score != "—" else "",
            "note": esc(" · ".join(note_parts) or "暂无评分"),
            "bar": al_bar,
            "stats": al_stats[:4],
            "url": esc(al_url),
            "link_text": esc(_short_url(al_url)),
        }

    # ------------------------------------------------------------ 海报与标签
    poster = to_text(cover_map.get("bgm") or cover_map.get("anilist"))
    poster_from = (
        "Bangumi" if cover_map.get("bgm") else ("AniList" if cover_map.get("anilist") else "")
    )

    tags: list[str] = []
    if bgm:
        for tag in to_text(bgm.get("tags")).split("、"):
            tag = tag.strip()
            if not tag or re.match(r"^\d{4}年", tag):
                continue
            if tag not in tags:
                tags.append(tag)
    if not tags and anilist:
        for tag in [*(anilist.get("genres") or []), *(anilist.get("tags") or [])]:
            tag = to_text(tag).strip()
            if tag and tag not in tags:
                tags.append(tag)
    tags = tags[:7]

    synopsis = ""
    bgm_summary = to_text(bgm.get("summary")).strip() if bgm else ""
    al_description = to_text(anilist.get("description")).strip() if anilist else ""
    # Bangumi 的 summary 常为日文原文；此时优先展示 AniList 英文简介，中文条目仍用 Bangumi。
    if bgm_summary and (not _KANA_RE.search(bgm_summary) or not al_description):
        synopsis = _clean_synopsis(bgm_summary, 176)
    elif al_description:
        synopsis = _clean_synopsis(al_description, 176)
    elif bgm_summary:
        synopsis = _clean_synopsis(bgm_summary, 176)

    # ------------------------------------------------------------ 其他命中
    top_id = to_text(top.get("anilist_id"))
    top_keys = {_norm_title(primary_title), _norm_title(trace_title)}
    for key in (
        top.get("title"),
        top.get("title_english"),
        top.get("title_romaji"),
        top.get("title_native"),
        *(top.get("synonyms") or []),
        al_title,
        bgm_title,
    ):
        norm = _norm_title(key)
        if norm:
            top_keys.add(norm)

    alternates: list[dict] = []
    same_flags: list[bool] = []
    seen_scenes: set[tuple[str, str, int]] = set()

    def _scene_signature(match: dict[str, Any], work_key: str) -> tuple[str, str, int]:
        try:
            start_bucket = int(round(float(match.get("from_time") or 0)))
        except (TypeError, ValueError):
            start_bucket = 0
        return (work_key, to_text(match.get("episode")), start_bucket)

    top_work_key = top_id or _norm_title(
        top.get("title_english") or top.get("title_romaji") or top.get("title") or primary_title
    )
    if matches:
        seen_scenes.add(_scene_signature(top, top_work_key))
    for position, match in enumerate(matches[1:], start=1):
        if len(alternates) >= max(1, int(max_alternates)):
            break
        try:
            alt_sim = float(match.get("similarity") or 0.0)
        except (TypeError, ValueError):
            alt_sim = 0.0
        alt_sim = max(0.0, min(1.0, alt_sim))
        alt_id = to_text(match.get("anilist_id"))
        alt_norms = {
            _norm_title(match.get(key))
            for key in (
                "title",
                "title_english",
                "title_romaji",
                "title_native",
                *(match.get("synonyms") or []),
            )
        }
        alt_norms.discard("")
        same_work = (bool(top_id) and top_id == alt_id) or bool(alt_norms & top_keys)
        alt_work_key = top_work_key if same_work else (alt_id or next(iter(alt_norms), ""))
        signature = _scene_signature(match, alt_work_key)
        if signature in seen_scenes:
            continue
        seen_scenes.add(signature)
        same_flags.append(same_work)
        alt_title = ""
        if not same_work:
            alt_title = (
                to_text(
                    match.get("title_english")
                    or match.get("title_romaji")
                    or match.get("title_native")
                    or match.get("title")
                ).strip()
                or "未知作品"
            )
        alt_start = _fmt_clock(match.get("from_time"))
        alt_end = _fmt_clock(match.get("to_time"))
        alt_time = f"{alt_start} – {alt_end}" if alt_start and alt_end else (alt_start or alt_end)
        alternates.append(
            {
                "title": esc(alt_title),
                "episode_label": esc(_episode_label(match.get("episode"))),
                "time_label": esc(alt_time or "时间未知"),
                "similarity": int(round(alt_sim * 100)),
                "bar": int(round(alt_sim * 100)),
                "note": esc("同一作品 · 另一处命中" if same_work else "其他作品"),
                "thumb": previews[position] if position < len(previews) else "",
            }
        )
    if not alternates:
        alternates_title = ""
    elif all(same_flags):
        alternates_title = "同一作品的其他命中片段"
    else:
        alternates_title = "其他候选（按相似度）"

    # ------------------------------------------------------------ 页脚与提示
    quota = result.get("quota")
    quota_used = result.get("quota_used")
    quota_text = ""
    if quota is not None and quota_used is not None:
        try:
            remaining = max(0, int(quota) - int(quota_used))
            quota_text = f"今日剩余 {remaining}/{int(quota)} 次"
        except (TypeError, ValueError):
            quota_text = ""

    foot_parts: list[str] = []
    if quota_text:
        foot_parts.append(f"trace.moe 匿名额度 · {quota_text}")
    if to_text(extra_note).strip():
        foot_parts.append(to_text(extra_note).strip())

    links: list[dict] = []
    if bgm_panel and bgm_panel["link_text"]:
        links.append({"label": "Bangumi", "text": bgm_panel["link_text"]})
    if al_panel and al_panel["link_text"]:
        links.append({"label": "AniList", "text": al_panel["link_text"]})

    sources = ["trace.moe"]
    if bgm_panel:
        sources.append("Bangumi")
    if al_panel:
        sources.append("AniList")

    warning = ""
    if matches and similarity_raw < 0.8:
        warning = "最高相似度较低，结果仅供参考；可裁剪到主体画面或换一张更清晰的截图重试。"

    return {
        "kind": "image_search",
        "badge": "🔎 以图搜番",
        "source": esc(" × ".join(sources)),
        "title": esc(primary_title),
        "original": esc(original),
        "chips": chips,
        "similarity": similarity_pct,
        "similarity_raw": round(similarity_raw, 4),
        "episode_label": esc(_episode_label(top.get("episode"))),
        "time_label": esc(time_label),
        "at_label": esc(_fmt_clock(top.get("at_time"))),
        "query_image": query_image,
        "scene_image": previews[0] if previews else "",
        "poster": poster,
        "poster_from": esc(poster_from),
        "bgm": bgm_panel,
        "anilist": al_panel,
        "score_count": int(bool(bgm_panel)) + int(bool(al_panel)),
        "tags": [esc(tag) for tag in tags],
        "synopsis": synopsis,
        "alternates": alternates,
        "alternates_title": esc(alternates_title),
        "links": links,
        "market_hint": esc("搜「我是冻鳗糕手」"),
        "quota_text": esc(quota_text),
        "warning": clip(warning, 90),
        "foot_note": esc(" · ".join(foot_parts) or "trace.moe 截图匹配"),
        "watermark": "我是冻鳗糕手",
    }


def quiz_card(
    *,
    cover: str = "",
    cover_blur: int = 0,
    options: Iterable[Any],
    hint: str = "",
    note: str = "",
    round_no: int = 0,
    stage: int = 1,
    stages: int = 3,
    attempts_left: int = 3,
    max_attempts: int = 3,
    clues: Iterable[Any] = (),
    hints_used: int = 0,
    hints_total: int = 0,
    score_note: str = "",
) -> dict:
    """像素猜番卡片：像素化封面 + 选项 + 线索/机会/计分（答案不在卡片数据中）。"""
    letters = "ABCDEFGH"
    rows: list[dict] = []
    for index, option in enumerate(options):
        if index >= len(letters):
            break
        if isinstance(option, dict):
            key = to_text(option.get("key")).strip() or letters[index]
            text = to_text(option.get("text"))
            eliminated = bool(option.get("eliminated"))
        else:
            key = letters[index]
            text = to_text(option)
            eliminated = False
        rows.append(
            {
                "key": esc(key),
                "text": esc(text),
                "eliminated": eliminated,
            }
        )
    try:
        stage_count = max(1, int(stages))
    except (TypeError, ValueError):
        stage_count = 3
    try:
        stage_no = max(1, min(stage_count, int(stage)))
    except (TypeError, ValueError):
        stage_no = 1
    try:
        max_tries = max(1, int(max_attempts))
    except (TypeError, ValueError):
        max_tries = 3
    try:
        left = max(0, min(max_tries, int(attempts_left)))
    except (TypeError, ValueError):
        left = max_tries
    clue_rows = [esc(clue) for clue in (clues or []) if to_text(clue).strip()]
    try:
        used = max(0, int(hints_used))
    except (TypeError, ValueError):
        used = 0
    try:
        total = max(0, int(hints_total))
    except (TypeError, ValueError):
        total = 0
    total = max(total, len(clue_rows), used)
    return {
        "kind": "quiz",
        "badge": "🎬 像素猜番",
        "title": "像素里藏着哪部动画？",
        "cover": cover,
        "cover_blur": max(0, min(40, int(cover_blur or 0))),
        "options": rows,
        "stage": stage_no,
        "stages": stage_count,
        "attempts": [index < left for index in range(max_tries)],
        "attempts_left": left,
        "max_attempts": max_tries,
        "clues": clue_rows,
        "hints_used": used,
        "hints_total": total,
        "score_note": clip(score_note, 70),
        "hint": clip(hint, 90),
        "note": clip(note, 90),
        "round": int(round_no or 0),
    }


def digest_card(
    *,
    date_label: str = "",
    weekday_label: str = "",
    items: Iterable[Any] = (),
    total: int = 0,
    error: str = "",
    footer: str = "",
) -> dict:
    """今日新番卡片：封面 + 名称网格（用于每日推送与 /冻鳗 今日新番）。"""
    rows: list[dict] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        title = item.get("title") or item.get("name") or item.get("name_cn") or ""
        rating = re.split(r"\s*/\s*", to_text(item.get("rating")))[0].strip()
        rows.append(
            {
                "title": clip(title, 42),
                "cover": to_text(item.get("cover") or item.get("image")),
                "rating": clip(rating, 16),
                "air_date": clip(item.get("air_date"), 14),
            }
        )
    total_count = max(int(total or 0), len(rows))
    return {
        "kind": "digest",
        "badge": "📺 今日新番",
        "title": "今日更新的日漫",
        "date_label": esc(date_label),
        "weekday_label": esc(weekday_label),
        "items": rows,
        "total": total_count,
        "shown": len(rows),
        "more": max(0, total_count - len(rows)),
        "error": clip(error, 120),
        "footer": clip(footer, 120),
    }


def profile_card(*, stats: dict[str, Any] | None = None, footer: str = "") -> dict:
    """Bangumi 个人主页卡：资料 + 收藏状态/类型/标签/高分作品/最近更新。"""
    stats = stats or {}
    status_rows = [
        {
            "name": clip(row.get("name"), 6),
            "count": int(row.get("count") or 0),
            "pct": max(0, min(100, int(row.get("pct") or 0))),
            "color": to_text(row.get("color")) or "#8b7cf6",
        }
        for row in (stats.get("status_rows") or [])
        if isinstance(row, dict)
    ]
    type_rows = [
        {
            "name": clip(row.get("name"), 8),
            "count": int(row.get("count") or 0),
            "pct": max(0, min(100, int(row.get("pct") or 0))),
            "color": to_text(row.get("color")) or "#8b7cf6",
        }
        for row in (stats.get("type_rows") or [])
        if isinstance(row, dict)
    ]
    tag_rows = [
        {"name": clip(row.get("name"), 14), "count": int(row.get("count") or 0)}
        for row in (stats.get("tag_rows") or [])
        if isinstance(row, dict)
    ]
    top_works = [
        {
            "title": clip(work.get("title"), 26),
            "cover": to_text(work.get("image") or work.get("cover")),
            "rate": int(work.get("rate") or 0),
            "type": clip(work.get("type"), 8),
        }
        for work in (stats.get("top_works") or [])
        if isinstance(work, dict)
    ]
    recent = [
        {
            "title": clip(item.get("title"), 24),
            "status": clip(item.get("status"), 6),
            "rate": int(item.get("rate") or 0),
            "type": clip(item.get("type"), 8),
            "updated": clip(item.get("updated"), 12),
        }
        for item in (stats.get("recent") or [])
        if isinstance(item, dict)
    ]
    avg_score = float(stats.get("avg_score") or 0.0)
    return {
        "kind": "profile",
        "badge": "BANGUMI PROFILE",
        "nickname": clip(stats.get("nickname") or "Bangumi 用户", 24),
        "username": clip(stats.get("username"), 28),
        "user_id": int(stats.get("user_id") or 0),
        "avatar": to_text(stats.get("avatar")),
        "sign": clip(stats.get("sign"), 90) if stats.get("sign") else "",
        "reg_time": clip(stats.get("reg_time"), 12),
        "total": int(stats.get("total") or 0),
        "rated_count": int(stats.get("rated_count") or 0),
        "avg_score_text": f"{avg_score:.2f}",
        "episode_total": int(stats.get("episode_total") or 0),
        "comment_count": int(stats.get("comment_count") or 0),
        "status_rows": status_rows,
        "type_rows": type_rows,
        "tag_rows": tag_rows,
        "top_works": top_works,
        "recent": recent,
        "updated_label": clip(stats.get("updated_label"), 20),
        "truncated": bool(stats.get("truncated")),
        "truncated_note": clip(stats.get("truncated_note"), 80),
        "footer": clip(footer, 120),
    }


_CARD_TONES = {"pink", "blue", "violet", "rose", "mint", "amber"}


def _safe_tone(value: Any, default: str = "blue") -> str:
    tone = to_text(value).strip()
    return tone if tone in _CARD_TONES else default


def guide_card(payload: dict[str, Any], *, logo: str = "") -> dict:
    """图文使用指南卡（`/冻鳗`、`/冻鳗 指南`）。"""
    steps = []
    for step in payload.get("steps") or []:
        if not isinstance(step, dict):
            continue
        steps.append(
            {
                "icon": esc(step.get("icon") or "✦"),
                "title": esc(step.get("title") or ""),
                "cmd": esc(step.get("cmd") or ""),
            }
        )
    sections = []
    for section in payload.get("sections") or []:
        if not isinstance(section, dict):
            continue
        items = []
        for item in section.get("items") or []:
            if not isinstance(item, dict):
                continue
            items.append(
                {
                    "cmd": esc(item.get("cmd") or ""),
                    "desc": esc(item.get("desc") or ""),
                }
            )
        sections.append(
            {
                "icon": esc(section.get("icon") or "✦"),
                "title": esc(section.get("title") or ""),
                "tone": _safe_tone(section.get("tone")),
                "items": items,
            }
        )
    tips = [esc(tip) for tip in (payload.get("tips") or []) if to_text(tip).strip()]
    promo = payload.get("promo") if isinstance(payload.get("promo"), dict) else {}
    logo_uri = to_text(logo)
    if not logo_uri.startswith("data:image/"):
        logo_uri = ""
    return {
        "kind": "guide",
        "badge": esc(payload.get("badge") or "AstrBot · ACGN 综合助手"),
        "title": esc(payload.get("title") or "我是冻鳗糕手"),
        "subtitle": esc(payload.get("subtitle") or "ACGN 综合使用指南"),
        "tagline": esc(payload.get("tagline") or ""),
        "version": esc(payload.get("version") or ""),
        "logo": logo_uri,
        "steps": steps,
        "sections": sections,
        "tips": tips,
        "tip_title": esc(payload.get("tip_title") or "小技巧"),
        "footer": esc(payload.get("footer") or ""),
        "promo_left": esc(promo.get("left") or ""),
        "promo_right": esc(promo.get("right") or ""),
        "watermark": to_text(payload.get("watermark") or "我是冻鳗糕手"),
    }


def compare_card(
    *,
    title: str,
    original: str = "",
    subtitle: str = "",
    covers: dict[str, Any] | None = None,
    sides: Iterable[dict[str, Any]] | None = None,
    rows: Iterable[dict[str, Any]] | None = None,
    tags: dict[str, Any] | None = None,
    synopsis: str = "",
    links: Iterable[dict[str, Any]] | None = None,
    delta: str = "",
    note: str = "",
) -> dict:
    """Bangumi × AniList 多站评分对比卡。"""

    def _attr(value: Any) -> str:
        return html.escape(to_text(value), quote=True)

    cover_map = covers or {}
    sides_out: list[dict[str, Any]] = []
    for side in sides or []:
        if not isinstance(side, dict):
            continue
        key = to_text(side.get("key"))
        stats = []
        for stat in side.get("stats") or []:
            if not isinstance(stat, dict):
                continue
            stats.append(
                {
                    "label": esc(stat.get("label") or ""),
                    "value": esc(stat.get("value") or "—"),
                }
            )
        try:
            bar = max(0, min(100, int(float(side.get("bar") or 0))))
        except (TypeError, ValueError):
            bar = 0
        sides_out.append(
            {
                "key": esc(key),
                "name": esc(side.get("name") or key),
                "tone": "pink" if key == "bgm" else "blue",
                "matched": bool(side.get("matched", True)),
                "score": esc(side.get("score") or "—"),
                "unit": esc(side.get("unit") or ""),
                "score_note": esc(side.get("score_note") or ""),
                "bar": bar,
                "stats": stats,
            }
        )
    rows_out = [
        {
            "label": esc(row.get("label") or ""),
            "left": esc(row.get("left") or "—"),
            "right": esc(row.get("right") or "—"),
        }
        for row in (rows or [])
        if isinstance(row, dict)
    ]
    tag_map = tags or {}
    tags_out = {
        "bgm": [esc(tag) for tag in (tag_map.get("bgm") or []) if to_text(tag).strip()],
        "anilist": [esc(tag) for tag in (tag_map.get("anilist") or []) if to_text(tag).strip()],
    }
    links_out = [
        {
            "label": esc(link.get("label") or ""),
            "text": esc(link.get("text") or ""),
            "url": _attr(link.get("url") or ""),
        }
        for link in (links or [])
        if isinstance(link, dict)
    ]
    return {
        "kind": "compare",
        "badge": "多站评分对比",
        "source": "Bangumi × AniList",
        "title": clip(title, 48) or "（无标题）",
        "original": clip(original, 70),
        "subtitle": clip(subtitle, 92),
        "cover_bgm": _attr(cover_map.get("bgm")),
        "cover_anilist": _attr(cover_map.get("anilist")),
        "sides": sides_out,
        "rows": rows_out,
        "tags_bgm": tags_out["bgm"],
        "tags_anilist": tags_out["anilist"],
        "synopsis": clip(synopsis, 190),
        "links": links_out,
        "delta": clip(delta, 70),
        "note": clip(note, 110),
        "watermark": "我是冻鳗糕手",
    }
