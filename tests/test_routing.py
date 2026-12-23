"""Offline tests for source-routing guidance in tool descriptions and Moegirl
title resolution.

Covers the two behavioural fixes:
  1) tool descriptions must tell the model WHEN to query and WHICH site to use
     (Bangumi = structured data, Moegirl = narrative content);
  2) Moegirl titles must resolve through bracket variants / base titles and
     give候选 suggestions instead of silently failing.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
PARENT = PLUGIN_ROOT.parent
for path in (str(PLUGIN_ROOT), str(PARENT)):
    if path not in sys.path:
        sys.path.insert(0, path)

# reuse the astrbot stubs from the contract test
import importlib  # noqa: E402

import test_tools_contract as base  # noqa: E402

PACKAGE = base.PACKAGE
moe_mod = importlib.import_module(f"{PACKAGE}.core.moegirl")
tools_mod = importlib.import_module(f"{PACKAGE}.tools.acgn")
http_mod = importlib.import_module(f"{PACKAGE}.core.http")

PASS = 0
FAIL = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS  {label}")
    else:
        FAIL += 1
        print(f"  FAIL  {label}  {detail}")


# ------------------------------------------------------------ title helpers
def test_title_helpers() -> None:
    print("\n[1] 标题变体辅助函数")
    # 成对替换：必须生成正确的半角形式，而不是混搭
    variants = moe_mod.bracket_variants("贝阿朵莉切（蔚蓝档案）")
    check("全角 -> 半角 成对替换", variants == ["贝阿朵莉切(蔚蓝档案)"], str(variants))
    back = moe_mod.bracket_variants("贝阿朵莉切(蔚蓝档案)")
    check("半角 -> 全角 成对替换", back == ["贝阿朵莉切（蔚蓝档案）"], str(back))
    check(
        "不产生混搭变体",
        all(not (("(" in v and "）" in v) or ("（" in v and ")" in v)) for v in variants + back),
    )
    check("无括号时无变体", moe_mod.bracket_variants("御坂美琴") == [])

    check("base_title 去括号", moe_mod.base_title("贝阿朵莉切(魔女)") == "贝阿朵莉切")
    check("base_title 全角", moe_mod.base_title("贝阿朵莉切（魔女）") == "贝阿朵莉切")
    check("base_title 无括号返回空", moe_mod.base_title("御坂美琴") == "")

    check("primary_title 取主名", moe_mod.primary_title("贝阿朵莉切·卡丝缇莉奥妮") == "贝阿朵莉切")
    check("primary_title 无分隔符返回空", moe_mod.primary_title("御坂美琴") == "")

    # 消歧义页里抄来的标题带破折号后缀，必须清洗
    check(
        "clean_page_title 去破折号后缀",
        moe_mod.clean_page_title("贝阿朵莉切(魔女)————《海猫鸣泣之时》系列的登场角色。")
        == "贝阿朵莉切(魔女)",
        moe_mod.clean_page_title("贝阿朵莉切(魔女)————《海猫鸣泣之时》系列的登场角色。"),
    )


# ------------------------------------------------------------ tool routing
def test_tool_routing_descriptions() -> None:
    print("\n[2] 工具描述里的站点分工与「必须先查」约束")
    http = http_mod.HttpClient()
    bgm_client = base.BangumiClient(http)
    moe_client = base.MoegirlClient(http)
    tools = tools_mod.build_tools(tools_mod.ToolContext(bangumi=bgm_client, moegirl=moe_client))
    by_name = {t.name: t for t in tools}

    # 每个工具都必须带"先查询、别凭记忆"的约束
    for name, tool in by_name.items():
        desc = tool.description
        check(f"{name}: 要求先查证而非凭记忆", "不要仅凭你自身的记忆" in desc or "不要" in desc)
        check(f"{name}: 描述了自身用途", len(desc) > 80, f"len={len(desc)}")

    # Moegirl 工具：强调叙述性内容，并明确把数据类问题指向 Bangumi
    moe_article = by_name["moegirl_article"].description
    check("moegirl_article 强调叙述/设定/梗", "叙述" in moe_article and "设定" in moe_article)
    check(
        "moegirl_article 把数据类问题指向 bangumi",
        "bangumi_" in moe_article or "Bangumi" in moe_article,
    )
    check("moegirl_article 提示同名角色带括号", "括号" in moe_article)
    check("moegirl_article 说明会自动回退并给候选", "候选" in moe_article)

    moe_search = by_name["moegirl_search"].description
    check("moegirl_search 提示同名角色多", "同名" in moe_search)

    # Bangumi 工具：强调结构化数据
    bgm_search = by_name["bangumi_search"].description
    for kw in ("评分", "排名", "集数", "声优"):
        check(f"bangumi_search 提到结构化字段「{kw}」", kw in bgm_search)

    bgm_subject = by_name["bangumi_subject"].description
    check(
        "bangumi_subject 说明一次拿到核心资料", "一次" in bgm_subject or "一个工具" in bgm_subject
    )
    check(
        "bangumi_subject 不再要求额外调用 characters/episodes",
        "无需再调" in bgm_subject or "不需要再调" in bgm_subject,
    )

    bgm_chars = by_name["bangumi_characters"].description
    check("bangumi_characters 明确只给名单与CV", "CV" in bgm_chars)
    check(
        "bangumi_characters 把设定/剧情指向萌百",
        "moegirl_article" in bgm_chars or "萌百" in bgm_chars,
    )

    bgm_cal = by_name["bangumi_calendar"].description
    check("bangumi_calendar 说明只覆盖当季", "当季" in bgm_cal)

    print("\n[3] 关键场景的路由指引覆盖度")
    # 把这些常见提问对应的关键词写进描述了吗
    scenarios = {
        "角色设定/身世": ("moegirl_article", ["设定", "经历"]),
        "剧情梗概": ("moegirl_article", ["剧情"]),
        "台词/梗出处": ("moegirl_article", ["梗"]),
        "评分/排名": ("bangumi_search", ["评分", "排名"]),
        "集数与放送时间": ("bangumi_subject", ["集数"]),
        "谁配音": ("bangumi_characters", ["配音"]),
        "有没有续作": ("bangumi_related", ["续作"]),
        "今天更新什么": ("bangumi_calendar", ["今天"]),
        "声优生日": ("bangumi_person", ["生日"]),
    }
    for label, (tool_name, keys) in scenarios.items():
        desc = by_name[tool_name].description
        missing = [k for k in keys if k not in desc]
        check(f"{label} -> {tool_name}", not missing, f"缺少关键词 {missing}")

    # 工具描述会进入每次 LLM 请求的 prompt：保持精简（v1.0 前压缩到 ~1.4k 字符）
    total_desc = sum(len(t.description) for t in tools)
    check("工具描述总量受控（< 1800 字符）", total_desc < 1800, f"total={total_desc}")
    for name, tool in by_name.items():
        check(
            f"{name}: 描述不过长（< 260 字符）",
            len(tool.description) < 260,
            str(len(tool.description)),
        )


# ------------------------------------------------------------ resolution flow
class _FakeClient(moe_mod.MoegirlClient):
    """用桩替掉 HTTP，模拟萌百的"消歧义页链接了不存在的条目"场景。"""

    PAGES = {
        "贝阿朵莉切": "贝阿朵莉切是意大利语女性名，可以指：\n== 贝阿朵莉切 ==\n"
        "贝阿朵莉切(魔女)————《海猫鸣泣之时》系列的登场角色。\n"
        "贝阿朵莉切(蔚蓝档案)————《蔚蓝档案》的登场角色。\n"
        "贝阿朵莉切·卡丝缇莉奥妮，初代贝阿朵莉切\n",
        "贝阿朵莉切(蔚蓝档案)": "贝阿朵莉切是《蔚蓝档案》的登场角色。\n== 简介 ==\n她是阿里乌斯分校的前任统治者。",
    }
    SEARCH = ["贝阿朵莉切", "贝阿朵莉切(蔚蓝档案)", "贝阿朵莉切(三代目)"]

    def __init__(self):  # noqa: D107 - 不调用父类，避免建立真实客户端
        self.api_base = "https://zh.moegirl.org.cn"
        self.fallback_api_base = ""
        self.search_limit = 5
        self.extract_max_chars = 1200
        self.calls: list[str] = []

    async def _fetch_extract(self, title, *, intro_only=False):
        self.calls.append(title)
        if title in self.PAGES:
            return True, "", {"pageid": 1, "title": title, "extract": self.PAGES[title]}
        return False, "条目不存在", {"title": title, "missing": True, "extract": ""}

    async def suggest_titles(self, keyword, *, limit=8):
        return list(self.SEARCH)


def test_resolution_flow() -> None:
    print("\n[4] 标题解析流程（离线模拟）")

    import asyncio

    async def run():
        client = _FakeClient()

        # A. 不存在的名字（消歧义页链接样式）-> 回退到主条目并给出说明
        page = await client.get_page_resolved("贝阿朵莉切(魔女)", max_chars=500)
        check("A 回退到主条目", page["title"] == "贝阿朵莉切", page["title"])
        check("A 带说明", "不是独立条目" in (page.get("note") or ""), page.get("note"))

        # B. 全角括号 -> 自动改写为真实条目
        page2 = await client.get_page_resolved("贝阿朵莉切（蔚蓝档案）", max_chars=500)
        check("B 全角改半角命中", page2["title"] == "贝阿朵莉切(蔚蓝档案)", page2["title"])
        check("B 带改写说明", "自动改用" in (page2.get("note") or ""), page2.get("note"))

        # C. 「·」分隔名 -> 回退主条目
        page3 = await client.get_page_resolved("贝阿朵莉切·卡丝缇莉奥妮", max_chars=500)
        check("C 主名回退", page3["title"] == "贝阿朵莉切", page3["title"])

        # D. 完全不存在 -> 抛错并附候选清单
        try:
            await client.get_page_resolved("完全不存在的条目_zzz")
            check("D 抛错", False, "没有抛错")
        except http_mod.HttpError as exc:
            msg = str(exc)
            check("D 抛错含候选", "贝阿朵莉切(蔚蓝档案)" in msg, msg[:120])
            check("D 提示再次查询", "重新查询" in msg or "条目名" in msg, msg[:120])

        # E. 正常条目直接命中，不产生多余请求
        client2 = _FakeClient()
        page4 = await client2.get_page_resolved("贝阿朵莉切(蔚蓝档案)")
        check("E 直接命中", page4["title"] == "贝阿朵莉切(蔚蓝档案)")
        check("E 只请求一次", client2.calls == ["贝阿朵莉切(蔚蓝档案)"], str(client2.calls))
        check("E 无多余说明", not page4.get("note"))

        # F. 从正文抄来的标题带破折号后缀也能解析
        client3 = _FakeClient()
        page5 = await client3.get_page_resolved("贝阿朵莉切(魔女)————《海猫鸣泣之时》的登场角色。")
        check("F 清洗后仍能回退", page5["title"] == "贝阿朵莉切", page5["title"])

    asyncio.run(run())


def test_format_page_link() -> None:
    print("\n[5] format_page 链接输出")
    page = {
        "title": "御坂美琴",
        "content": "内容",
        "url": "https://zh.moegirl.org.cn/御坂美琴",
        "sections": ["简介"],
        "truncated": False,
        "full_length": 2,
    }
    text = moe_mod.format_page(page)
    check("默认带 1 次链接", text.count("链接：") == 1, str(text.count("链接：")))
    text2 = moe_mod.format_page(page, include_link=False)
    check("include_link=False 不带链接", text2.count("链接：") == 0)
    page["note"] = "提示：来自主条目"
    check("note 会渲染", "来自主条目" in moe_mod.format_page(page))


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: routing & resolution tests")
    print("=" * 60)
    test_title_helpers()
    test_tool_routing_descriptions()
    test_resolution_flow()
    test_format_page_link()
    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
