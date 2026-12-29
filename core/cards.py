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


def list_card(
    *,
    kind: str,
    title: str,
    subtitle: str = "",
    rows: Iterable[dict],
    url: str = "",
    source: str = "Bangumi",
    max_rows: int = 18,
    note: str = "",
) -> dict:
    """通用列表卡（剧集 / 角色 / 关联作品 / 放送 / 人物）。"""
    items: list[dict] = []
    for position, row in enumerate(rows):
        if position >= max_rows:
            break
        items.append(
            {
                "left": esc(to_text(row.get("left"))),
                "main": esc(to_text(row.get("main"))),
                "right": esc(to_text(row.get("right"))),
            }
        )
    total = len(list(rows)) if not isinstance(rows, list) else len(rows)
    return {
        "kind": esc(kind),
        "source": esc(source),
        "title": esc(title),
        "subtitle": clip(subtitle, 90),
        "rows": items,
        "hidden": max(0, total - len(items)),
        "url": to_text(url),
        "note": clip(note, 120),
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
