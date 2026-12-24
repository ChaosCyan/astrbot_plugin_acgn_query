"""萌娘百科（Moegirlpedia）MediaWiki API 客户端。

全部请求均为**匿名只读**调用：无需登录、不接收也不保存任何账号凭证。

实测结论（2026-10，zh.moegirl.org.cn）：
  ✅ action=opensearch                     搜索（匿名可用，标题前缀匹配）
  ✅ action=query&prop=extracts            条目正文/简介（匿名可用，支持 redirects）
  ✅ action=query&prop=pageimages          条目配图（匿名可用）
  ❌ action=query&list=search              匿名被拒（action-notallowed）
  ❌ action=parse                          匿名被拒
  ❌ action=query&list=categorymembers     匿名被拒

因此：搜索使用 opensearch（标题前缀匹配）、正文使用 extracts、配图使用 pageimages。
"""

from __future__ import annotations

import re
import time
import urllib.parse
from typing import Any

from .http import HttpClient, HttpError
from .utils import clamp, normalize, to_text, truncate
from .wikiinfo import extract_facts

# 章节标题形如 "== 简介 ==" 或 "=== 人物特点 ==="
_SECTION_RE = re.compile(r"^(={2,6})\s*(.+?)\s*\1\s*$", re.MULTILINE)

# 全角/半角括号的批量替换对：同时替换左右，避免生成混搭变体
_BRACKET_PAIRS = (
    ("(", "（", ")", "）"),
    ("（", "(", "）", ")"),
)


def bracket_variants(title: str) -> list[str]:
    """生成标题的括号变体：半角 <-> 全角（左右括号同时替换）。

    注意必须成对替换：只换一边会得到「贝阿朵莉切(蔚蓝档案）」这类混搭名字，
    而萌百上真实条目是「贝阿朵莉切(蔚蓝档案)」（实测 2026-10）。
    """
    title = to_text(title).strip()
    variants: list[str] = []
    for open_src, open_dst, close_src, close_dst in _BRACKET_PAIRS:
        if open_src in title or close_src in title:
            candidate = title.replace(open_src, open_dst).replace(close_src, close_dst)
            if candidate and candidate != title and candidate not in variants:
                variants.append(candidate)
    return variants


def base_title(title: str) -> str:
    """去掉标题末尾的括号后缀，例如「贝阿朵莉切(魔女)」->「贝阿朵莉切」。"""
    title = to_text(title).strip()
    stripped = re.sub(r"[（(][^（()）]*[)）]\s*$", "", title).strip()
    return stripped if stripped and stripped != title else ""


def primary_title(title: str) -> str:
    """取「·」分隔名前的主名，例如「贝阿朵莉切·卡丝缇莉奥妮」->「贝阿朵莉切」。"""
    title = to_text(title).strip()
    for sep in ("·", "・", "‧"):
        if sep in title:
            head = title.split(sep, 1)[0].strip()
            if head and head != title:
                return head
    return ""


def leading_probe(title: str, *, max_chars: int = 3) -> str:
    """取标题开头的一段作为搜索探针。

    用于「名字既无括号也无分隔符、但整体查不到」的情况，
    例如「完全不存在的条目」->「完全」，借此总能拿到一些相近候选，
    好过让模型面对一句干巴巴的"条目不存在"而开始编造。
    """
    title = to_text(title).strip()
    if len(title) <= 1:
        return ""
    probe = title[:max_chars].strip()
    return probe if probe and probe != title else ""


def clean_page_title(raw: str) -> str:
    """清洗从正文里抄来的标题：去掉 wiki 破折号后缀等噪声。"""
    text = to_text(raw).strip()
    # 消歧义页里形如「贝阿朵莉切(魔女)————《海猫鸣泣之时》系列的登场角色。」
    text = re.split(r"[—\-]{2,}", text)[0].strip()
    return text.strip("　 \t:：,，。.")


def parse_opensearch(payload: Any) -> list[dict]:
    """解析 opensearch 响应为统一的搜索结果结构。"""
    if not isinstance(payload, list) or len(payload) < 4:
        return []
    titles = payload[1] or []
    descriptions = payload[2] or []
    urls = payload[3] or []
    results: list[dict] = []
    for index, title in enumerate(titles):
        title = to_text(title).strip()
        if not title:
            continue
        results.append(
            {
                "title": title,
                "description": to_text(descriptions[index]).strip()
                if index < len(descriptions)
                else "",
                "url": to_text(urls[index]).strip() if index < len(urls) else "",
            }
        )
    return results


def parse_extracts(payload: Any) -> list[dict]:
    """解析 prop=extracts 响应，返回 [{title, extract, pageid}]。"""
    if not isinstance(payload, dict):
        return []
    query = payload.get("query")
    if not isinstance(query, dict):
        return []
    pages: list[dict] = []
    raw_pages = query.get("pages")
    if isinstance(raw_pages, dict):  # formatversion=1
        iterable = raw_pages.values()
    elif isinstance(raw_pages, list):  # formatversion=2
        iterable = raw_pages
    else:
        return []
    for page in iterable:
        if not isinstance(page, dict):
            continue
        thumbnail = page.get("thumbnail") if isinstance(page.get("thumbnail"), dict) else {}
        pages.append(
            {
                "pageid": page.get("pageid"),
                "title": to_text(page.get("title")),
                "extract": to_text(page.get("extract")),
                "missing": bool(page.get("missing")),
                # 条目配图（prop=pageimages 返回的缩略图地址，可能为空）
                "image": to_text(thumbnail.get("source")),
            }
        )
    return pages


def split_sections(text: str) -> list[tuple[str, str]]:
    """把 extracts 文本按 MediaWiki 标题切分为 (标题, 内容) 列表。"""
    text = normalize(text)
    if not text:
        return []
    matches = list(_SECTION_RE.finditer(text))
    if not matches:
        return [("", text)]
    sections: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        title = match.group(2).strip()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if title or body:
            sections.append((title, body))
    return sections


class MoegirlClient:
    """封装萌娘百科 MediaWiki API。"""

    def __init__(
        self,
        http: HttpClient,
        *,
        api_base: str = "https://zh.moegirl.org.cn",
        fallback_api_base: str = "https://mzh.moegirl.org.cn",
        search_limit: int = 5,
        extract_max_chars: int = 1200,
        facts_ttl: int = 1800,
    ) -> None:
        self.http = http
        self.api_base = (api_base or "https://zh.moegirl.org.cn").rstrip("/")
        self.fallback_api_base = (fallback_api_base or "").rstrip("/")
        self.search_limit = clamp(search_limit, 1, 20, 5)
        self.extract_max_chars = clamp(extract_max_chars, 200, 8000, 1200)
        self._facts_ttl = max(0, int(facts_ttl))
        self._facts_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    async def _request(self, params: dict[str, Any], *, cache_key: str | None = None) -> Any:
        """匿名调用 api.php，主地址失败时自动尝试备用地址。"""
        query = dict(params)
        query.setdefault("format", "json")
        query.setdefault("formatversion", "2")

        bases = [self.api_base]
        if self.fallback_api_base and self.fallback_api_base != self.api_base:
            bases.append(self.fallback_api_base)

        last_error: Exception | None = None
        for base in bases:
            url = f"{base}/api.php"
            key = f"{cache_key}@{base}" if cache_key else None
            try:
                payload = await self.http.get_json(url, params=query, cache_key=key)
                if isinstance(payload, dict) and payload.get("error"):
                    error = payload["error"]
                    code = to_text(error.get("code"))
                    info = to_text(error.get("info"))
                    raise HttpError(f"萌娘百科接口错误：{code} {info}", url=url)
                return payload
            except HttpError as exc:
                last_error = exc
                continue

        if last_error is not None:
            raise last_error
        raise HttpError("萌娘百科请求失败：未获得任何响应")

    # ------------------------------------------------------------- 对外接口
    async def search(self, keyword: str, *, limit: int | None = None) -> list[dict]:
        """搜索条目（匿名 opensearch，标题前缀匹配）。

        萌娘百科的匿名接口只支持按标题开头匹配：输入「御坂」可以命中「御坂美琴」，
        输入「超电磁炮」不会命中。正文与配图接口匿名完全可用，不受影响。
        """
        keyword = to_text(keyword).strip()
        if not keyword:
            return []
        count = clamp(limit if limit is not None else self.search_limit, 1, 20, self.search_limit)
        payload = await self._request(
            {"action": "opensearch", "search": keyword, "limit": count, "namespace": 0},
            cache_key=f"moegirl:opensearch:{keyword}:{count}",
        )
        return parse_opensearch(payload)

    async def _fetch_extract(
        self,
        title: str,
        *,
        intro_only: bool = False,
    ) -> tuple[bool, str, dict]:
        """公开接口的底层实现，返回 (是否命中, 错误原因, 原始 page 字典)。"""
        params: dict[str, Any] = {
            "action": "query",
            # extracts 取正文，pageimages 取条目配图（匿名均可用）
            "prop": "extracts|pageimages",
            "titles": to_text(title).strip(),
            "explaintext": 1,
            # 注意：必须是 wiki 格式。plain 格式不会输出 "== 标题 ==" 标记，
            # 会导致章节无法定位（实测 2026-10）。
            "exsectionformat": "wiki",
            "redirects": 1,
            "piprop": "thumbnail",
            "pithumbsize": 600,
        }
        if intro_only:
            params["exintro"] = 1

        payload = await self._request(
            params,
            cache_key=f"moegirl:extract:{title}:{int(intro_only)}",
        )
        pages = parse_extracts(payload)
        if not pages:
            return False, "萌娘百科没有返回内容", {}
        page = pages[0]
        if page.get("missing"):
            return False, "条目不存在", page
        return True, "", page

    @staticmethod
    def _build_page(page: dict, *, limit: int, section: str, title: str, note: str = "") -> dict:
        raw_text = normalize(page.get("extract") or "")
        sections = split_sections(raw_text)
        matched_section = ""
        if section:
            section_key = to_text(section).strip()
            for name, body in sections:
                if section_key and section_key in name:
                    raw_text = body
                    matched_section = name
                    break
        content = truncate(raw_text, limit)
        resolved_title = page.get("title") or title
        url = f"https://zh.moegirl.org.cn/{urllib.parse.quote(resolved_title)}"
        return {
            "title": resolved_title,
            "pageid": page.get("pageid"),
            "content": content,
            "truncated": len(normalize(page.get("extract") or "")) > limit,
            "full_length": len(normalize(page.get("extract") or "")),
            "sections": [name for name, _ in sections if name][:20],
            "matched_section": matched_section,
            "url": url,
            "note": note,
            "image": to_text(page.get("image")),
        }

    async def get_page(
        self,
        title: str,
        *,
        intro_only: bool = False,
        max_chars: int | None = None,
        section: str = "",
    ) -> dict:
        """获取条目正文（extracts），标题不做任何回退处理。"""
        title = to_text(title).strip()
        if not title:
            raise HttpError("条目名不能为空")
        limit = clamp(
            max_chars if max_chars is not None else self.extract_max_chars,
            200,
            20000,
            self.extract_max_chars,
        )
        ok, reason, page = await self._fetch_extract(title, intro_only=intro_only)
        if not ok:
            raise HttpError(f"萌娘百科上没有「{title}」这个条目（{reason}）")
        return self._build_page(page, limit=limit, section=section, title=title)

    async def suggest_titles(self, keyword: str, *, limit: int = 8) -> list[str]:
        """用 opensearch 给出相近的条目名建议（匿名可用）。

        注意：opensearch 是**前缀匹配**，拿一个完整长名去搜往往返回空，
        所以会退化为用主名/首段再试一次。
        """
        keyword = clean_page_title(keyword)
        if not keyword:
            return []
        for probe in (
            keyword,
            primary_title(keyword),
            base_title(keyword),
            leading_probe(keyword),
        ):
            if not probe:
                continue
            # 网络/HTTP 故障直接向上抛，不能吞掉后假装「没有建议」
            results = await self.search(probe, limit=limit)
            titles = [item.get("title") or "" for item in results if item.get("title")]
            if titles:
                return titles
        return []

    async def fetch_title_images(self, titles: list[str], *, width: int = 400) -> dict[str, str]:
        """批量获取多个条目的配图（一次 API 请求，匿名可用）。

        返回 ``{条目标题: 缩略图 URL}``，没有配图的标题不会出现在结果里。
        用于候选卡缩略图，以及消歧义页无配图时借用同名词条的图。
        """
        cleaned: list[str] = []
        for title in titles or []:
            title = to_text(title).strip()
            if title and title not in cleaned:
                cleaned.append(title)
        if not cleaned:
            return {}
        payload = await self._request(
            {
                "action": "query",
                "prop": "pageimages",
                "piprop": "thumbnail",
                "pithumbsize": max(80, int(width)),
                "titles": "|".join(cleaned[:20]),
                "redirects": 1,
            },
            cache_key=f"moegirl:pageimages:{'|'.join(cleaned[:20])}:{width}",
        )
        images: dict[str, str] = {}
        query = payload.get("query") if isinstance(payload, dict) else None
        if not isinstance(query, dict):
            return images
        pages = query.get("pages")
        if isinstance(pages, dict):  # formatversion=1
            pages = list(pages.values())
        if not isinstance(pages, list):
            return images

        # 重定向/规范化：把「请求名」映射到「实际标题」，否则候选条目拿不到图
        aliases: dict[str, str] = {}
        for key in ("normalized", "redirects"):
            for entry in query.get(key) or []:
                if isinstance(entry, dict):
                    src = to_text(entry.get("from"))
                    dst = to_text(entry.get("to"))
                    if src and dst:
                        aliases[src] = dst

        by_title: dict[str, str] = {}
        for page in pages:
            if not isinstance(page, dict) or page.get("missing"):
                continue
            thumbnail = page.get("thumbnail") if isinstance(page.get("thumbnail"), dict) else {}
            source = to_text(thumbnail.get("source"))
            title = to_text(page.get("title"))
            if source and title:
                by_title[title] = source
                images[title] = source
        for alias, actual in aliases.items():
            if actual in by_title:
                images[alias] = by_title[actual]
        return images

    async def get_wiki_facts(self, title: str) -> dict[str, Any]:
        """抓取条目渲染 HTML 并解析信息框 / 资料表（extracts 接口不含表格）。

        返回 ``{"basic": [...], "extra": [...], "extra_title": str}``；失败时返回空结构，
        不影响正文与图片查询。页面 HTML 较大，这里只缓存解析后的精简字段（最多 64 条）。
        """
        title = to_text(title).strip()
        empty: dict[str, Any] = {"basic": [], "extra": [], "extra_title": ""}
        if not title:
            return empty
        cached = self._facts_cache.get(title)
        if cached is not None:
            cached_at, cached_facts = cached
            if self._facts_ttl > 0 and time.monotonic() - cached_at < self._facts_ttl:
                return cached_facts
            self._facts_cache.pop(title, None)
        bases = [self.api_base]
        if self.fallback_api_base and self.fallback_api_base != self.api_base:
            bases.append(self.fallback_api_base)
        html = ""
        for base in bases:
            url = f"{base}/{urllib.parse.quote(title, safe='/')}"
            try:
                html = await self.http.get_text(url)
            except HttpError:
                continue
            if html:
                break
        facts = extract_facts(html) if html else dict(empty)
        if len(self._facts_cache) >= 64:
            self._facts_cache.clear()
        self._facts_cache[title] = (time.monotonic(), facts)
        return facts

    async def resolve_title(self, title: str) -> tuple[str, str, list[str]]:
        """把用户/模型给的标题解析为真实存在的条目名（仅返回名称与说明）。

        解析顺序：原样 -> 括号全角/半角成对互换 -> 去括号主条目（校验确实提到原名）
        -> 「·」分隔主名。仍失败则返回 opensearch 候选清单。
        """
        resolved, note, suggestions, _page = await self.resolve_title_page(title)
        return resolved, note, suggestions

    async def resolve_title_page(
        self, title: str, *, intro_only: bool = False
    ) -> tuple[str, str, list[str], dict]:
        """解析标题并**顺带返回已取到的正文**，避免重复请求同一标题。

        返回 ``(条目名, 说明, 候选清单, 原始页面字典)``。
        """
        original = clean_page_title(title)
        if not original:
            return "", "条目名不能为空", [], {}
        tried: list[str] = []
        first_page: dict = {}

        candidates: list[str] = [original]
        candidates.extend(bracket_variants(original))
        base = base_title(original)
        if base:
            candidates.append(base)
        primary = primary_title(original)
        if primary:
            candidates.append(primary)

        for candidate in candidates:
            if candidate in tried:
                continue
            tried.append(candidate)
            # 标题不存在会返回 (False, "条目不存在", ...)；HttpError 是网络/服务故障，
            # 换标题变体不会解决，直接抛出，避免 4 个变体 + 4 个搜索建议串行等待超时。
            ok, _reason, page = await self._fetch_extract(candidate, intro_only=intro_only)
            if not ok:
                continue
            if candidate == original:
                return candidate, "", [], page
            # 回退命中的页面必须确实提到原标题，否则容易把用户带到错误条目
            if candidate in (base, primary):
                raw = normalize(page.get("extract") or "")
                if original in raw or candidate in raw:
                    note = (
                        f"提示：「{original}」本身不是独立条目，以下内容来自主条目「{candidate}」，"
                        f"其中包含该名称的相关段落。"
                    )
                    return candidate, note, [], page
                continue
            note = f"提示：「{original}」不存在，已自动改用「{candidate}」。"
            return candidate, note, [], page

        suggestions = await self.suggest_titles(base or primary or original)
        return "", f"萌百上没有「{original}」这个条目。", suggestions, first_page

    async def get_page_resolved(
        self,
        title: str,
        *,
        intro_only: bool = False,
        max_chars: int | None = None,
        section: str = "",
    ) -> dict:
        """带标题回退的取正文：找不到时自动尝试变体并给出候选清单。

        注意：解析与取正文在**同一次请求**内完成，不会对同一标题请求两次。
        """
        resolved, note, suggestions, page = await self.resolve_title_page(
            title, intro_only=intro_only
        )
        if not resolved or not page:
            hint = ""
            if suggestions:
                shown = "、".join(suggestions[:8])
                hint = (
                    f"\n萌百上相近的条目有：{shown}。"
                    "请从中选择合适的条目名重新查询；注意同名角色常带作品名括号。"
                )
            raise HttpError(f"{note}{hint}")

        limit = clamp(
            max_chars if max_chars is not None else self.extract_max_chars,
            200,
            20000,
            self.extract_max_chars,
        )
        result = self._build_page(page, limit=limit, section=section, title=resolved)
        if note:
            result["note"] = note
        return result


# ------------------------------------------------------------------ 格式化器
def format_search_results(results: list[dict], keyword: str) -> str:
    """格式化萌娘百科搜索结果。"""
    if not results:
        hint = (
            "\n提示：萌娘百科搜索为标题前缀匹配（匿名公开接口），只能匹配标题开头。"
            "可以换用更短的标题开头，或直接使用准确的条目名。"
        )
        return f"萌娘百科中没有找到与「{keyword}」相关的条目。{hint}"

    lines = [f"萌娘百科搜索「{keyword}」（标题前缀匹配），共 {len(results)} 条：", ""]
    for index, item in enumerate(results, start=1):
        title = item.get("title") or ""
        lines.append(f"{index}. {title}")
        snippet = item.get("description") or ""
        if snippet:
            lines.append(f"   {truncate(snippet, 120, '…')}")
        lines.append("")
    lines.append(
        "请从上面的条目名中选择最匹配的一个，再用 moegirl_article 打开它；"
        "注意同名角色会带作品名括号（如「某某(作品名)」）。"
    )
    return "\n".join(lines).strip()


def format_facts(
    facts: Any, *, max_basic: int = 12, max_extra: int = 12, max_value: int = 120
) -> str:
    """把 get_wiki_facts() 的结构化字段变成文本（LLM 工具与纯文本模式用）。

    extracts 会丢表格，没有这段的话模型/文本用户看不到「基本信息」与资料表字段。
    """
    if not isinstance(facts, dict):
        return ""
    blocks: list[str] = []

    def add_block(heading: str, rows: Any, cap: int) -> None:
        if not isinstance(rows, list) or not rows:
            return
        lines = [f"【{heading}】"]
        for item in rows[:cap]:
            if not isinstance(item, dict):
                continue
            label = to_text(item.get("label")).strip()
            value = to_text(item.get("value")).strip()
            if label and value:
                lines.append(f"- {label}：{truncate(value, max_value, '…')}")
        if len(lines) > 1:
            if len(rows) > cap:
                lines.append(f"（还有 {len(rows) - cap} 项未显示）")
            blocks.append("\n".join(lines))

    add_block("基本信息", facts.get("basic"), max_basic)
    extra_title = to_text(facts.get("extra_title")) or "资料表"
    add_block(extra_title, facts.get("extra"), max_extra)
    return "\n\n".join(blocks)


def format_page(
    page: dict,
    section_hint: str = "",
    *,
    include_link: bool = True,
    facts: Any = None,
) -> str:
    """格式化萌娘百科条目正文。

    ``facts`` 为 ``get_wiki_facts()`` 的结果；提供时会把信息框/资料表字段放在正文之前，
    补足 extracts 接口丢表格导致的信息缺失。
    """
    title = page.get("title") or ""
    lines = [f"萌娘百科：{title}"]
    note = to_text(page.get("note"))
    if note:
        lines.append(note)
    if section_hint:
        lines.append(f"（已定位章节：{section_hint}）")
    else:
        sections = page.get("sections") or []
        if sections:
            lines.append(f"章节：{'、'.join(sections[:10])}")
    chunks = ["\n".join(lines)]
    fact_text = format_facts(facts)
    if fact_text:
        chunks.append(fact_text)
    chunks.append(page.get("content") or "（无内容）")
    if page.get("truncated"):
        chunks.append(f"（正文共约 {page.get('full_length', 0)} 字，以上为节选）")
    if include_link and page.get("url"):
        chunks.append(f"链接：{page['url']}")
    return "\n\n".join(chunk for chunk in chunks if chunk)
