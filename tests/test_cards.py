"""卡片层测试：数据整形、模板渲染、图片编码。

覆盖第三轮改动：
  1. 只保留关键信息（截断/条数上限）；
  2. 全部图片卡片模板均可被 Jinja2 渲染（含 dict.items 命名坑回归）；
  3. 图片压缩编码与渲染器降级行为。
"""

from __future__ import annotations

import io
import sys
import types
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
PARENT = PLUGIN_ROOT.parent
for path in (str(PLUGIN_ROOT), str(PARENT)):
    if path not in sys.path:
        sys.path.insert(0, path)

import importlib  # noqa: E402

import test_tools_contract as base  # noqa: E402

PACKAGE = base.PACKAGE
cards = importlib.import_module(f"{PACKAGE}.core.cards")
render_mod = importlib.import_module(f"{PACKAGE}.core.render")
http_mod = importlib.import_module(f"{PACKAGE}.core.http")
guide_mod = importlib.import_module(f"{PACKAGE}.core.guide")

import jinja2  # noqa: E402

TEMPLATE_DIR = PLUGIN_ROOT / "templates"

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


def sample_subject() -> dict:
    return {
        "subject": {
            "id": 10380,
            "name": "STEINS;GATE",
            "name_cn": "命运石之门",
            "type": "动画",
            "date": "2011-04-06",
            "platform": "TV",
            "eps_count": 24,
            "rating": "8.8 分 / 40929 人评分",
            "rank": "排名 #8",
            "tags": "科幻、中二病、牧濑红莉栖、嘟嘟噜、空想科学、游戏改、2011年4月、TV、剧情、悬疑",
            "summary": "故事发生在「CHAOS;HEAD」的“涩谷崩坏”事件一年半之后的世界。" * 10,
            "image": "https://lain.bgm.tv/r/400/pic/cover/l/a9/79/10380_YwP4R.jpg",
            "url": "https://bgm.tv/subject/10380",
        },
        "episodes": [
            {
                "sort": i,
                "name": f"第{i}话标题",
                "name_jp": "x",
                "airdate": "2011-04-05",
                "duration": "00:23:40",
            }
            for i in range(1, 21)
        ],
        "characters": [
            {"id": i, "name": f"角色{i}", "relation": "主角", "actors": ["声优A", "声优B"]}
            for i in range(1, 16)
        ],
        "persons": [
            {"id": i, "name": f"制作{i}", "relation": "监督" if i == 1 else "脚本"}
            for i in range(1, 11)
        ],
    }


def sample_page() -> dict:
    paragraph = "↑点这里燃起来\n\n== 简介 ==\n御坂美琴是《魔法禁书目录》的登场角色。"
    return {
        "title": "御坂美琴",
        "content": "\n".join([paragraph] * 6),
        "sections": [f"章节{i}" for i in range(12)],
        "url": "https://zh.moegirl.org.cn/%E5%BE%A1%E5%9D%82%E7%BE%8E%E7%90%B4",
        "note": "提示：来自主条目",
        "truncated": True,
        "full_length": 13321,
        "matched_section": "简介",
    }


def sample_trace_result() -> dict:
    return {
        "matches": [
            {
                "anilist_id": 9253,
                "title": "Steins;Gate",
                "title_english": "Steins;Gate",
                "title_romaji": "Steins;Gate",
                "title_native": "シュタインズ・ゲート",
                "synonyms": [],
                "similarity": 0.96,
                "episode": 2,
                "from_time": 100.0,
                "to_time": 105.0,
                "at_time": 103.0,
                "image": "https://api.trace.moe/image/s1",
                "video": "https://api.trace.moe/video/s1",
                "site_url": "https://anilist.co/anime/9253",
            },
            {
                "anilist_id": 9253,
                "title": "Steins;Gate",
                "similarity": 0.96,
                "episode": 2,
                "from_time": 100.4,
                "to_time": 105.2,
                "image": "https://api.trace.moe/image/s1-dup",
            },
            {
                "anilist_id": 999,
                "title": "Other Show",
                "title_english": "Other Show",
                "similarity": 0.81,
                "episode": 5,
                "from_time": 10.0,
                "to_time": 12.0,
                "image": "https://api.trace.moe/image/s2",
            },
            {
                "anilist_id": 9253,
                "title": "Steins;Gate",
                "similarity": 0.9,
                "episode": 2,
                "from_time": 200.0,
                "to_time": 205.0,
                "image": "https://api.trace.moe/image/s3",
            },
        ],
        "quota": 100,
        "quota_used": 3,
    }


def sample_image_search() -> dict:
    return cards.image_search_card(
        result=sample_trace_result(),
        bgm={
            "id": 10380,
            "name": "STEINS;GATE",
            "name_cn": "命运石之门",
            "type": "动画",
            "date": "2011-04-06",
            "platform": "TV",
            "eps_count": 24,
            "rating": "8.8 分 / 1000 人评分",
            "rank": "排名 #8",
            "tags": "科幻、剧情、2011年4月、TV",
            "summary": "故事发生在涩谷崩坏之后。",
            "image": "https://example.invalid/bgm.jpg",
            "url": "https://bgm.tv/subject/10380",
        },
        anilist={
            "id": 9253,
            "title": "Steins;Gate",
            "title_english": "Steins;Gate",
            "title_romaji": "Steins;Gate",
            "title_native": "シュタインズ・ゲート",
            "score": 89,
            "mean_score": 87,
            "episodes": 24,
            "duration": 24,
            "format": "TV",
            "season_year": 2011,
            "start_date": "2011-04-06",
            "genres": ["Sci-Fi", "Thriller"],
            "tags": ["Time Travel"],
            "popularity": 12345,
            "description": "A story about time travel.",
            "studios": ["White Fox"],
            "site_url": "https://anilist.co/anime/9253",
        },
        query_image="data:image/jpeg;base64,QUERY",
        preview_images=[
            "data:image/jpeg;base64,S1",
            "data:image/jpeg;base64,S2",
            "data:image/jpeg;base64,S3",
            "data:image/jpeg;base64,S4",
        ],
        covers={
            "bgm": "data:image/jpeg;base64,BGM",
            "anilist": "data:image/jpeg;base64,AL",
        },
    )


# --------------------------------------------------------------- 整形
def test_subject_card() -> None:
    print("\n[1] subject_card：关键信息与上限")
    card = cards.subject_card(sample_subject(), cover="data:image/jpeg;base64,AAA", note="已选择 1")
    check("title 中文优先", card["title"] == "命运石之门", card["title"])
    check("original 保留原名", card["original"] == "STEINS;GATE")
    check("chips 含类型/平台/日期/集数", len(card["chips"]) == 4, str(card["chips"]))
    check("score 解析", card["score"] == "8.8", card["score"])
    check("rating_count 解析", card["rating_count"] == "40929", card["rating_count"])
    check("rank 去前缀", card["rank"] == "#8", card["rank"])
    check("tags 上限 8", len(card["tags"]) == 8, str(len(card["tags"])))
    check("summary 截断", len(card["summary"]) < 240, str(len(card["summary"])))
    check("episodes 上限 6", len(card["episodes"]) == 6, str(len(card["episodes"])))
    check("episode_more 正确", card["episode_more"] == 14, str(card["episode_more"]))
    check("characters 上限 6", len(card["characters"]) == 6, str(len(card["characters"])))
    check("character_more 正确", card["character_more"] == 9, str(card["character_more"]))
    check("cv 拼接", card["characters"][0]["cv"] == "声优A、声优B", card["characters"][0]["cv"])
    check("staff 上限 8", len(card["staff"]) == 8, str(len(card["staff"])))
    check("staff_more 正确", card["staff_more"] == 2, str(card["staff_more"]))
    check(
        "staff 姓名/职位",
        card["staff"][0]["name"] == "制作1" and card["staff"][0]["relation"] == "监督",
    )
    check("note 透传", card["note"] == "已选择 1")
    check("cover 透传", card["cover"].startswith("data:image/"))


def test_escaping() -> None:
    print("\n[2] HTML 转义（防止 wiki 文本破坏排版）")
    data = sample_subject()
    data["subject"]["summary"] = "含 <script>alert(1)</script> 与 <b>粗体</b> & 符号"
    card = cards.subject_card(data)
    check(
        "script 被转义", "&lt;script&gt;" in card["summary"] and "<script>" not in card["summary"]
    )
    check("& 被转义", "&amp;" in card["summary"])


def test_wiki_clean() -> None:
    print("\n[3] wiki_clean：去噪声与章节标记")
    raw = "↑点这里燃起来\n== 简介 ==\n正文第一段\n=== 人物特点 ===\n正文第二段\n"
    cleaned = cards.wiki_clean(raw)
    check("去除『点这里』", "点这里" not in cleaned, cleaned)
    check("去除 == 标记", "==" not in cleaned, cleaned)
    check("保留正文", "正文第一段" in cleaned and "正文第二段" in cleaned, cleaned)
    card = cards.moegirl_card(sample_page())
    check("moegirl excerpt 已清洗", "==" not in card["excerpt"] and "点这里" not in card["excerpt"])
    check("moegirl url 已解码", "御坂美琴" in card["url"], card["url"])
    check("moegirl sections 上限", len(card["sections"]) == 6)
    check("moegirl section_more", card["section_more"] == 6)
    check("moegirl chips", len(card["chips"]) == 3, str(card["chips"]))


def test_options_card() -> None:
    print("\n[4] options_card")
    items = [{"title": f"作品{i}", "subtitle": "动画 ｜ 2020"} for i in range(1, 13)]
    card = cards.options_card(
        items, keyword="测试", source="Bangumi", covers={1: "data:a", 2: "data:b"}, max_items=10
    )
    # 回归：键名必须是 options，不能是 items（Jinja2 中 dict.items 是方法）
    check("使用 options 键", "options" in card and "items" not in card)
    check("条目上限", len(card["options"]) == 10, str(len(card["options"])))
    check("hidden 统计", card["hidden"] == 2, str(card["hidden"]))
    check("封面映射", card["options"][0]["cover"] == "data:a")


def sample_calendar_days() -> list[dict]:
    return [
        {
            "weekday_id": 1,
            "weekday": "星期一",
            "items": [
                {
                    "id": 1,
                    "name": "低分作品",
                    "name_original": "Low Score",
                    "air_date": "2026-10-05",
                    "rating": "6.0 分 / 100 人评分",
                    "rating_score": 6.0,
                    "rating_total": 100,
                    "watching": 12,
                    "summary": "低分简介",
                    "image": "https://example.com/1.jpg",
                },
                {
                    "id": 2,
                    "name": "高分作品",
                    "name_original": "High Score",
                    "air_date": "2026-10-05",
                    "rating": "8.5 分 / 200 人评分",
                    "rating_score": 8.5,
                    "rating_total": 200,
                    "watching": 99,
                    "summary": "高分作品简介",
                    "image": "https://example.com/2.jpg",
                },
            ],
        },
        {
            "weekday_id": 3,
            "weekday": "星期三",
            "items": [
                {
                    "id": 3,
                    "name": "周三作品",
                    "name_original": "Wednesday",
                    "air_date": "2026-10-07",
                    "rating": "7.1 分 / 50 人评分",
                    "rating_score": 7.1,
                    "rating_total": 50,
                    "watching": 5,
                    "summary": "周三简介",
                    "image": "https://example.com/3.jpg",
                },
            ],
        },
    ]


def sample_anilist(index: int = 1) -> dict:
    return {
        "id": index,
        "title": f"Show {index}",
        "title_english": f"Show {index}",
        "title_romaji": f"Show {index} Romaji",
        "title_native": f"作品{index}",
        "score": 81 + index,
        "mean_score": 80,
        "popularity": 12345 + index,
        "favourites": 678 + index,
        "format": "TV",
        "episodes": 12,
        "season_year": 2026,
        "status": "RELEASING",
        "next_airing": {"episode": 5, "airing_at": 1790000000},
        "genres": ["Drama", "Mystery"] if index % 2 else ["Action", "Drama"],
        "description": f"<p>第 {index} 部作品简介，讲述一段故事。</p>",
        "cover": f"https://example.com/{index}s.jpg",
        "cover_large": f"https://example.com/{index}l.jpg",
        "site_url": f"https://anilist.co/anime/{index}",
        "studios": ["Studio A"],
        "duration": 24,
        "recommend_rating": 1200 - index * 10,
    }


def sample_subject_raw() -> dict:
    return {
        "id": 10380,
        "name": "STEINS;GATE",
        "name_cn": "命运石之门",
        "type": 2,
        "platform": "TV",
        "date": "2011-04-06",
        "eps": 25,
        "rating": {"score": 8.9, "total": 41535, "rank": 7},
        "tags": [{"name": "科幻"}, {"name": "游戏改"}],
        "images": {"large": "https://example.com/subject.jpg"},
    }


def sample_entity_profile() -> dict:
    return {
        "id": 1,
        "name": "牧濑红莉栖",
        "gender": "女",
        "birthday": "7月25日",
        "blood_type": "O",
        "career": "",
        "summary": "未来道具研究所的成员，傲娇的天才少女。" * 8,
        "image": "https://example.com/char.jpg",
        "url": "https://bgm.tv/character/1",
    }


def test_rich_cards() -> None:
    print("\n[4a] 放送 / 本季 / 推荐 / 作品 / 档案 / 剧集 / 角色 / 相关 / 书架")
    weekly = cards.schedule_card(sample_calendar_days(), max_per_day=1)
    check("放送：按天分组", len(weekly["days"]) == 2 and weekly["groups"] == 2)
    check(
        "放送：总条数/展示/隐藏",
        weekly["total"] == 3 and weekly["shown"] == 2,
        str(weekly["shown"]),
    )
    check("放送：按评分排序", weekly["days"][0]["items"][0]["title"] == "高分作品")
    check(
        "放送：高信息字段",
        weekly["days"][0]["items"][0]["score"] == "8.5"
        and weekly["days"][0]["items"][0]["watching"] == "99",
    )
    check("放送：总览有提示", "发送 /冻鳗 放送 周X" in weekly["note"])
    single = cards.schedule_card(sample_calendar_days(), weekday_id=1)
    check(
        "放送：指定星期显示完整当天",
        single["single"] and len(single["days"]) == 1 and len(single["days"][0]["items"]) == 2,
    )
    check("放送：保留原始顺序的完整数据", single["days"][0]["items"][1]["summary"] == "低分简介")
    empty = cards.schedule_card(sample_calendar_days(), weekday_id=7)
    check("放送：空数据卡", empty["empty"] and empty["days"] == [])

    season = cards.season_card("秋季", 2026, [sample_anilist(1), sample_anilist(2)])
    check("本季：排名与条目", len(season["entries"]) == 2 and season["entries"][1]["rank"] == 2)
    check("本季：英文/罗马音原名", season["entries"][0]["original"] == "Show 1 Romaji")
    check(
        "本季：热度/收藏/评分条",
        season["entries"][0]["popularity"] == "12,346" and season["entries"][0]["score_bar"] == 82,
    )
    check(
        "本季：简介去 HTML",
        "作品简介" in season["entries"][0]["summary"]
        and "<p>" not in season["entries"][0]["summary"],
    )
    check("本季：热门标签与均分", season["top_genres"] and season["stats"][1]["value"] == "82.5")
    check(
        "本季：下集与制作",
        season["entries"][0]["next_label"] == "下集 第5集"
        and season["entries"][0]["studio"] == "Studio A",
    )

    source = sample_anilist(9)
    recs = [sample_anilist(1), sample_anilist(2)]
    recommend = cards.recommend_card(source, recs)
    check(
        "推荐：源作品标题",
        "Show 9" in recommend["title"] and recommend["source_info"]["cover"] == "",
    )
    check(
        "推荐：条目数与均分",
        len(recommend["entries"]) == 2 and recommend["stats"][1]["value"] == "82.5",
    )
    check(
        "推荐：推荐票与来源",
        recommend["entries"][0]["votes"] == "1,190" and recommend["source"] == "AniList 推荐",
    )

    profile = {
        "id": 258,
        "name": "花泽香菜",
        "gender": "女",
        "birthday": "1989年2月25日",
        "career": "声优",
        "image": "https://example.com/person.jpg",
        "url": "https://bgm.tv/person/258",
    }
    works = cards.works_card(
        profile,
        [
            {
                "id": 1,
                "name": "命运石之门",
                "original": "STEINS;GATE",
                "type": "动画",
                "staff": "配音",
                "eps": "25",
                "image": "https://example.com/w1.jpg",
            },
            {
                "id": 2,
                "name": "物语系列",
                "original": "",
                "type": "动画",
                "staff": "配音",
                "eps": "",
                "image": "",
            },
            {
                "id": 3,
                "name": "某游戏",
                "original": "",
                "type": "游戏",
                "staff": "主题曲",
                "eps": "",
                "image": "",
            },
        ],
    )
    check(
        "作品：封面/类型/角色",
        len(works["entries"]) == 3 and works["entries"][0]["image_url"].endswith("w1.jpg"),
    )
    check(
        "作品：类型统计与角色统计",
        any(stat["label"] == "动画" and stat["value"] == "2 部" for stat in works["stats"])
        and any(
            role["name"] == "配音" and role["count"] == 2 for role in works["profile"]["roles"]
        ),
    )
    check(
        "作品：角色标题", "人物参与作品" in works["title"] and works["profile"]["label"] == "人物"
    )

    entity = cards.entity_card(sample_entity_profile(), kind="character")
    check(
        "档案：字段与血型",
        entity["badge"] == "🎭 角色档案"
        and any(fact["label"] == "血型" for fact in entity["facts"]),
    )
    check(
        "档案：简介裁剪且无标签",
        "未来道具研究所" in entity["summary"] and "<p>" not in entity["summary"],
    )

    episodes = cards.episodes_card(
        sample_subject_raw(),
        [
            {
                "sort": 1,
                "name": "第1话标题",
                "name_jp": "タイトル1",
                "airdate": "2011-04-05",
                "duration": "00:23:40",
            },
            {
                "sort": 2,
                "name": "第2话标题",
                "name_jp": "タイトル2",
                "airdate": "2011-04-12",
                "duration": "00:23:40",
            },
        ],
    )
    check(
        "剧集：条目头部",
        episodes["subject"]["title"] == "命运石之门"
        and episodes["subject"]["score"] == "8.9"
        and episodes["subject"]["rank"] == "#7",
    )
    check(
        "剧集：集号与原名",
        episodes["entries"][0]["no"] == "第1话"
        and episodes["entries"][0]["original"] == "タイトル1",
    )
    check("剧集：时长保留", episodes["entries"][0]["duration"] == "00:23:40")

    chars = cards.characters_card(
        sample_subject_raw(),
        [
            {
                "id": 1,
                "name": "冈部伦太郎",
                "relation": "主角",
                "actors": ["宫野真守", "声优B"],
                "image": "https://example.com/c1.jpg",
            },
            {"id": 2, "name": "牧濑红莉栖", "relation": "主角", "actors": [], "image": ""},
        ],
    )
    check(
        "角色：声优拼接",
        chars["entries"][0]["cv"] == "宫野真守、声优B" and chars["entries"][1]["cv"] == "",
    )
    check(
        "角色：头像与关系",
        chars["entries"][0]["image_url"].endswith("c1.jpg")
        and chars["entries"][0]["relation"] == "主角",
    )

    related = cards.related_card(
        sample_subject_raw(),
        [
            {
                "id": 1,
                "name": "前传作品",
                "original": "PREV",
                "relation": "前传",
                "type": "动画",
                "image": "https://example.com/r1.jpg",
            },
            {
                "id": 2,
                "name": "续作作品",
                "original": "NEXT",
                "relation": "续集",
                "type": "动画",
                "image": "",
            },
            {
                "id": 3,
                "name": "外传作品",
                "original": "",
                "relation": "前传",
                "type": "动画",
                "image": "",
            },
        ],
    )
    check(
        "相关：按关系分组", len(related["groups"]) == 2 and len(related["groups"][0]["items"]) == 2
    )
    check(
        "相关：组内字段",
        related["groups"][0]["relation"] == "前传"
        and related["groups"][0]["items"][0]["original"] == "PREV",
    )

    shelf = cards.shelf_card(
        {"nickname": "测试员"},
        [
            {
                "subject_id": 1,
                "title": "作品甲",
                "status": 3,
                "rate": 9,
                "ep_status": 2,
                "image": "https://example.com/b1.jpg",
            },
            {
                "subject_id": 2,
                "title": "作品乙",
                "status": 2,
                "rate": 0,
                "ep_status": 0,
                "image": "",
            },
        ],
        {"total": 2, "by_status": {3: 1, 2: 1}},
        label="全部",
        note="实时拉取：2026-12-31",
    )
    check(
        "书架：状态/评分/进度",
        shelf["entries"][0]["status"] == "在看"
        and shelf["entries"][0]["rate"] == "★9"
        and shelf["entries"][0]["progress"] == "看到 2 集",
    )
    check(
        "书架：封面与统计",
        shelf["entries"][0]["image_url"].endswith("b1.jpg")
        and shelf["count"] == 2
        and shelf["title"].startswith("📚 测试员"),
    )


def test_image_search_card() -> None:
    print("\n[4b] image_search_card：命中帧、双站档案与候选去重")
    card = sample_image_search()
    check("标题中文优先", card["title"] == "命运石之门", card["title"])
    check(
        "原名保留 BGM/AniList 标题",
        card["original"] == "STEINS;GATE / シュタインズ・ゲート",
        card["original"],
    )
    check(
        "相似度/集数/时间点",
        card["similarity"] == 96
        and card["episode_label"] == "第 2 集"
        and card["time_label"] == "01:40 – 01:45"
        and card["at_label"] == "01:43",
        str((card["similarity"], card["episode_label"], card["time_label"], card["at_label"])),
    )
    check(
        "用户截图/命中画面/海报",
        card["query_image"].endswith("QUERY")
        and card["scene_image"].endswith("S1")
        and card["poster"].endswith("BGM")
        and card["poster_from"] == "Bangumi",
    )
    check(
        "Bangumi 面板评分/排名/人数",
        card["bgm"]["score"] == "8.8"
        and card["bgm"]["bar"] == 88
        and card["bgm"]["note"] == "1000 人评分"
        and any(item["value"] == "#8" for item in card["bgm"]["stats"]),
        str(card["bgm"]),
    )
    check(
        "AniList 面板评分/热度/制作",
        card["anilist"]["score"] == "89"
        and card["anilist"]["bar"] == 89
        and "热度 12,345" in card["anilist"]["note"]
        and any(item["value"] == "White Fox" for item in card["anilist"]["stats"]),
        str(card["anilist"]),
    )
    check("标签过滤年份", "科幻" in card["tags"] and "2011年4月" not in card["tags"])
    check("简介优先中文 Bangumi", "故事发生在涩谷崩坏之后" in card["synopsis"])
    check(
        "其余命中去重并区分作品",
        len(card["alternates"]) == 2
        and card["alternates"][0]["title"] == "Other Show"
        and card["alternates"][1]["title"] == ""
        and card["alternates"][1]["note"] == "同一作品 · 另一处命中"
        and card["alternates_title"] == "其他候选（按相似度）",
        str(card["alternates"]),
    )
    check(
        "链接与配额页脚",
        len(card["links"]) == 2
        and card["links"][0]["text"] == "bgm.tv/subject/10380"
        and card["links"][1]["text"] == "anilist.co/anime/9253"
        and "今日剩余 97/100 次" in card["foot_note"],
    )
    check("图卡带插件市场入口", "我是冻鳗糕手" in card["market_hint"], card["market_hint"])

    # 仅 trace.moe 数据（补充档案都失败）也能成卡；同作品不同片段可展示
    matches = sample_trace_result()["matches"]
    minimal = cards.image_search_card(
        result={"matches": [matches[0], matches[3]], "quota": 100, "quota_used": 97},
        preview_images=["data:image/jpeg;base64,S1", "data:image/jpeg;base64,S4"],
    )
    check(
        "仅 trace 数据可成卡",
        minimal["title"] == "Steins;Gate"
        and minimal["original"] == "シュタインズ・ゲート"
        and minimal["bgm"] is None
        and minimal["anilist"] is None
        and minimal["score_count"] == 0
        and minimal["query_image"] == "",
        str({k: minimal.get(k) for k in ("title", "original", "score_count", "query_image")}),
    )
    check(
        "同作品其他片段标题",
        len(minimal["alternates"]) == 1
        and minimal["alternates"][0]["title"] == ""
        and minimal["alternates"][0]["note"] == "同一作品 · 另一处命中"
        and minimal["alternates_title"] == "同一作品的其他命中片段",
        str(minimal["alternates"]),
    )
    low = cards.image_search_card(
        result={
            "matches": [dict(matches[0], similarity=0.62)],
            "quota": 100,
            "quota_used": 0,
        }
    )
    check("低相似度给出提醒", "仅供参考" in low["warning"], low["warning"])
    check(
        "缺省封面/预览时有占位文本字段",
        low["poster"] == "" and low["scene_image"] == "" and low["query_image"] == "",
    )

    # HTML 转义
    dirty = cards.image_search_card(
        result={"matches": [matches[0]]},
        bgm={
            "name_cn": "<b>标题</b>",
            "summary": "含 <script>alert(1)</script> 与 <b>粗体</b>",
        },
        anilist={"title": "X & Y"},
    )
    check(
        "以图搜番标题/简介转义",
        "&lt;b&gt;标题&lt;/b&gt;" in dirty["title"]
        and "alert(1)" in dirty["synopsis"]
        and "<script>" not in dirty["synopsis"]
        and "<b>" not in dirty["synopsis"],
        dirty["title"],
    )


# --------------------------------------------------------------- 模板
def test_templates() -> None:
    print("\n[5] 全部模板 Jinja2 渲染")
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)), autoescape=False)
    cases = {
        "subject": cards.subject_card(sample_subject(), cover="data:image/jpeg;base64,AAA"),
        "moegirl": cards.moegirl_card(sample_page(), cover="data:image/jpeg;base64,BBB"),
        "options": cards.options_card(
            [{"title": "命运石之门", "subtitle": "动画 ｜ 8.8 分"}],
            keyword="命运石之门",
            source="Bangumi",
            covers={1: "data:image/jpeg;base64,CCC"},
        ),
        "schedule": cards.schedule_card(sample_calendar_days(), max_per_day=1),
        "season": cards.season_card("秋季", 2026, [sample_anilist(1), sample_anilist(2)]),
        "recommend": cards.recommend_card(
            sample_anilist(9), [sample_anilist(1), sample_anilist(2)]
        ),
        "works": cards.works_card(
            {
                "id": 258,
                "name": "花泽香菜",
                "gender": "女",
                "birthday": "1989-02-25",
                "career": "声优",
            },
            [
                {
                    "id": 1,
                    "name": "命运石之门",
                    "original": "STEINS;GATE",
                    "type": "动画",
                    "staff": "配音",
                    "eps": "25",
                },
            ],
        ),
        "episodes": cards.episodes_card(
            sample_subject_raw(),
            [
                {
                    "sort": 1,
                    "name": "第1话标题",
                    "name_jp": "タイトル1",
                    "airdate": "2011-04-05",
                    "duration": "00:23:40",
                }
            ],
        ),
        "characters": cards.characters_card(
            sample_subject_raw(),
            [{"id": 1, "name": "冈部伦太郎", "relation": "主角", "actors": ["宫野真守"]}],
        ),
        "related": cards.related_card(
            sample_subject_raw(),
            [{"id": 1, "name": "前传作品", "original": "PREV", "relation": "前传", "type": "动画"}],
        ),
        "entity": cards.entity_card(sample_entity_profile(), kind="character"),
        "shelf": cards.shelf_card(
            {"nickname": "测试员"},
            [{"subject_id": 1, "title": "作品甲", "status": 3, "rate": 9, "ep_status": 2}],
            {"total": 1, "by_status": {3: 1}},
        ),
        "guide": cards.guide_card(
            guide_mod.build_guide_payload("zh-CN", "9.9.9"),
            logo="data:image/png;base64,LOGO",
        ),
        "compare": cards.compare_card(
            title="命运石之门",
            original="STEINS;GATE",
            subtitle="动画 · TV · 2011 · 25 集",
            covers={
                "bgm": "data:image/jpeg;base64,BGM",
                "anilist": "data:image/jpeg;base64,AL",
            },
            sides=[
                {
                    "key": "bgm",
                    "name": "Bangumi",
                    "matched": True,
                    "score": "8.8",
                    "unit": "/10",
                    "score_note": "1,000 人评分",
                    "bar": 88,
                    "stats": [
                        {"label": "排名", "value": "#8"},
                        {"label": "评分人数", "value": "1,000 人"},
                    ],
                },
                {
                    "key": "anilist",
                    "name": "AniList",
                    "matched": True,
                    "score": "89",
                    "unit": "/100",
                    "score_note": "均分 87",
                    "bar": 89,
                    "stats": [
                        {"label": "均分", "value": "87"},
                        {"label": "热度", "value": "12,345"},
                    ],
                },
            ],
            rows=[
                {"label": "排名", "left": "排名 #8", "right": "不提供排名"},
                {"label": "制作", "left": "—", "right": "White Fox"},
            ],
            tags={"bgm": ["科幻", "剧情"], "anilist": ["Sci-Fi", "Time Travel"]},
            synopsis="测试简介：在秋叶原发生的偶然相遇。",
            links=[
                {
                    "label": "Bangumi",
                    "text": "bgm.tv/subject/10380",
                    "url": "https://bgm.tv/subject/10380",
                },
                {
                    "label": "AniList",
                    "text": "anilist.co/anime/9253",
                    "url": "https://anilist.co/anime/9253",
                },
            ],
            delta="两站评分接近",
            note="Bangumi 10 分制按 ×10 折算为百分制。",
        ),
        "image_search": sample_image_search(),
    }
    for kind, card in cases.items():
        filename = render_mod.TEMPLATE_FILES[kind]
        try:
            html = env.get_template(filename).render(card=card)
        except Exception as exc:  # noqa: BLE001
            check(f"{kind} 渲染", False, f"{type(exc).__name__}: {exc}")
            continue
        check(f"{kind} 渲染成功", len(html) > 500, str(len(html)))
        check(f"{kind} 含卡片容器", '<div class="card">' in html)
        check(f"{kind} 含水印", "我是冻鳗糕手" in html)
        if kind in {
            "schedule",
            "season",
            "recommend",
            "works",
            "episodes",
            "characters",
            "related",
            "entity",
            "shelf",
        }:
            check(f"{kind} 含插件市场入口", "插件市场搜「我是冻鳗糕手」" in html)

    for kind, needle in {
        "schedule": "星期一",
        "season": "Show 1",
        "recommend": "推荐热度",
        "works": "命运石之门",
        "episodes": "第1话标题",
        "characters": "宫野真守",
        "related": "前传作品",
        "entity": "档案简介",
        "shelf": "作品甲",
    }.items():
        html = env.get_template(render_mod.TEMPLATE_FILES[kind]).render(card=cases[kind])
        check(f"{kind} 模板含关键内容", needle in html, needle)

    # 具体内容断言
    html_subject = env.get_template(render_mod.TEMPLATE_FILES["subject"]).render(
        card=cases["subject"]
    )
    check("subject 含封面 img", 'src="data:image/jpeg' in html_subject)
    check("subject 含评分", "8.8" in html_subject)
    check("subject 含剧集", "第1话" in html_subject)
    check("subject 含 CV", "声优A" in html_subject)
    check("subject 含制作人员", "制作人员" in html_subject and "制作1" in html_subject)
    check("subject 制作人员还有提示", "还有 2 位未显示" in html_subject)
    html_moe = env.get_template(render_mod.TEMPLATE_FILES["moegirl"]).render(card=cases["moegirl"])
    check("moegirl 含提示", "来自主条目" in html_moe)
    check("moegirl 含章节", "章节0" in html_moe)
    html_opt = env.get_template(render_mod.TEMPLATE_FILES["options"]).render(card=cases["options"])
    check("options 渲染出条目（dict.items 坑回归）", "命运石之门" in html_opt)
    html_guide = env.get_template(render_mod.TEMPLATE_FILES["guide"]).render(card=cases["guide"])
    check(
        "guide 渲染标题/步骤/分组/技巧/Logo",
        all(
            needle in html_guide
            for needle in (
                "我是冻鳗糕手",
                "ACGN 综合使用指南",
                "GUIDE",
                "搜索与选择",
                "发现与互动",
                "小技巧",
                "data:image/png;base64,LOGO",
                "零门槛：指令无需 LLM / API Key",
                "插件市场搜「我是冻鳗糕手」",
            )
        ),
    )
    check(
        "guide 不因 dict.items 冲突崩溃且含全部命令",
        "/冻鳗 对比" in html_guide and "/冻鳗 订阅" in html_guide,
    )
    html_compare = env.get_template(render_mod.TEMPLATE_FILES["compare"]).render(
        card=cases["compare"]
    )
    check(
        "compare 渲染双封面/双评分/对照/标签/简介",
        all(
            needle in html_compare
            for needle in (
                "多站评分对比",
                "命运石之门",
                "STEINS;GATE",
                "data:image/jpeg;base64,BGM",
                "data:image/jpeg;base64,AL",
                "8.8",
                "89",
                "排名 #8",
                "White Fox",
                "Time Travel",
                "两站评分接近",
                "测试简介：在秋叶原发生的偶然相遇。",
            )
        ),
    )
    empty_compare_card = cards.compare_card(
        title="仅有 Bangumi",
        sides=[
            {
                "key": "bgm",
                "name": "Bangumi",
                "score": "8.0",
                "unit": "/10",
                "score_note": "100 人评分",
                "bar": 80,
                "stats": [{"label": "排名", "value": "#10"}],
            },
            {
                "key": "anilist",
                "name": "AniList",
                "matched": False,
                "score": "—",
                "score_note": "未在 AniList 匹配到同名条目",
                "bar": 0,
                "stats": [{"label": "匹配", "value": "未找到"}],
            },
        ],
        rows=[{"label": "排名", "left": "排名 #10", "right": "未匹配"}],
        note="未在 AniList 找到同名条目。",
    )
    empty_compare_html = env.get_template(render_mod.TEMPLATE_FILES["compare"]).render(
        card=empty_compare_card
    )
    check(
        "compare 空 AniList 仍可渲染",
        "未在 AniList 匹配到同名条目" in empty_compare_html
        and "未匹配" in empty_compare_html
        and "排名 #10" in empty_compare_html,
    )

    html_image_search = env.get_template(render_mod.TEMPLATE_FILES["image_search"]).render(
        card=cases["image_search"]
    )
    check(
        "image_search 渲染截图对比/匹配度/命中时间",
        all(
            needle in html_image_search
            for needle in (
                "以图搜番",
                "你发的截图",
                "命中画面",
                "第 2 集",
                "01:40 – 01:45",
                "命中点 01:43",
                "96%",
                "data:image/jpeg;base64,QUERY",
                "data:image/jpeg;base64,S1",
                "data:image/jpeg;base64,BGM",
            )
        ),
    )
    check(
        "image_search 渲染双站档案/标签/简介",
        all(
            needle in html_image_search
            for needle in (
                "命运石之门",
                "STEINS;GATE",
                "Bangumi",
                "AniList",
                "8.8",
                "89",
                "#8",
                "热度 12,345",
                "White Fox",
                "科幻",
                "故事发生在涩谷崩坏之后",
                "bgm.tv/subject/10380",
                "anilist.co/anime/9253",
            )
        ),
    )
    check(
        "image_search 渲染其他候选/链接/配额",
        all(
            needle in html_image_search
            for needle in (
                "其他候选（按相似度）",
                "共 2 个",
                "Other Show",
                "同一作品 · 另一处命中",
                "今日剩余 97/100 次",
                "插件市场",
                "搜「我是冻鳗糕手」",
                "我是冻鳗糕手",
            )
        ),
    )
    minimal_image_html = env.get_template(render_mod.TEMPLATE_FILES["image_search"]).render(
        card=cards.image_search_card(result={"matches": [sample_trace_result()["matches"][0]]})
    )
    check(
        "image_search 无补充档案/预览也可渲染",
        "Steins;Gate" in minimal_image_html
        and "作品档案" not in minimal_image_html
        and "命中帧预览暂未取到" in minimal_image_html
        and "你发的截图" not in minimal_image_html,
    )

    # 空数据也不应炸
    empty = cards.subject_card({"subject": {}, "episodes": [], "characters": [], "persons": []})
    try:
        env.get_template(render_mod.TEMPLATE_FILES["subject"]).render(card=empty)
        check("空数据渲染", True)
    except Exception as exc:  # noqa: BLE001
        check("空数据渲染", False, str(exc))


# --------------------------------------------------------------- 渲染器
def test_renderer_encoding() -> None:
    print("\n[6] CardRenderer 编码与模板加载")
    http = http_mod.HttpClient()
    renderer = render_mod.CardRenderer(None, http, str(TEMPLATE_DIR), max_cover_width=200)

    # 生成一张 800x1000 的 PNG 作为素材
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (800, 1000), (255, 120, 180)).save(buffer, format="PNG")
    png = buffer.getvalue()

    uri = renderer._encode(png)
    check("编码为 data URI", uri.startswith("data:image/jpeg;base64,"), uri[:40])
    bytes_uri = renderer.bytes_uri(png, max_width=160)
    check(
        "bytes_uri 编码用户截图",
        bytes_uri.startswith("data:image/jpeg;base64,") and len(bytes_uri) > 100,
    )
    check("bytes_uri 非图片返回空", renderer.bytes_uri(b"not an image") == "")
    check("bytes_uri 空字节返回空", renderer.bytes_uri(b"") == "")
    import base64

    decoded = base64.b64decode(uri.split(",", 1)[1])
    with Image.open(io.BytesIO(decoded)) as im:
        check("按 max_width 缩放", im.width == 200, str(im.width))
    check("非图片返回空", renderer._encode(b"not an image") == "")
    pixel_uri = renderer._encode_pixelated(png, blocks=8, max_width=120)
    check("像素化编码为 JPEG data URI", pixel_uri.startswith("data:image/jpeg;base64,"))
    with Image.open(io.BytesIO(base64.b64decode(pixel_uri.split(",", 1)[1]))) as im:
        check("像素化输出宽度正确", im.width == 120 and im.height == 150, str(im.size))

    class _PixelHttp:
        def __init__(self):
            self.calls = 0

        async def get_bytes(self, url, **kwargs):
            self.calls += 1
            return png

    pixel_http = _PixelHttp()
    pixel_renderer = render_mod.CardRenderer(None, pixel_http, str(TEMPLATE_DIR))
    px1 = _run(pixel_renderer.pixelated_uri("https://x/y.png", blocks=8, max_width=120))
    px2 = _run(pixel_renderer.pixelated_uri("https://x/y.png", blocks=8, max_width=120))
    check(
        "pixelated_uri 生成并缓存像素图",
        px1.startswith("data:image/jpeg;base64,") and px1 == px2 and pixel_http.calls == 1,
    )
    check(
        "pixelated_uri 拒绝非法地址",
        _run(pixel_renderer.pixelated_uri("x", blocks=8)) == "",
    )

    for kind in render_mod.TEMPLATE_FILES:
        try:
            html = renderer._template(kind)
            check(f"模板 {kind} 可加载", len(html) > 500)
        except Exception as exc:  # noqa: BLE001
            check(f"模板 {kind} 可加载", False, str(exc))

    check("未知类型抛错", _raises(lambda: renderer._template("nope")))
    check("截图选项含 full_page", render_mod.DEFAULT_OPTIONS.get("full_page") is True)
    check("截图选项含 viewport_height", render_mod.DEFAULT_OPTIONS.get("viewport_height") == 1)
    check("关闭配图时 image_uri 为空", _run(renderer.image_uri("https://x/y.jpg")) == "")
    off_renderer = render_mod.CardRenderer(None, http, str(TEMPLATE_DIR), show_cover=False)
    check("关闭配图时 bytes_uri 为空", off_renderer.bytes_uri(png) == "")
    _run(http.close())


def _raises(fn) -> bool:
    try:
        fn()
        return False
    except Exception:  # noqa: BLE001
        return True


def _run(coro):
    import asyncio

    return asyncio.run(coro)


# ------------------------------------------------------- 视口 / 网关 / 配图
def test_render_viewport() -> None:
    print("\n[7] 画布视口设置（修复右侧/底部留白）")
    for kind, filename in render_mod.TEMPLATE_FILES.items():
        html = (TEMPLATE_DIR / filename).read_text(encoding="utf-8")
        check(f"{kind}: 含 viewport meta", 'name="viewport"' in html and "width=820" in html)
        check(
            f"{kind}: body 居中布局",
            "min-height: 100vh" in html and "justify-content: center" in html,
        )
        check(f"{kind}: 卡片固定宽度", "width: 776px" in html)
    check("渲染选项含 viewport_width", render_mod.DEFAULT_OPTIONS.get("viewport_width") == 820)
    check("渲染选项仍为 full_page", render_mod.DEFAULT_OPTIONS.get("full_page") is True)


def test_error_snippet() -> None:
    print("\n[8] 网关错误文本清洗")
    html = (
        "<html><head><title>502 Bad Gateway</title></head>"
        "<body><center><h1>502 Bad Gateway</h1></center><hr><center>nginx</center></body></html>"
    )
    snip = http_mod.error_snippet(html)
    check("去除 HTML 标签", "<" not in snip and ">" not in snip, snip)
    check("长度受限", len(snip) <= 120, str(len(snip)))
    check("不残留状态码标题", "Bad Gateway" not in snip, snip)
    check("空输入返回空", http_mod.error_snippet("") == "")
    check("无限长文本被截断", len(http_mod.error_snippet("错" * 500)) <= 120)


def test_bangumi_retry() -> None:
    print("\n[9] Bangumi 网关错误重试与备用地址")
    import asyncio as _asyncio

    class FlakyHttp:
        """前两次 502，第三次成功。"""

        def __init__(self) -> None:
            self.calls = 0

        async def get_json(self, url, **kwargs):
            self.calls += 1
            if self.calls <= 2:
                raise http_mod.HttpError("HTTP 502（nginx）", status=502, url=url)
            return {"ok": True, "url": url}

        async def post_json(self, url, **kwargs):
            return await self.get_json(url, **kwargs)

    http = FlakyHttp()
    client = base.BangumiClient(http, retry_times=2, retry_delay=0)
    result = _asyncio.run(client._get("/v0/subjects/1"))
    check("重试后成功", result.get("ok") is True, str(result))
    check("共请求 3 次", http.calls == 3, str(http.calls))

    class AlwaysFail:
        def __init__(self) -> None:
            self.calls = 0
            self.urls = []

        async def get_json(self, url, **kwargs):
            self.calls += 1
            self.urls.append(url)
            raise http_mod.HttpError("HTTP 502（nginx）", status=502, url=url)

        async def post_json(self, url, **kwargs):
            return await self.get_json(url, **kwargs)

    bad = AlwaysFail()
    client2 = base.BangumiClient(bad, retry_times=1, retry_delay=0)
    try:
        _asyncio.run(client2._get("/v0/subjects/1"))
        check("耗尽后抛错", False, "没有抛错")
    except http_mod.HttpError as exc:
        msg = str(exc)
        check("提示网关不可用", "网关暂时不可用" in msg, msg)
        check("保留状态码", "502" in msg, msg)
        check("给出可操作建议", "切换" in msg or "备用" in msg, msg)
        check("不再夹带整页 HTML", "nginx</center>" not in msg and "<html>" not in msg, msg)
    check("重试次数生效", bad.calls == 2, str(bad.calls))

    class FallbackHttp:
        def __init__(self) -> None:
            self.urls = []

        async def get_json(self, url, **kwargs):
            self.urls.append(url)
            if "primary.example" in url:
                raise http_mod.HttpError("HTTP 500", status=500, url=url)
            return {"ok": True}

        async def post_json(self, url, **kwargs):
            return await self.get_json(url, **kwargs)

    fb = FallbackHttp()
    client3 = base.BangumiClient(
        fb,
        api_base="https://primary.example",
        fallback_api_base="https://backup.example",
        retry_times=0,
        retry_delay=0,
    )
    result3 = _asyncio.run(client3._get("/v0/subjects/1"))
    check("备用地址成功", result3.get("ok") is True, str(result3))
    check(
        "先主后备",
        fb.urls[0].startswith("https://primary") and fb.urls[-1].startswith("https://backup"),
        str(fb.urls),
    )


def test_moegirl_title_images() -> None:
    print("\n[10] 萌百批量配图")
    moe_mod = importlib.import_module(f"{PACKAGE}.core.moegirl")

    class FakeMoe(moe_mod.MoegirlClient):
        def __init__(self):  # noqa: D107 - 跳过真实客户端初始化
            self.requests = []

        async def _request(self, params, *, cache_key=None):
            self.requests.append(params)
            return {
                "query": {
                    "redirects": [{"from": "碧儿翠丝", "to": "御坂美铃"}],
                    "pages": [
                        {"title": "御坂美琴", "thumbnail": {"source": "https://img/1.jpg"}},
                        {"title": "御坂美铃", "thumbnail": {"source": "https://img/2.jpg"}},
                        {"title": "无配图条目"},
                    ],
                }
            }

    fake = FakeMoe()
    images = _run(fake.fetch_title_images(["御坂美琴", "御坂美铃", "无配图条目", "碧儿翠丝"]))
    check("返回三条配图（含重定向别名）", len(images) == 3, str(images))
    check("key 为条目名", images.get("御坂美琴") == "https://img/1.jpg")
    check("重定向别名可用", images.get("碧儿翠丝") == "https://img/2.jpg", str(images))
    check("无配图不返回", "无配图条目" not in images)
    params = fake.requests[0]
    check("一次请求批量标题", "|" in params.get("titles", ""), str(params.get("titles")))
    check("使用 pageimages", params.get("prop") == "pageimages")

    empty = _run(fake.fetch_title_images([]))
    check("空列表返回空", empty == {})


WIKI_FACTS_HTML = """
<html><body>
<style>.moe-infobox { color: red; }</style>
<div class="moe-infobox infobox3">
  <div class="infobox-image-container"><a><img src="x.png" alt=""></a></div>
  <div style="font-weight:bold">基本资料</div>
  <div style="display:flex"><div><span>本名</span></div><div>姓是两个字，名是三个字<sup class="reference">[1]</sup></div></div>
  <div style="display:flex"><div>声优</div><div>（日语）冈本信彦<br>（汉语）林士程</div></div>
  <div style="display:flex"><div>萌点</div><div>颜艺、超能力者、学霸、高飞车、强气、傲娇、最强、萝莉控、白皮肤、短发、中长发、猫箱性别、项圈</div></div>
  <div style="display:flex"><div>身高</div><div>168cm</div></div>
  <div style="display:flex"><div>年龄</div><div>14岁</div></div>
  <div>亲属或相关人</div>
</div>
<center><div class="acml-dataPanel">
  <table class="infotemplate"><tr><td>学园都市-书库：资料</td></tr><tr><td>机密</td></tr></table>
  <table><tr><td>资料分类</td><td>能力者</td></tr><tr><td>能力</td><td>一方通行</td></tr>
    <tr><td>素养判定</td><td>超能力者Level 5</td></tr>
    <tr><td>具体表现1</td><td>重力反转</td></tr><tr><td>具体表现2</td><td>血液操控</td></tr>
    <tr><td>其他</td><td>高效演算</td></tr></table>
  <table><tr><td>资料分类</td><td>学园学生</td></tr><tr><td>暗部名称</td><td>集团（Group）</td></tr></table>
</div></center>
</body></html>
"""


def test_wiki_facts() -> None:
    print("\n[11] 萌百页面 HTML 信息框 / 资料表解析")
    wikiinfo = importlib.import_module(f"{PACKAGE}.core.wikiinfo")
    facts = wikiinfo.extract_facts(WIKI_FACTS_HTML)
    basic = {item["label"]: item["value"] for item in facts["basic"]}
    extra = {item["label"]: item["value"] for item in facts["extra"]}

    check(
        "解析出信息框字段",
        "本名" in basic and "声优" in basic and "萌点" in basic,
        str(list(basic)),
    )
    check("标题/分组文字未被当成字段", "基本资料" not in basic and "亲属或相关人" not in basic)
    check("sup 脚注被忽略", "[1]" not in basic.get("本名", ""), basic.get("本名", ""))
    check("style 文本不混入", all("color:red" not in v for v in basic.values()))
    check(
        "<br> 变空格、声优两行保留",
        "冈本信彦" in basic.get("声优", "") and "林士程" in basic.get("声优", ""),
        basic.get("声优", ""),
    )
    check("资料表标题", facts["extra_title"] == "学园都市-书库：资料", facts["extra_title"])
    check("能力字段", extra.get("能力") == "一方通行", str(extra.get("能力")))
    check(
        "中英混排字母两侧补空格",
        extra.get("素养判定") == "超能力者 Level 5",
        str(extra.get("素养判定")),
    )
    check("数字与中文之间不额外加空格", basic.get("年龄") == "14岁", str(basic.get("年龄")))
    check(
        "编号标签合并为具体表现",
        extra.get("具体表现") == "重力反转、血液操控",
        str(extra.get("具体表现")),
    )
    check(
        "重复资料分类合并", extra.get("资料分类") == "能力者、学园学生", str(extra.get("资料分类"))
    )
    check("资料表其他字段", extra.get("暗部名称") == "集团（Group）", str(extra.get("暗部名称")))
    check("机密标题未混入", "机密" not in facts["extra_title"] and "机密" not in extra)

    empty = wikiinfo.extract_facts("<html><body><p>没有信息框</p></body></html>")
    check("无信息框返回空结构", empty["basic"] == [] and empty["extra"] == [])
    check("空 HTML 安全", wikiinfo.extract_facts("")["basic"] == [])
    check(
        "has_facts 判断", wikiinfo.has_facts(facts) is True and wikiinfo.has_facts(empty) is False
    )

    legacy_html = """
    <table class="moe-infobox moe-infobox-legacy">
      <tr><td>本名</td><td>鹿目圆</td></tr>
      <tr><td>声优</td><td>悠木碧</td></tr>
      <tr><td colspan="2">仅一格的行</td></tr>
      <tr><td><span>萌点</span></td><td>圆神、小圆</td></tr>
    </table>
    """
    legacy = wikiinfo.extract_facts(legacy_html)
    legacy_basic = {item["label"]: item["value"] for item in legacy["basic"]}
    check("旧版 table.moe-infobox 可解析", legacy_basic.get("本名") == "鹿目圆", str(legacy_basic))
    check(
        "旧版表字段",
        legacy_basic.get("声优") == "悠木碧" and legacy_basic.get("萌点") == "圆神、小圆",
    )
    check("单格/合并行不被当成字段", len(legacy_basic) == 3, str(legacy_basic))

    print("\n[12] 萌百卡片接入信息框字段")
    page = {
        "title": "一方通行",
        "content": "一方通行（Accelerator）是《魔法禁书目录》的登场角色。" * 20,
        "sections": ["人物介绍", "性格", "外貌"],
        "url": "https://zh.moegirl.org.cn/一方通行",
        "truncated": True,
        "full_length": 8935,
    }
    card = cards.moegirl_card(page, cover="", facts=facts)
    check("卡片带 facts", len(card["facts"]) >= 3, str(card["facts"]))
    check("卡片带 extra_facts", len(card["extra_facts"]) >= 3, str(card["extra_facts"]))
    check("卡片 extra_title", card["extra_title"] == "学园都市-书库：资料")
    long_fact = next((f for f in card["facts"] if f["label"] == "萌点"), None)
    check("长字段 wide 标记", bool(long_fact and long_fact.get("wide")))
    check("短字段不 wide", any(f["label"] == "身高" and not f["wide"] for f in card["facts"]))
    many = {"basic": [{"label": f"字段{i}", "value": "v"} for i in range(30)]}
    capped = cards.moegirl_card(page, facts=many)
    check("facts 条数上限 12", len(capped["facts"]) == 12, str(len(capped["facts"])))
    check("facts_more 记录隐藏数", capped["facts_more"] == 18, str(capped["facts_more"]))
    plain_card = cards.moegirl_card(page)
    check("无 facts 时向后兼容", plain_card["facts"] == [] and plain_card["extra_facts"] == [])

    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)), autoescape=False)
    html = env.get_template(render_mod.TEMPLATE_FILES["moegirl"]).render(card=card)
    check("模板含基本信息标题", "基本信息" in html)
    check("模板含资料表标题", "学园都市-书库：资料" in html)
    check("模板渲染出声优字段", "冈本信彦" in html)
    check("模板渲染能力字段", "一方通行" in html)
    check("模板渲染具体表现", "重力反转" in html)
    check("模板长字段 wide 类", 'class="fact wide"' in html)
    no_facts_html = env.get_template(render_mod.TEMPLATE_FILES["moegirl"]).render(card=plain_card)
    check("无 facts 模板不渲染空网格", "基本信息" not in no_facts_html)

    moe_mod = importlib.import_module(f"{PACKAGE}.core.moegirl")

    fact_text = moe_mod.format_facts(facts)
    check(
        "format_facts 含基本信息标题",
        "【基本信息】" in fact_text and "- 本名：" in fact_text,
        fact_text[:200],
    )
    check(
        "format_facts 含资料表标题",
        "【学园都市-书库：资料】" in fact_text and "- 具体表现：" in fact_text,
    )
    check(
        "format_facts 空输入", moe_mod.format_facts(None) == "" and moe_mod.format_facts({}) == ""
    )
    capped_text = moe_mod.format_facts(
        {"basic": [{"label": f"字段{i}", "value": "值"} for i in range(15)]}
    )
    check("format_facts 字段上限与提示", "还有 3 项未显示" in capped_text, capped_text[-80:])
    page_text = moe_mod.format_page(page, facts=facts, include_link=False)
    check("format_page 注入基本信息", "【基本信息】" in page_text and "冈本信彦" in page_text)
    check(
        "format_page 信息框在正文之前",
        page_text.index("【基本信息】") < page_text.index("一方通行（Accelerator）")
        if "一方通行（Accelerator）" in page_text
        else True,
    )
    check(
        "format_page 无 facts 保持原样",
        "【基本信息】" not in moe_mod.format_page(page, include_link=False),
    )

    class FakeHtmlHttp:
        def __init__(self):
            self.calls = []

        async def get_text(self, url, **kwargs):
            self.calls.append(url)
            return WIKI_FACTS_HTML

    fake_http = FakeHtmlHttp()
    client = moe_mod.MoegirlClient(fake_http)  # type: ignore[arg-type]
    fetched = _run(client.get_wiki_facts("一方通行"))
    check("MoegirlClient 抓取并解析页面 HTML", bool(fetched.get("basic")))
    check("请求的是条目页面 URL", fake_http.calls and "%E4%B8%80%E6%96%B9" in fake_http.calls[0])
    _run(client.get_wiki_facts("一方通行"))
    check("同一标题第二次走缓存", len(fake_http.calls) == 1, str(len(fake_http.calls)))
    client._facts_ttl = 0
    _run(client.get_wiki_facts("一方通行"))
    check(
        "facts_ttl=0 时不吃缓存（重新抓取）", len(fake_http.calls) == 2, str(len(fake_http.calls))
    )
    client_default = moe_mod.MoegirlClient(fake_http)  # type: ignore[arg-type]
    check(
        "facts TTL 默认为 1800s", client_default._facts_ttl == 1800, str(client_default._facts_ttl)
    )


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: card tests")
    print("=" * 60)
    test_subject_card()
    test_escaping()
    test_wiki_clean()
    test_options_card()
    test_rich_cards()
    test_image_search_card()
    test_templates()
    test_renderer_encoding()
    test_render_viewport()
    test_error_snippet()
    test_bangumi_retry()
    test_moegirl_title_images()
    test_wiki_facts()
    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
