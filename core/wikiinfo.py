"""从萌娘百科渲染后的页面 HTML 里提取信息框 / 资料表（仅用标准库）。

背景
----
萌娘百科的 ``prop=extracts`` 接口会**丢弃表格**：人物页面上最精华的「基本信息」
（本名 / 别号 / 发色 / 瞳色 / 身高 / 年龄 / 声优 / 萌点 / 所属团体…）以及
「学园都市：书库 的资料」这类资料表在 extracts 文本里只剩空章节。

因此这里对页面的渲染 HTML 做一个轻量解析：

- ``.moe-infobox``：人物信息框是一个个两列的 ``div`` 行（标签 + 值）；
- ``.acml-dataPanel table``：资料表里每行两格 ``td`` 是「标签 / 值」，
  重复的标签（例如多次出现的「资料分类」）合并，带编号的标签
  （具体表现1..6）归并成「具体表现」。

只依赖 ``html.parser``，不增加运行时第三方依赖；解析失败时调用方得到空结果，
不影响正文查询。
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any

_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
# 这些标签里的文本不属于正文（样式/脚本/脚注上标）
_SKIP_TEXT_TAGS = {"style", "script", "noscript", "sup"}
_NUMBERED_LABEL_RE = re.compile(r"^(.+?)(\d+)$")
_WHITESPACE_RE = re.compile(r"\s+")
_CJK = "\u3400-\u9fff"
_CJK_LATIN_RE = re.compile(rf"([{_CJK}])([A-Za-z])")
_LATIN_CJK_RE = re.compile(rf"([A-Za-z])([{_CJK}])")
_MAX_HTML_CHARS = 4 * 1024 * 1024


def _space_mixed(text: str) -> str:
    """中英混排加空格：``一方通行Accelerator`` -> ``一方通行 Accelerator``。"""
    text = _CJK_LATIN_RE.sub(r"\1 \2", text)
    return _LATIN_CJK_RE.sub(r"\1 \2", text)


class _Node:
    """极简 DOM 节点。"""

    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tag = tag
        self.attrs = {key: (value or "") for key, value in attrs}
        self.children: list[Any] = []

    def classes(self) -> list[str]:
        return (self.attrs.get("class") or "").split()


class _TreeBuilder(HTMLParser):
    """容错的 HTML -> 树 构造器（浏览器发出的页面是良性 HTML）。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", [])
        self._stack: list[_Node] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, attrs)
        self._stack[-1].children.append(node)
        if tag not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._stack[-1].children.append(_Node(tag, attrs))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == tag:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)


def _parse_html(html: str) -> _Node:
    builder = _TreeBuilder()
    builder.feed(html or "")
    builder.close()
    return builder.root


def _walk(node: _Node):
    """深度优先遍历所有元素节点（含 node 自身）。"""
    stack = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, _Node):
            yield current
            stack.extend(child for child in reversed(current.children) if isinstance(child, _Node))


def _find_with_class(root: _Node, class_name: str) -> list[_Node]:
    return [node for node in _walk(root) if class_name in node.classes()]


def _node_text(node: _Node) -> str:
    """取节点可见文本：跳过 style/script/sup，<br> 视作空格，压平空白。"""
    parts: list[str] = []
    stack: list[Any] = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            parts.append(current)
            continue
        if not isinstance(current, _Node):
            continue
        if current.tag in _SKIP_TEXT_TAGS:
            continue
        if current.tag == "br":
            parts.append(" ")
            continue
        stack.extend(reversed(current.children))
    text = "".join(parts)
    text = text.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    return _WHITESPACE_RE.sub(" ", text).strip()


def _clean_label(label: str) -> str:
    return label.strip(" ：:·\u00a0")


def _merge_fact(facts: list[dict[str, str]], index: dict[str, int], label: str, value: str) -> None:
    """合并同名标签；带数字后缀的标签归为同一组（具体表现1..6 -> 具体表现）。"""
    label = _clean_label(label)
    value = _space_mixed(value.strip())
    if not label or not value:
        return
    if len(label) > 16:  # 明显不是字段名（多半是整段说明）
        return
    match = _NUMBERED_LABEL_RE.match(label)
    group = match.group(1).strip() if match else label
    existing = index.get(group)
    if existing is None:
        index[group] = len(facts)
        facts.append({"label": group, "value": value})
        return
    old = facts[existing]["value"]
    if value not in old.split("、"):
        facts[existing]["value"] = f"{old}、{value}" if old else value


def extract_facts(html: str) -> dict[str, Any]:
    """解析页面 HTML，返回 ``{"basic": [...], "extra": [...], "extra_title": str}``。

    - ``basic``：来自人物信息框（``.moe-infobox``）的标签→值；
    - ``extra``：来自 ``.acml-dataPanel`` 资料表（如学园都市书库资料）；
    - ``extra_title``：资料表的标题（取表格里含「资料」的文字）。
    """
    result: dict[str, Any] = {"basic": [], "extra": [], "extra_title": ""}
    if not html or len(html) > _MAX_HTML_CHARS:
        return result
    try:
        root = _parse_html(html)
    except Exception:  # noqa: BLE001 - 解析失败对查询是静默可降级的
        return result

    basic: list[dict[str, str]] = []
    basic_seen: set[str] = set()
    for box in _find_with_class(root, "moe-infobox"):
        for child in box.children:
            if not isinstance(child, _Node) or child.tag != "div":
                continue
            kids = [item for item in child.children if isinstance(item, _Node)]
            if len(kids) != 2 or kids[0].tag != "div" or kids[1].tag != "div":
                continue
            label = _node_text(kids[0])
            value = _node_text(kids[1])
            if not label or not value or len(label) > 16 or label in basic_seen:
                continue
            basic_seen.add(label)
            basic.append({"label": label, "value": _space_mixed(value)})

    # 旧版信息框：table.moe-infobox（部分条目仍用这种表格布局，如「鹿目圆」），
    # 每行两格 td/th 同样是「标签 / 值」。
    for table in (
        node for node in _walk(root) if node.tag == "table" and "moe-infobox" in node.classes()
    ):
        for row in (node for node in _walk(table) if node.tag == "tr"):
            cells = [
                cell
                for cell in row.children
                if isinstance(cell, _Node) and cell.tag in ("td", "th")
            ]
            if len(cells) != 2:
                continue
            label = _node_text(cells[0])
            value = _node_text(cells[1])
            if not label or not value or len(label) > 16 or label in basic_seen:
                continue
            basic_seen.add(label)
            basic.append({"label": label, "value": _space_mixed(value)})

    extra: list[dict[str, str]] = []
    extra_index: dict[str, int] = {}
    extra_title = ""
    for panel in _find_with_class(root, "acml-dataPanel"):
        for table in (node for node in _walk(panel) if node.tag == "table"):
            for row in (node for node in _walk(table) if node.tag == "tr"):
                cells = [
                    cell
                    for cell in row.children
                    if isinstance(cell, _Node) and cell.tag in ("td", "th")
                ]
                if len(cells) == 2:
                    label = _node_text(cells[0])
                    value = _node_text(cells[1])
                    if label and value:
                        _merge_fact(extra, extra_index, label, value)
                elif len(cells) == 1 and not extra_title:
                    title = _node_text(cells[0])
                    if title and len(title) <= 30 and "资料" in title and title not in ("机密",):
                        extra_title = title

    result["basic"] = basic
    result["extra"] = extra
    result["extra_title"] = extra_title
    return result


def has_facts(facts: dict[str, Any] | None) -> bool:
    """是否存在可展示的结构化信息。"""
    if not isinstance(facts, dict):
        return False
    return bool(facts.get("basic") or facts.get("extra"))


__all__ = ["extract_facts", "has_facts"]
