"""v1.4 新功能离线测试（不访问网络）。

覆盖：
- AniList 客户端（假 HttpClient）、trace.moe 结果归一化与成人过滤；
- 个人书架数据模型 / Bangumi 双向同步（假 BangumiClient）；
- 登录（私聊保护）、多用户隔离、想看/评分/短评/进度/书架/统计/同步 指令；
- 对比 / 本季 / 推荐 / 随机 / 以图搜番 / 订阅与日报 / 猜番；
- Provider 注册表、配置 schema/i18n 新分组、quiz 模板渲染。
"""

from __future__ import annotations

import asyncio
import base64
import copy
import datetime as dt
import importlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_tools_contract as base  # noqa: E402

PACKAGE = base.PACKAGE
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
_TEMPLATE_DIR = PLUGIN_ROOT / "templates"
HttpError = importlib.import_module(f"{PACKAGE}.core.http").HttpError

# 离线 stub 的 astrbot.api.event 没有 MessageChain；_maybe_send_digests 会 lazy import，
# 这里补一个最小假类用于测试主动推送链路。
_event_stub = sys.modules.get("astrbot.api.event")
if _event_stub is not None and not hasattr(_event_stub, "MessageChain"):

    class _FakeMessageChain:
        def __init__(self, chain=None):
            self._text = ""
            self.images = []

        def message(self, text):
            self._text = str(text)
            return self

        def file_image(self, path):
            self.images.append(str(path))
            return self

        def get_plain_text(self):
            return self._text

    _event_stub.MessageChain = _FakeMessageChain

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


async def _collect(agen):
    return [item async for item in agen]


def run(coro):
    return asyncio.run(coro)


# ============================================================ 测试桩
class FakeStorage:
    def __init__(self):
        self.data: dict[str, object] = {}

    async def get(self, key, default=None):
        return self.data.get(key, default)

    async def set(self, key, value):
        self.data[key] = value

    async def delete(self, key):
        self.data.pop(key, None)

    async def keys(self):
        return sorted(self.data)


class FakeToolManager:
    def __init__(self):
        self.funcs = {}

    def remove_func(self, name):
        self.funcs.pop(name, None)


class FakeContext:
    def __init__(self):
        self.storage = FakeStorage()
        self.tool_manager = FakeToolManager()
        self.routes = {}
        self.added = []
        self.locale = "zh-CN"
        self.sent: list[tuple[str, object]] = []
        self.cron_manager = None

    async def get_locale(self, umo=None):
        return self.locale

    def get_llm_tool_manager(self):
        return self.tool_manager

    def add_llm_tools(self, *tools):
        self.added.extend(tools)
        for tool in tools:
            self.tool_manager.funcs[tool.name] = tool

    def register_web_api(self, route, handler, methods, desc=""):
        self.routes[route] = {"handler": handler, "methods": list(methods), "desc": desc}

    async def send_message(self, session, chain):
        self.sent.append((session, chain))
        return True


class VEvent:
    def __init__(self, *, private=True, sender="u1", group="", messages=None, umo=""):
        self.private = private
        self.sender = sender
        self.group = group
        self.messages = messages or []
        self.unified_msg_origin = umo or (
            f"aiocqhttp:FriendMessage:{sender}" if private else f"aiocqhttp:GroupMessage:{group}"
        )
        self.outputs: list[str] = []
        self.images: list[str] = []

    def get_platform_name(self):
        return "aiocqhttp"

    def get_sender_id(self):
        return self.sender

    def is_private_chat(self):
        return self.private

    def get_group_id(self):
        return self.group

    def is_admin(self):
        return False

    def plain_result(self, text):
        self.outputs.append(str(text))
        return str(text)

    def image_result(self, path):
        self.images.append(str(path))
        return str(path)

    def stop_event(self):
        pass

    def get_messages(self):
        return self.messages


class ImageStub:
    """type(segment).__name__.lower() 含 'image'，模拟 AstrBot Image 组件。"""

    url = ""

    def __init__(self, payload: bytes):
        self.payload = payload

    async def convert_to_base64(self):
        return base64.b64encode(self.payload).decode()


class FakeBgm:
    def __init__(self):
        self.accounts = {}
        self.subjects = {}
        for sid, name_cn, name, eps in [
            (12345, "命运石之门", "STEINS;GATE", 3),
            (50001, "追番动画", "Following Anime", 3),
            (60001, "作品甲", "Work A", 12),
            (60002, "作品乙", "Work B", 12),
            (60003, "作品丙", "Work C", 12),
            (60004, "作品丁", "Work D", 12),
            (60005, "作品戊", "Work E", 12),
            (70001, "国产新番", "Chinese Anime", 12),
        ]:
            self.subjects[sid] = {
                "name_cn": name_cn,
                "name": name,
                "date": "2011-04-06" if sid == 12345 else "2020-01-01",
                "eps_count": eps,
                "image": f"https://example.invalid/{sid}.jpg",
                "summary": "测试简介",
                "meta_tags": ["日本", "TV"],
            }
        self.subjects[70001]["meta_tags"] = ["中国", "TV"]
        self.collections = {
            50001: self._raw(50001, status=3, rate=7, comment="已在追", ep_status=2)
        }
        self.watched = {}
        self.post_calls = []
        self.patch_calls = []
        self.browse_calls = []
        self.search_calls = []
        self.fail_writes = False

    def _brief(self, sid: int) -> dict:
        s = self.subjects[sid]
        return {
            "id": sid,
            "name": s["name"],
            "name_cn": s["name_cn"],
            "type": "动画",
            "date": s["date"],
            "platform": "TV",
            "rating": "8.8 分 / 1000 人评分",
            "rank": "排名 #8",
            "tags": "科幻、剧情",
            "meta_tags": list(s.get("meta_tags") or []),
            "summary": s["summary"],
            "image": s["image"],
            "eps_count": s["eps_count"],
            "url": f"https://bgm.tv/subject/{sid}",
        }

    def _raw(self, sid: int, *, status=2, rate=0, comment="", ep_status=0) -> dict:
        s = self.subjects[sid]
        return {
            "subject_id": sid,
            "subject_type": 2,
            "rate": rate,
            "type": status,
            "comment": comment,
            "tags": [],
            "ep_status": ep_status,
            "vol_status": 0,
            "updated_at": "2026-12-24T00:00:00+08:00",
            "private": False,
            "subject": {
                "id": sid,
                "type": 2,
                "name": s["name"],
                "name_cn": s["name_cn"],
                "images": {"common": s["image"]},
                "eps": s["eps_count"],
                "date": s["date"],
                "score": 8.8,
            },
        }

    async def get_subject(self, subject_id):
        sid = int(subject_id)
        if sid not in self.subjects:
            raise HttpError("HTTP 404", status=404)
        return self._brief(sid)

    async def get_subject_detailed(self, subject_id):
        return {
            "subject": self._brief(int(subject_id)),
            "episodes": [],
            "characters": [],
            "persons": [],
        }

    async def search(self, keyword, **kwargs):
        self.search_calls.append(keyword)
        return []

    async def get_me(self, access_token):
        if access_token != "valid-token":
            raise HttpError("HTTP 401", status=401)
        return {"id": 200, "username": "tester", "nickname": "测试员"}

    async def fetch_all_user_collections(
        self, username, access_token, *, max_items=500, page_size=50
    ):
        if access_token != "valid-token":
            raise HttpError("HTTP 401", status=401)
        return [copy.deepcopy(item) for item in self.collections.values()]

    async def post_user_collection(self, subject_id, payload, access_token):
        if self.fail_writes:
            raise HttpError("模拟写入失败")
        sid = int(subject_id)
        self.post_calls.append((sid, dict(payload), access_token))
        raw = self.collections.get(sid) or self._raw(sid)
        raw["type"] = int(payload.get("type") or raw["type"])
        raw["rate"] = int(payload.get("rate") or 0)
        raw["comment"] = payload.get("comment", "")
        raw["tags"] = list(payload.get("tags") or [])
        if "ep_status" in payload:
            raw["ep_status"] = int(payload["ep_status"])
        self.collections[sid] = raw

    async def get_all_episodes(self, subject_id):
        sid = int(subject_id)
        count = self.subjects[sid]["eps_count"]
        return [{"id": sid * 100 + i, "sort": i, "type": 0} for i in range(1, count + 1)]

    async def patch_subject_episode_collection(
        self, subject_id, episode_ids, episode_type, access_token
    ):
        if self.fail_writes:
            raise HttpError("模拟写入失败")
        sid = int(subject_id)
        self.patch_calls.append((sid, list(episode_ids), int(episode_type), access_token))
        watched = self.watched.setdefault(sid, set())
        if int(episode_type) == 2:
            watched.update(int(item) for item in episode_ids)
        elif int(episode_type) == 0:
            watched.difference_update(int(item) for item in episode_ids)
        if sid in self.collections:
            self.collections[sid]["ep_status"] = len(watched)

    async def browse_subjects(
        self, subject_type=2, *, sort="rank", limit=20, offset=0, year=None, month=None
    ):
        self.browse_calls.append({"type": subject_type, "offset": offset, "year": year})
        ids = [60001, 60002, 60003, 60004, 60005]
        items = []
        for sid in ids:
            item = self._brief(sid)
            item["subject_type"] = 2
            items.append(item)
        return {"total": len(items), "items": items[: int(limit)]}

    async def get_calendar(self):
        weekdays = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
        items = [
            {
                "id": 12345,
                "name": "命运石之门",
                "air_date": "2011-04-06",
                "rating": "8.8 分",
                "image": "https://example.invalid/12345.jpg",
            },
            {
                "id": 50001,
                "name": "追番动画",
                "air_date": "2020-01-01",
                "rating": "9.0 分",
                "image": "https://example.invalid/50001.jpg",
            },
            {
                "id": 70001,
                "name": "国产新番",
                "name_original": "Chinese Anime",
                "air_date": "2024-01-01",
                "rating": "7.0 分",
                "image": "https://example.invalid/70001.jpg",
            },
        ]
        return [
            {"weekday_id": index, "weekday": weekdays[index - 1], "items": items}
            for index in range(1, 8)
        ]


class FakeAniList:
    def __init__(self):
        self.search_calls = []
        self.rec_calls = []

    async def search(self, query, *, media_type="ANIME", limit=5):
        self.search_calls.append(query)
        return [
            {
                "id": 9253,
                "title": "Steins;Gate",
                "title_english": "Steins;Gate",
                "title_romaji": "Steins;Gate",
                "title_native": "シュタインズ・ゲート",
                "synonyms": [],
                "score": 89,
                "episodes": 24,
                "format": "TV",
                "season_year": 2011,
                "genres": ["Sci-Fi", "Thriller"],
                "site_url": "https://anilist.co/anime/9253",
                "studios": ["White Fox"],
                "is_adult": False,
            }
        ]

    async def seasonal(self, *, season=None, year=None, limit=10):
        return (
            "FALL",
            2026,
            [
                {
                    "id": 100,
                    "title": "Season Pick One",
                    "title_english": "Season Pick One",
                    "score": 88,
                    "episodes": 12,
                    "format": "TV",
                    "season_year": 2026,
                    "site_url": "https://anilist.co/anime/100",
                },
                {
                    "id": 101,
                    "title": "Season Pick Two",
                    "title_english": "Season Pick Two",
                    "score": 80,
                    "episodes": 24,
                    "format": "TV",
                    "season_year": 2026,
                    "site_url": "https://anilist.co/anime/101",
                },
            ],
        )

    async def recommendations(self, media_id, *, limit=8):
        self.rec_calls.append((media_id, limit))
        return [
            {
                "id": 300,
                "title": "Rec Alpha",
                "title_english": "Rec Alpha",
                "score": 84,
                "season_year": 2020,
                "format": "TV",
                "site_url": "https://anilist.co/anime/300",
            },
            {
                "id": 301,
                "title": "Rec Beta",
                "title_english": "Rec Beta",
                "score": 81,
                "season_year": 2021,
                "format": "TV",
                "site_url": "https://anilist.co/anime/301",
            },
        ]


class FakeTrace:
    def __init__(self):
        self.called = 0
        self.payload = b""

    async def search_image(self, data, **kwargs):
        self.called += 1
        self.payload = data
        return {
            "matches": [
                {
                    "similarity": 0.96,
                    "title": "Steins;Gate",
                    "episode": 2,
                    "from_time": 100.0,
                    "to_time": 105.0,
                    "site_url": "https://anilist.co/anime/9253",
                },
                {
                    "similarity": 0.81,
                    "title": "Other Show",
                    "episode": 5,
                    "from_time": 10.0,
                    "to_time": 12.0,
                    "site_url": "https://anilist.co/anime/999",
                },
            ],
            "quota": 100,
            "quota_used": 3,
            "frame_count": 10,
        }

    async def me(self):
        return {"quota": 100, "quota_used": 3, "priority": 0}


CONFIG = {
    "enable": True,
    "network": {"timeout": 20},
    "bangumi": {"enable": True, "search_limit": 4, "summary_max_chars": 200},
    "moegirl": {"enable": True, "search_limit": 5, "extract_max_chars": 900},
    "anilist": {"enable": True},
    "trace_moe": {"enable": True},
    "subscriptions": {"enable": True, "default_time": "08:30"},
    "reply": {"render_mode": "纯文本", "cache_ttl": 300, "show_source_link": False},
}


# ============================================================ 单元测试
def test_anilist_unit() -> None:
    print("\n[1] AniList / trace.moe / quiz / digest 纯逻辑")
    anilist_mod = importlib.import_module(f"{PACKAGE}.core.anilist")
    check(
        "current_season 12 月是 FALL",
        anilist_mod.current_season(dt.datetime(2026, 12, 24)) == ("FALL", 2026),
    )
    check(
        "current_season 4 月是 SPRING",
        anilist_mod.current_season(dt.datetime(2026, 4, 1)) == ("SPRING", 2026),
    )

    class FakeHttp:
        def __init__(self):
            self.calls = []

        async def request(self, method, url, **kwargs):
            self.calls.append((method, url, kwargs.get("json_body"), kwargs.get("cache_key")))
            query = (kwargs.get("json_body") or {}).get("query", "")
            variables = (kwargs.get("json_body") or {}).get("variables") or {}
            if "search" in variables:
                return {
                    "data": {
                        "Page": {
                            "media": [
                                {
                                    "id": 1,
                                    "title": {
                                        "romaji": "Steins;Gate",
                                        "english": "Steins;Gate",
                                        "native": "SG",
                                    },
                                    "averageScore": 89,
                                    "episodes": 24,
                                    "format": "TV",
                                    "seasonYear": 2011,
                                    "genres": ["Sci-Fi"],
                                    "isAdult": False,
                                    "siteUrl": "https://anilist.co/anime/1",
                                    "coverImage": {"medium": "https://example.invalid/1.jpg"},
                                    "studios": {"nodes": [{"name": "White Fox"}]},
                                }
                            ]
                        }
                    }
                }
            if "season" in variables:
                return {
                    "data": {
                        "Page": {
                            "media": [{"id": 2, "title": {"romaji": "S2"}, "averageScore": 80}]
                        }
                    }
                }
            if "recommendations" in query:
                return {
                    "data": {
                        "Media": {
                            "recommendations": {
                                "nodes": [
                                    {
                                        "rating": 100,
                                        "mediaRecommendation": {
                                            "id": 3,
                                            "type": "ANIME",
                                            "title": {"romaji": "R1"},
                                            "averageScore": 85,
                                            "isAdult": False,
                                        },
                                    },
                                    {
                                        "rating": 90,
                                        "mediaRecommendation": {
                                            "id": 4,
                                            "type": "ANIME",
                                            "title": {"romaji": "R2"},
                                            "averageScore": 82,
                                            "isAdult": True,
                                        },
                                    },
                                ]
                            }
                        }
                    }
                }
            if "id" in variables and "recommendations" not in query:
                return {
                    "data": {
                        "Media": {
                            "id": 1,
                            "title": {"romaji": "Steins;Gate"},
                            "averageScore": 89,
                            "isAdult": False,
                        }
                    }
                }
            return {"data": {}}

    fh = FakeHttp()
    client = anilist_mod.AniListClient(fh)  # type: ignore[arg-type]
    rows = run(client.search("Steins;Gate", limit=1))
    check(
        "AniList 搜索解析",
        len(rows) == 1 and rows[0]["score"] == 89 and rows[0]["studios"] == ["White Fox"],
    )
    check(
        "AniList POST 到 GraphQL",
        fh.calls
        and fh.calls[0][0] == "POST"
        and fh.calls[0][1].startswith("https://graphql.anilist.co"),
    )
    season, year, items = run(client.seasonal(limit=1))
    check("AniList 本季解析", season == "FALL" and items and items[0]["title"] == "S2")
    recs = run(client.recommendations(1, limit=5))
    check("AniList 推荐过滤成人", len(recs) == 1 and recs[0]["id"] == 3, str(recs))
    check("AniList 推荐 rating 保留", recs[0].get("recommend_rating") == 100)
    media = run(client.get_media(1))
    check("AniList get_media", media is not None and media["title"] == "Steins;Gate")
    best = anilist_mod.pick_best_media(
        [
            {"title": "Steins;Gate 0", "season_year": 2018},
            {"title": "Steins;Gate", "season_year": 2011},
        ],
        "Steins;Gate",
        year=2011,
    )
    check("pick_best_media 精确匹配", best is not None and best.get("title") == "Steins;Gate")

    # trace.moe
    trace_mod = importlib.import_module(f"{PACKAGE}.core.tracemoe")
    check("PNG 嗅探", trace_mod.sniff_image_type(b"\x89PNG\r\n\x1a\nxxx")[1] == "image/png")
    check("JPEG 嗅探", trace_mod.sniff_image_type(b"\xff\xd8\xffxxx")[1] == "image/jpeg")

    class FakeTraceHttp:
        def __init__(self):
            self.calls = []

        async def post_multipart(self, url, *, fields=None, files=None, **kwargs):
            self.calls.append((url, files))
            return {
                "quota": 100,
                "quotaUsed": 2,
                "frameCount": 5,
                "result": [
                    {
                        "anilist": {
                            "id": 1,
                            "title": {"english": "A", "romaji": "A", "native": "A"},
                            "isAdult": False,
                        },
                        "similarity": 0.92,
                        "episode": 1,
                        "from": 1.0,
                        "to": 2.0,
                    },
                    {
                        "anilist": {"id": 2, "title": {"english": "Adult"}, "isAdult": True},
                        "similarity": 0.99,
                        "episode": 1,
                    },
                    {"anilist": 3, "similarity": 0.85, "episode": 2},
                ],
            }

        async def get_json(self, url, **kwargs):
            return {"quota": 100, "quotaUsed": 7}

    th = FakeTraceHttp()
    tc = trace_mod.TraceMoeClient(th)  # type: ignore[arg-type]
    out = run(tc.search_image(b"\xff\xd8\xffabc"))
    check(
        "trace.moe 调 multipart 上传",
        th.calls and "/search?" in th.calls[0][0] and "file" in th.calls[0][1],
    )
    check("trace.moe 成人结果被过滤", all(m["title"] != "Adult" for m in out["matches"]))
    check("trace.moe 按相似度排序", [m["similarity"] for m in out["matches"]] == [0.92, 0.85])
    check("trace.moe 配额字段", out["quota"] == 100 and out["quota_used"] == 2)
    me = run(tc.me())
    check("trace.moe me()", me["quota_used"] == 7)

    # quiz
    quiz_mod = importlib.import_module(f"{PACKAGE}.core.quiz")
    pool = [
        {
            "id": i,
            "name_cn": f"作品{i}",
            "name": f"Work{i}",
            "image": "x",
            "date": "2020-01-01",
            "eps_count": 12,
        }
        for i in range(1, 8)
    ]
    import random

    q = quiz_mod.build_quiz(pool, rng=random.Random(42))
    check(
        "猜番出题 4 选项",
        q is not None and len(q["options"]) == 4 and q["options"][q["answer_index"]] == q["title"],
    )
    check("猜番选项唯一", len(set(q["options"])) == 4)
    check("猜番提示含年份", "2020 年" in q["hint"] and "12 集" in q["hint"], q["hint"])
    check("作答解析 A/1", quiz_mod.parse_choice("A") == 0 and quiz_mod.parse_choice("2") == 1)
    check("作答解析非法", quiz_mod.parse_choice("Z") is None and quiz_mod.parse_choice("9") is None)
    check("池子不足返回 None", quiz_mod.build_quiz(pool[:2]) is None)

    # digest（v1.4.2：逐会话启停/时间；内容只保留今日新番）
    digest_mod = importlib.import_module(f"{PACKAGE}.core.digest")
    check("时间解析 8:5", digest_mod.parse_digest_time("8:5") == "08:05")
    check("时间解析 20", digest_mod.parse_digest_time("20") == "20:00")
    check("时间解析非法", digest_mod.parse_digest_time("25:00") is None)
    rec = {"time": "08:30", "enabled": True, "last_date": ""}
    now = dt.datetime(2026, 12, 24, 8, 30)
    check("到点应发送", digest_mod.is_due(rec, now) is True)
    check("同一天不重复", digest_mod.is_due({**rec, "last_date": "2026-12-24"}, now) is False)
    check("未到点不发", digest_mod.is_due(rec, dt.datetime(2026, 12, 24, 8, 29)) is False)
    check("关闭后不发", digest_mod.is_due({**rec, "enabled": False}, now) is False)

    # 日漫筛选（meta_tags → tags → 国家/地区 → 日文假名/官网等证据）
    check(
        "日漫：meta_tags 日本",
        digest_mod.is_japanese_anime({"meta_tags": ["TV", "日本", "漫画改"]}) is True,
    )
    check(
        "日漫：meta_tags 中国排除",
        digest_mod.is_japanese_anime({"meta_tags": ["TV", "中国"]}) is False,
    )
    check(
        "日漫：meta_tags 美国排除",
        digest_mod.is_japanese_anime({"meta_tags": ["TV", "美国"]}) is False,
    )
    check(
        "日漫：meta_tags 欧美排除",
        digest_mod.is_japanese_anime({"meta_tags": ["原创", "欧美", "WEB"]}) is False,
    )
    check(
        "日漫：tags 日本回退",
        digest_mod.is_japanese_anime({"tags": [{"name": "日本"}, {"name": "TV"}]}) is True,
    )
    check(
        "日漫：tags 国产排除",
        digest_mod.is_japanese_anime({"tags": [{"name": "国产"}, {"name": "国漫"}]}) is False,
    )
    check(
        "日漫：国家/地区字段日本",
        digest_mod.is_japanese_anime({"infobox": [{"key": "国家/地区", "value": "日本"}]}) is True,
    )
    check(
        "日漫：国家/地区字段中国排除",
        digest_mod.is_japanese_anime({"infobox": [{"key": "国家/地区", "value": "中国大陆"}]})
        is False,
    )
    check(
        "日漫：日文假名回退",
        digest_mod.is_japanese_anime({"name": "おしりたんてい", "meta_tags": ["TV"]}) is True,
    )
    check(
        "日漫：日本官网回退",
        digest_mod.is_japanese_anime(
            {"name": "Foo", "infobox": [{"key": "官方网站", "value": "https://foo.jp"}]}
        )
        is True,
    )
    check(
        "日漫：无证据默认排除",
        digest_mod.is_japanese_anime({"name": "Some Show", "meta_tags": ["TV"]}) is False,
    )
    check(
        "日漫：中日合拍按非日漫",
        digest_mod.is_japanese_anime({"meta_tags": ["日本", "中国"]}) is False,
    )
    check("日漫：None 安全", digest_mod.is_japanese_anime(None) is False)
    filtered = run(
        digest_mod.filter_japanese_items(
            None,
            [
                {"id": 1, "meta_tags": ["日本", "TV"]},
                {"id": 2, "meta_tags": ["中国", "TV"]},
                {"id": 3, "meta_tags": ["TV"], "name": "Some Show"},
            ],
        )
    )
    check("filter_japanese_items 仅保留日漫", [i["id"] for i in filtered] == [1], str(filtered))
    check("filter_japanese_items 空输入", run(digest_mod.filter_japanese_items(None, [])) == [])

    shelf = {
        "items": {
            str(12345): {"subject_id": 12345, "title": "命运石之门", "status": 3, "ep_status": 2}
        }
    }
    calendar = [
        {
            "weekday_id": 4,
            "weekday": "星期四",
            "items": [
                {"id": 12345, "name": "命运石之门", "air_date": "2011-04-06", "rating": "8.8 分"},
                {"id": 999, "name": "其他新番", "air_date": "2020-01-01", "rating": "7.9 分"},
            ],
        },
        {
            "weekday_id": 5,
            "weekday": "星期五",
            "items": [
                {"id": 777, "name": "明天的新番", "air_date": "2021-01-01", "rating": "8.0 分"}
            ],
        },
    ]
    today_items = digest_mod.select_today_items(calendar, now)
    check("只选今天（星期四）的新番", [i["id"] for i in today_items] == [12345, 999])
    check("其他星期不混入", all(i["id"] != 777 for i in today_items))
    check(
        "非今日返回空",
        digest_mod.select_today_items(calendar, dt.datetime(2026, 12, 26, 8, 30)) == [],
    )

    text = digest_mod.compose_digest(calendar, shelf, "测试员", now=now)
    check("文本含日期/星期", "2026-12-24" in text and "星期四" in text)
    check(
        "文本仅含今日新番", "命运石之门" in text and "其他新番" in text and "明天的新番" not in text
    )
    check(
        "文本不再包含个人追番",
        "你的追番" not in text and "测试员" not in text and "今日更新（你的追番）" not in text,
    )
    check(
        "文本使用今日日漫文案",
        "今日新番（日漫）" in text and "今日共 2 部日漫" in text and "仅统计日漫" in text,
    )
    check(
        "放送表获取失败降级",
        "获取失败"
        in digest_mod.compose_digest([], shelf, "测试员", now=now, calendar_error="timeout"),
    )
    check("无放送时降级", "暂无可展示的日漫新番" in digest_mod.compose_digest([], None, now=now))
    # 传入已筛选的日漫列表时，文本只含筛选结果
    filtered_text = digest_mod.compose_digest(
        calendar, now=now, items=[{"id": 12345, "name": "命运石之门", "rating": "8.8 分"}]
    )
    check(
        "文本优先使用已筛选列表", "命运石之门" in filtered_text and "其他新番" not in filtered_text
    )
    many = [
        {"id": i, "name": f"新番{i}", "air_date": "2020-01-01", "rating": "8.0 分"}
        for i in range(1, 31)
    ]
    many_days = [{"weekday_id": 4, "weekday": "星期四", "items": many}]
    many_text = digest_mod.compose_digest(many_days, now=now)
    check(
        "超过 24 部只展示前 24",
        "展示前 24 部" in many_text and "新番24" in many_text and "新番25" not in many_text,
    )
    check("注明剩余数量", "还有 6 部" in many_text)

    # 订阅存储：逐会话关闭时保留记录，但调度/计数忽略
    store = digest_mod.SubscriptionStore(FakeStorage())
    base_record = {
        "session": "aiocqhttp:GroupMessage:g1",
        "time": "09:00",
        "enabled": False,
        "last_date": "",
    }
    run(store.save("aiocqhttp:g1", base_record))
    check("关闭记录保留但不计入订阅数", run(store.count()) == 0 and run(store.count_all()) == 1)
    check("默认 list_all 排除关闭会话", run(store.list_all()) == [])
    check("include_disabled 可取回关闭记录", len(run(store.list_all(include_disabled=True))) == 1)
    run(store.save("aiocqhttp:g1", {**base_record, "enabled": True}))
    check("重新开启后计入订阅数", run(store.count()) == 1)
    check("另一会话互不影响", run(store.get("aiocqhttp:other")) is None)

    # providers
    providers = importlib.import_module(f"{PACKAGE}.core.providers")
    caps = providers.provider_capabilities()
    check("Provider 注册 4 个源", set(caps) == {"bangumi", "moegirl", "anilist", "trace_moe"})
    check(
        "Provider 能力声明", "seasonal" in caps["anilist"] and "image_search" in caps["trace_moe"]
    )

    # config/i18n
    schema = json.loads((PLUGIN_ROOT / "config.schema.json").read_text(encoding="utf-8"))
    legacy = json.loads((PLUGIN_ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    i18n = json.loads(
        (PLUGIN_ROOT / ".astrbot-plugin" / "i18n" / "en-US.json").read_text(encoding="utf-8")
    )
    check(
        "配置含 anilist/trace_moe/subscriptions",
        {"anilist", "trace_moe", "subscriptions"} <= set(schema),
    )
    check("新旧 schema 一致", schema == legacy)
    check("i18n 含新配置组", {"anilist", "trace_moe", "subscriptions"} <= set(i18n["config"]))
    check("AniList 默认开启", schema["anilist"]["items"]["enable"]["default"] is True)


def test_shelf_unit() -> None:
    print("\n[2] 个人书架数据模型与双向同步")
    shelf_mod = importlib.import_module(f"{PACKAGE}.core.shelf")
    check("状态别名", shelf_mod.parse_status("在看") == 3 and shelf_mod.parse_status("wish") == 1)
    check("非法状态", shelf_mod.parse_status("xx") is None)

    subject = {
        "id": 12345,
        "name": "STEINS;GATE",
        "name_cn": "命运石之门",
        "type": "动画",
        "date": "2011-04-06",
        "rating": "8.8 分 / 1000 人评分",
        "eps_count": 3,
        "image": "https://example.invalid/12345.jpg",
        "url": "https://bgm.tv/subject/12345",
    }
    entry = shelf_mod.entry_from_subject(subject, status=1, dirty=True)
    check("entry 标题中文优先", entry["title"] == "命运石之门")
    check("entry 类型为 int", entry["subject_type"] == 2)
    check("entry 评分从 rating 解析", entry["score"] == 8.8)
    check("entry dirty 标记", entry["dirty"] is True)
    payload = shelf_mod.collection_payload(entry)
    check("收藏 payload", payload["type"] == 1 and payload["rate"] == 0 and payload["tags"] == [])
    check("动画 payload 不带 ep_status", "ep_status" not in payload)
    book = shelf_mod.entry_from_subject(
        {**subject, "type": "书籍", "subject_type": 1}, status=2, rate=9, ep_status=5
    )
    book_payload = shelf_mod.collection_payload(book)
    check(
        "书籍 payload 带 ep_status",
        book_payload.get("ep_status") == 5 and book_payload["type"] == 2,
    )

    remote_raw = {
        "subject_id": 50001,
        "subject_type": 2,
        "rate": 7,
        "type": 3,
        "comment": "好看",
        "tags": ["科幻", "神作"],
        "ep_status": 2,
        "vol_status": 0,
        "updated_at": "2026-12-24T00:00:00+08:00",
        "private": False,
        "subject": {
            "id": 50001,
            "type": 2,
            "name": "Following",
            "name_cn": "追番动画",
            "images": {"common": "https://example.invalid/50001.jpg"},
            "eps": 12,
            "date": "2020-01-01",
            "score": 9.0,
        },
    }
    normalized = shelf_mod.normalize_remote_collection(remote_raw)
    check(
        "远端收藏归一化",
        normalized["title"] == "追番动画"
        and normalized["status"] == 3
        and normalized["dirty"] is False,
    )
    check("远端 tags 保留", normalized["tags"] == ["科幻", "神作"])

    # 双向同步：远端新增/更新、本地 dirty 推送、远端删除、本地进度推送
    bgm = FakeBgm()
    account = {"username": "tester", "access_token": "valid-token"}
    shelf = {"version": 1, "items": {}}
    # 本地新增 dirty（想看）+ 另一条本地 dirty（在看）
    local_new = shelf_mod.entry_from_subject(subject, status=1)
    shelf["items"][str(local_new["subject_id"])] = local_new
    second = shelf_mod.entry_from_subject(
        {
            **subject,
            "id": 50001,
            "name_cn": "追番动画",
            "name": "Following Anime",
            "date": "2020-01-01",
            "image": "https://example.invalid/50001.jpg",
        },
        status=3,
        ep_status=2,
        progress_dirty=True,
    )
    shelf["items"][str(second["subject_id"])] = second
    # 在 sync 前给第二条设置进度并触发剧集推送
    outcome = run(shelf_mod.sync_shelf(bgm, account, shelf))
    check("同步推送本地 dirty", outcome["pushed"] == 2 and outcome["errors"] == [], str(outcome))
    check("推送后 dirty 清零", all(not e["dirty"] for e in shelf["items"].values()))
    check(
        "远端同名 dirty 条目记为冲突并本地优先",
        outcome["pulled"] == 0 and outcome["conflicts"] == 1 and outcome["remote_total"] == 1,
        str(outcome),
    )
    check(
        "远端原有 50001 被本地 dirty 覆盖后推送", any(call[0] == 50001 for call in bgm.post_calls)
    )
    # 本地新条目应被创建到远端
    check("本地新条目写入远端", 12345 in bgm.collections)
    check(
        "新条目 payload type 1",
        any(call[0] == 12345 and call[1]["type"] == 1 for call in bgm.post_calls),
    )
    # 进度：在看 50001 看 2 集 → patch 前两集 type=2，其余 type=0
    patch_types = [call[2] for call in bgm.patch_calls if call[0] == 50001]
    check("剧集进度推送两次 PATCH", patch_types == [2, 0], str(patch_types))
    watched_ids = [call[1] for call in bgm.patch_calls if call[0] == 50001 and call[2] == 2][0]
    check(
        "前两集标记看过",
        len(watched_ids) == 2 and watched_ids == [5000101, 5000102],
        str(watched_ids),
    )
    # 第二次 sync：远端无变化，无 dirty，无需推送
    again = run(shelf_mod.sync_shelf(bgm, account, shelf))
    check("无变化时幂等", again["pushed"] == 0 and again["pulled"] == 0, str(again))
    # 远端更新（改评分/评论）→ 拉取覆盖本地非 dirty 条目
    bgm.collections[50001]["rate"] = 9
    bgm.collections[50001]["comment"] = "二刷"
    outcome2 = run(shelf_mod.sync_shelf(bgm, account, shelf))
    check(
        "远端更新拉取",
        outcome2["pulled"] == 1 and shelf["items"]["50001"]["rate"] == 9,
        str(outcome2),
    )
    check("远端评论拉取", shelf["items"]["50001"]["comment"] == "二刷")
    # 远端删除非 dirty → 本地移除
    del bgm.collections[12345]
    outcome3 = run(shelf_mod.sync_shelf(bgm, account, shelf))
    check(
        "远端删除本地移除",
        outcome3["removed"] == 1 and "12345" not in shelf["items"],
        str(outcome3),
    )
    # 冲突：本地 dirty 优先且保留
    shelf["items"]["50001"]["rate"] = 10
    shelf["items"]["50001"]["dirty"] = True
    bgm.collections[50001]["rate"] = 6
    outcome4 = run(shelf_mod.sync_shelf(bgm, account, shelf))
    check(
        "冲突本地优先",
        outcome4["conflicts"] == 1 and shelf["items"]["50001"]["rate"] == 10,
        str(outcome4),
    )
    check("冲突项推送到远端", bgm.collections[50001]["rate"] == 10)
    # 写入失败保留 dirty
    bgm.fail_writes = True
    shelf["items"]["50001"]["rate"] = 8
    shelf["items"]["50001"]["dirty"] = True
    outcome5 = run(shelf_mod.sync_shelf(bgm, account, shelf))
    check("写入失败保留 dirty", outcome5["errors"] and shelf["items"]["50001"]["dirty"] is True)
    bgm.fail_writes = False

    stats = shelf_mod.shelf_stats(shelf)
    check("统计总数", stats["total"] == 1)
    check("统计平均分", stats["rated_count"] == 1 and stats["avg_score"] == 8.0, str(stats))
    text = shelf_mod.format_shelf_stats(stats, nickname="测试员")
    check("统计文本", "测试员" in text and "在看" in text)
    listing = shelf_mod.format_shelf_text(
        shelf_mod.sorted_shelf_entries(shelf), status_label="全部"
    )
    check("书架文本含标题", "追番动画" in listing)


# ============================================================ 指令级测试
def test_commands() -> None:
    print("\n[3] v1.4 指令流程（假客户端）")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    ctx = FakeContext()
    plugin = main_mod.AcgnQueryPlugin(ctx, CONFIG)
    bgm, ani, trace = FakeBgm(), FakeAniList(), FakeTrace()
    plugin.bangumi = bgm
    plugin.anilist = ani
    plugin.tracemoe = trace
    plugin._summary["subscriptions_enabled"] = True
    plugin._summary["digest_time"] = "08:30"

    # 登录：群里拒绝、私聊坏 token、私聊成功
    group_ev = VEvent(private=False, sender="u1", group="g1")
    run(_collect(plugin.cmd_login(group_ev, "valid-token")))
    check("群聊中拒绝提交令牌", any("私聊" in m for m in group_ev.outputs) and not ctx.storage.data)
    check("群聊令牌未保存", run(plugin.userdata.get_account("aiocqhttp:u1")) is None)
    bad_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_login(bad_ev, "bad-token")))
    check("坏令牌登录失败", any("登录失败" in m for m in bad_ev.outputs))
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_login(ev, "valid-token")))
    login_text = "\n".join(ev.outputs)
    check(
        "私聊登录成功",
        "已登录 Bangumi：测试员" in login_text and "@tester" in login_text,
        login_text[:160],
    )
    check("登录输出不含令牌", "valid-token" not in login_text)
    acct = run(plugin.userdata.get_account("aiocqhttp:u1"))
    check(
        "账号令牌已保存",
        acct is not None and acct["access_token"] == "valid-token" and acct["username"] == "tester",
    )
    shelf = run(plugin.userdata.get_shelf("aiocqhttp:u1"))
    check("登录时拉取远端收藏", len(shelf["items"]) == 1 and "50001" in shelf["items"], str(shelf))
    # 第二个用户独立登录
    ev2 = VEvent(private=True, sender="u2")
    run(_collect(plugin.cmd_login(ev2, "valid-token")))
    check("多用户账号同时记录", run(plugin.userdata.account_count()) == 2)
    check(
        "第二个用户独立书架",
        run(plugin.userdata.get_shelf("aiocqhttp:u2")).get("items") is not None,
    )
    acct_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_account(acct_ev)))
    check(
        "账号状态不显示令牌",
        "已保存（不显示）" in "\n".join(acct_ev.outputs)
        and "valid-token" not in "\n".join(acct_ev.outputs),
    )

    # 想看（新增）→ 立即 push
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_want(ev, "12345")))
    check(
        "想看指令成功并同步",
        "已同步到 Bangumi" in "\n".join(ev.outputs)
        and any("标记为「想看」" in m for m in ev.outputs),
        str(ev.outputs),
    )
    check(
        "想看写入本地状态 1",
        run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]["12345"]["status"] == 1,
    )
    check(
        "想看推送到 Bangumi",
        any(call[0] == 12345 and call[1]["type"] == 1 for call in bgm.post_calls),
    )

    # 评分（显式 ID）
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_rate(ev, "12345 9")))
    check(
        "评分指令",
        "9/10" in "\n".join(ev.outputs)
        and run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]["12345"]["rate"] == 9,
        str(ev.outputs),
    )
    # 短评（显式 ID）
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_comment(ev, "12345 神作，强烈推荐")))
    check("短评指令", "已为《命运石之门》保存短评" in "\n".join(ev.outputs))
    check(
        "短评写入本地",
        run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]["12345"]["comment"]
        == "神作，强烈推荐",
    )
    # 进度（显式 ID）
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_progress(ev, "12345 2")))
    check("进度指令", "进度更新为 2/3 集" in "\n".join(ev.outputs), str(ev.outputs))
    progress_entry = run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]["12345"]
    check("进度写入本地", progress_entry["ep_status"] == 2 and progress_entry["status"] == 3)
    check("进度推送剧集", any(call[0] == 12345 for call in bgm.patch_calls))
    check(
        "进度已同步清 dirty",
        progress_entry["dirty"] is False and progress_entry["progress_dirty"] is False,
    )

    # 书架 / 统计（纯文本 fallback）
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_shelf(ev, "")))
    shelf_text = "\n".join(ev.outputs)
    check("书架展示条目", "命运石之门" in shelf_text and "追番动画" in shelf_text, shelf_text[:300])
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_stats(ev)))
    check(
        "统计指令", "ACGN 书架统计" in "\n".join(ev.outputs) and "测试员" in "\n".join(ev.outputs)
    )

    # 显式指定 ID 的 评分/短评/进度 不需要当前选择
    # 同步：远端新增 60001 → 拉取
    bgm.collections[60001] = bgm._raw(60001, status=1, rate=0)
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_sync(ev)))
    check("同步指令拉取远端新增", "拉取远端更新：1 条" in "\n".join(ev.outputs), str(ev.outputs))
    check(
        "同步后本地有新增条目", "60001" in run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]
    )

    # 对比
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_compare(ev, "12345")))
    compare_text = "\n".join(ev.outputs)
    check(
        "对比含 Bangumi 与 AniList 评分",
        "Bangumi：8.8 分" in compare_text and "AniList：89/100" in compare_text,
        compare_text[:300],
    )
    check("对比调用 AniList 搜索", "STEINS;GATE" in ani.search_calls)
    # 本季
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_season(ev, "5")))
    season_text = "\n".join(ev.outputs)
    check(
        "本季含 AniList 作品",
        "Season Pick One" in season_text and "2026 秋季新番" in season_text,
        season_text[:300],
    )
    # 推荐
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_recommend(ev, "12345")))
    rec_text = "\n".join(ev.outputs)
    check(
        "推荐含 AniList 相似作品",
        "Rec Alpha" in rec_text and "AniList 推荐" in rec_text and "喜欢《命运石之门》" in rec_text,
        rec_text[:300],
    )
    # 随机盲盒
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_random(ev, "动画")))
    random_text = "\n".join(ev.outputs)
    check(
        "随机盲盒命中高分池",
        "随机盲盒" in random_text and "作品甲" in random_text,
        random_text[:300],
    )
    check("随机调用 browse 类型 2", bgm.browse_calls and bgm.browse_calls[-1]["type"] == 2)

    # 以图搜番
    image_ev = VEvent(private=True, sender="u1", messages=[ImageStub(b"\xff\xd8\xffdummy")])
    run(_collect(plugin.cmd_image_search(image_ev, "")))
    image_text = "\n".join(image_ev.outputs)
    check(
        "以图搜番命中",
        "以图搜番结果" in image_text and "Steins;Gate" in image_text and "第 2 集" in image_text,
        image_text[:300],
    )
    check("以图搜番调用 trace 客户端", trace.called == 1 and trace.payload == b"\xff\xd8\xffdummy")
    no_image_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_image_search(no_image_ev, "")))
    check("无图时提示", "没有在当前消息里找到图片" in "\n".join(no_image_ev.outputs))

    # 订阅 + 今日新番：逐会话启停/时间、封面图卡、手动触发
    digest_mod = importlib.import_module(f"{PACKAGE}.core.digest")
    store = digest_mod.SubscriptionStore(ctx.storage)
    covers_seen: list[str] = []

    async def fake_cover_uri(url, **kwargs):
        covers_seen.append(str(url))
        return "data:image/jpeg;base64,COVER" if url else ""

    plugin.renderer.image_uri = fake_cover_uri
    rendered: dict[str, list] = {"calls": []}

    async def fake_render(kind, card, **kwargs):
        rendered["calls"].append((kind, card))
        return "E:/fake/daily-digest.jpg"

    plugin.renderer.render = fake_render

    # 手动 /冻鳗 今日新番（文本偏好会话 → 文本降级；图片偏好会话 → 图片）
    manual_text_ev = VEvent(private=True, sender="u4")
    run(_collect(plugin.cmd_today(manual_text_ev, "")))
    manual_text = "\n".join(manual_text_ev.outputs)
    check(
        "今日新番手动文本降级",
        "今日新番" in manual_text
        and "命运石之门" in manual_text
        and "追番动画" in manual_text
        and "你的追番" not in manual_text,
        manual_text[:220],
    )
    check("日报文本已过滤国产新番", "国产新番" not in manual_text, manual_text[:300])
    manual_img_ev = VEvent(private=True, sender="u5")
    plugin._prefs[plugin._scope(manual_img_ev)] = "图片卡片"
    before_calls = len(rendered["calls"])
    run(_collect(plugin.cmd_today(manual_img_ev, "")))
    check(
        "今日新番手动出图",
        manual_img_ev.images == ["E:/fake/daily-digest.jpg"]
        and len(rendered["calls"]) == before_calls + 1,
        str(manual_img_ev.images),
    )
    manual_card = rendered["calls"][-1][1]
    check(
        "手动图卡含名称/封面/日期",
        [i["title"] for i in manual_card["items"]] == ["命运石之门", "追番动画"]
        and all(i["cover"].startswith("data:image") for i in manual_card["items"])
        and "国产新番" not in str(manual_card)
        and manual_card["date_label"] == dt.datetime.now().strftime("%Y-%m-%d")
        and manual_card["total"] == 2,
    )
    check(
        "手动触发不产生订阅记录",
        run(store.get(plugin._scope(manual_text_ev))) is None and run(store.count()) == 0,
    )

    # 会话 A：09:15；会话 B：10:30（各自独立）
    sub_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_subscribe(sub_ev, "09:15")))
    sub_text = "\n".join(sub_ev.outputs)
    check(
        "订阅成功",
        "已订阅每日新番推送：每天 09:15" in sub_text and "仅本会话" in sub_text,
        sub_text,
    )
    check("订阅计数 1", plugin._summary.get("subscription_count") == 1)
    scope1 = plugin._scope(sub_ev)
    rec1 = run(store.get(scope1))
    check(
        "订阅记录含时间/会话/开启",
        rec1 is not None
        and rec1["time"] == "09:15"
        and rec1["enabled"] is True
        and rec1["session"] == sub_ev.unified_msg_origin,
        str(rec1),
    )
    sub_ev2 = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_subscribe(sub_ev2, "")))
    check("查看订阅状态", "已开启每日新番推送：每天 09:15" in "\n".join(sub_ev2.outputs))

    other_ev = VEvent(private=False, sender="u2", group="g1")
    run(_collect(plugin.cmd_subscribe(other_ev, "10:30")))
    scope2 = plugin._scope(other_ev)
    rec2 = run(store.get(scope2))
    check(
        "另一会话独立时间",
        rec2 is not None
        and rec2["time"] == "10:30"
        and rec2["session"] == other_ev.unified_msg_origin,
        str(rec2),
    )
    check("会话1时间不受影响", run(store.get(scope1))["time"] == "09:15")
    check("订阅计数 2（两会话）", plugin._summary.get("subscription_count") == 2)

    # 单独关闭会话 B：只影响 B，时间保留可重新开启
    close_ev = VEvent(private=False, sender="u2", group="g1")
    run(_collect(plugin.cmd_subscribe(close_ev, "关闭")))
    check(
        "关闭仅影响当前会话",
        "已关闭本会话" in "\n".join(close_ev.outputs)
        and plugin._summary.get("subscription_count") == 1,
    )
    rec2_closed = run(store.get(scope2))
    check(
        "关闭保留时间与记录",
        rec2_closed is not None
        and rec2_closed["enabled"] is False
        and rec2_closed["time"] == "10:30",
        str(rec2_closed),
    )
    check("关闭后 list_all 排除", scope2 not in [scope for scope, _ in run(store.list_all())])
    status_closed = VEvent(private=False, sender="u2", group="g1")
    run(_collect(plugin.cmd_subscribe(status_closed, "")))
    closed_text = "\n".join(status_closed.outputs)
    check("关闭状态可查看", "已关闭" in closed_text and "10:30" in closed_text, closed_text)
    reopen_ev = VEvent(private=False, sender="u2", group="g1")
    run(_collect(plugin.cmd_subscribe(reopen_ev, "开启")))
    check(
        "开启沿用原时间",
        "每天 10:30" in "\n".join(reopen_ev.outputs) and run(store.get(scope2))["enabled"] is True,
    )
    check("开启后计数 2", plugin._summary.get("subscription_count") == 2)

    # 已订阅会话手动 /今日新番：立即发送并把今天记为已推送（当天定时不重复）
    manual_sub_ev = VEvent(private=True, sender="u7")
    run(_collect(plugin.cmd_subscribe(manual_sub_ev, "23:59")))
    check("新增订阅用于手动触发测试", plugin._summary.get("subscription_count") == 3)
    run(_collect(plugin.cmd_today(manual_sub_ev, "")))
    manual_sub_text = "\n".join(manual_sub_ev.outputs)
    check(
        "已订阅会话手动触发成功",
        "今日新番" in manual_sub_text and "命运石之门" in manual_sub_text,
        manual_sub_text[:220],
    )
    rec7 = run(store.get(plugin._scope(manual_sub_ev)))
    check(
        "已订阅会话手动触发记为今日已推送",
        rec7 is not None
        and rec7["last_date"] == dt.datetime.now().date().isoformat()
        and rec7["enabled"] is True,
        str(rec7),
    )

    # 09:15 只推给会话 A（图片卡片）；会话 B 未到点、手动触发过的 u7 不重复
    covers_seen.clear()
    sent = run(plugin._maybe_send_digests(dt.datetime(2026, 12, 24, 9, 15)))
    check(
        "到点只发当前到期的会话",
        sent == 1 and len(ctx.sent) == 1 and ctx.sent[0][0] == sub_ev.unified_msg_origin,
        f"sent={sent} ctx.sent={len(ctx.sent)}",
    )
    if ctx.sent:
        chain = ctx.sent[0][1]
        check(
            "定时推送为图片消息",
            getattr(chain, "images", []) == ["E:/fake/daily-digest.jpg"]
            and chain.get_plain_text() == "",
            f"images={getattr(chain, 'images', None)} text={chain.get_plain_text()!r}",
        )
        card = rendered["calls"][-1][1]
        check("图片为今日新番卡", rendered["calls"][-1][0] == "digest")
        check(
            "卡片含名称/封面且不含个人追番",
            [i["title"] for i in card["items"]] == ["命运石之门", "追番动画"]
            and all(i["cover"].startswith("data:image") for i in card["items"])
            and "你的追番" not in str(card)
            and "测试员" not in str(card),
        )
        check("卡片日期/总数", card["date_label"] == "2026-12-24" and card["total"] == 2)
        check("卡片最多 24 部", len(card["items"]) <= 24)
    check(
        "仅下载今日新番封面（一次推送只构建一次）",
        covers_seen == ["https://example.invalid/12345.jpg", "https://example.invalid/50001.jpg"],
        str(covers_seen),
    )
    check("同日不重复发送", run(plugin._maybe_send_digests(dt.datetime(2026, 12, 24, 9, 16))) == 0)
    sent_later = run(plugin._maybe_send_digests(dt.datetime(2026, 12, 24, 10, 30)))
    check(
        "10:30 推送到会话 B（各会话独立）",
        sent_later == 1 and len(ctx.sent) == 2 and ctx.sent[1][0] == other_ev.unified_msg_origin,
        f"sent={sent_later} ctx.sent={len(ctx.sent)}",
    )
    check(
        "第二次推送复用同一图片",
        len(ctx.sent) == 2
        and getattr(ctx.sent[1][1], "images", []) == ["E:/fake/daily-digest.jpg"],
    )

    # 关闭 B 后，次日只推 A（关闭会话被调度忽略）
    close_ev2 = VEvent(private=False, sender="u2", group="g1")
    run(_collect(plugin.cmd_subscribe(close_ev2, "关闭")))
    sent_next = run(plugin._maybe_send_digests(dt.datetime(2026, 12, 25, 9, 15)))
    check(
        "关闭的会话不再推送",
        sent_next == 1 and len(ctx.sent) == 3 and ctx.sent[2][0] == sub_ev.unified_msg_origin,
        f"sent={sent_next} ctx.sent={len(ctx.sent)}",
    )
    check(
        "跨天再次到期可发送（图片）",
        len(ctx.sent) == 3
        and getattr(ctx.sent[2][1], "images", []) == ["E:/fake/daily-digest.jpg"],
        str(getattr(ctx.sent[2][1], "images", None)) if len(ctx.sent) > 2 else "no send",
    )

    # 猜番
    async def empty_uri(url, **kwargs):
        return ""

    plugin.renderer.image_uri = empty_uri
    quiz_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_quiz(quiz_ev, "开始")))
    quiz_text = "\n".join(quiz_ev.outputs)
    state = plugin._quiz_states.get(plugin._scope(quiz_ev), {})
    current = state.get("current") or {}
    check(
        "猜番开始输出题目",
        "猜番时间" in quiz_text
        and any(work in quiz_text for work in ("作品甲", "作品乙", "作品丙", "作品丁", "作品戊")),
        quiz_text[:260],
    )
    check("猜番形成状态", current.get("subject_id") in {60001, 60002, 60003, 60004, 60005})
    run(_collect(plugin.cmd_quiz(quiz_ev, "提示")))
    check(
        "猜番提示", any("提示：" in m and ("2020 年" in m or "12 集" in m) for m in quiz_ev.outputs)
    )
    answer_letter = "ABCD"[current.get("answer_index", 0)]
    before = len(quiz_ev.outputs)
    run(_collect(plugin.cmd_quiz(quiz_ev, answer_letter)))
    answer_text = "\n".join(quiz_ev.outputs[before:])
    check("猜番答对", "答对了" in answer_text and "已答对 1 题" in answer_text, answer_text[:200])
    check("答对后自动展示详情", "作品" in answer_text)
    run(_collect(plugin.cmd_quiz(quiz_ev, "开始")))
    run(_collect(plugin.cmd_quiz(quiz_ev, "跳过")))
    check("跳过看答案", any("答案是：" in m for m in quiz_ev.outputs[-3:]))
    run(_collect(plugin.cmd_quiz(quiz_ev, "结束")))
    check("结束猜番", "已结束猜番" in quiz_ev.outputs[-1])

    # 未登录用户书架指令提示登录
    stranger = VEvent(private=True, sender="u9")
    run(_collect(plugin.cmd_shelf(stranger, "")))
    check("未登录提示登录", "还没有登录 Bangumi" in "\n".join(stranger.outputs))

    # 窄门：登录后登出只影响当前用户
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_logout(ev)))
    check("登出当前用户", run(plugin.userdata.get_account("aiocqhttp:u1")) is None)
    check("其他用户仍登录", run(plugin.userdata.get_account("aiocqhttp:u2")) is not None)


def test_quiz_card_render() -> None:
    print("\n[4] quiz 卡片与模板")
    cards = importlib.import_module(f"{PACKAGE}.core.cards")
    import jinja2

    card = cards.quiz_card(
        cover="data:image/jpeg;base64,AAA",
        options=["命运石之门", "作品乙", "作品丙", "作品丁"],
        hint="2011 年 ｜ 24 集",
        note="回复 /冻鳗 猜 A-D 作答",
        round_no=2,
    )
    check("quiz_card 选项", [o["key"] for o in card["options"]] == ["A", "B", "C", "D"])
    check("quiz_card 标题", card["title"] == "这是哪部动画？" and card["round"] == 2)
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(_TEMPLATE_DIR)), autoescape=False)
    html = env.get_template("card_quiz.html").render(card=card)
    check("quiz 模板渲染封面", 'src="data:image/jpeg;base64,AAA"' in html)
    check("quiz 模板渲染选项/提示", "命运石之门" in html and "2011 年" in html and "猜 A-D" in html)
    check(
        "quiz 模板满足视口约定",
        'name="viewport"' in html and "width=820" in html and "width: 776px" in html,
    )

    digest = cards.digest_card(
        date_label="2026-12-24",
        weekday_label="星期四",
        items=[
            {
                "title": "命运石之门",
                "cover": "data:image/jpeg;base64,AAA",
                "rating": "8.8 分",
                "air_date": "2011-04-06",
            },
            {
                "title": "追番动画",
                "cover": "data:image/jpeg;base64,BBB",
                "rating": "9.0 分",
                "air_date": "2020-01-01",
            },
        ],
        total=12,
        footer="回复 /冻鳗 订阅 关闭 退订 · /冻鳗 今日新番 手动查看",
    )
    html_d = env.get_template("card_digest.html").render(card=digest)
    check(
        "digest 模板渲染名称/封面",
        "命运石之门" in html_d and "data:image/jpeg;base64,AAA" in html_d and "追番动画" in html_d,
    )
    check(
        "digest 模板渲染日期/总数",
        "2026-12-24" in html_d and "星期四" in html_d and "今日共 12 部" in html_d,
    )
    check("digest 模板提示超出条目", "展示前 2 部" in html_d and "今天暂时没有" not in html_d)
    check("digest 模板含水印与订阅提示", "我是冻鳗糕手" in html_d and "/冻鳗 订阅 关闭" in html_d)
    check(
        "digest 模板满足视口约定",
        'name="viewport"' in html_d
        and "width=820" in html_d
        and "width: 776px" in html_d
        and "min-height: 100vh" in html_d,
    )
    empty_html = env.get_template("card_digest.html").render(
        card=cards.digest_card(date_label="2026-12-24", weekday_label="星期四", error="timeout")
    )
    check("digest 模板空态/错误", "今天暂时没有" in empty_html and "timeout" in empty_html)


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: v1.4 feature tests")
    print("=" * 60)
    test_anilist_unit()
    test_shelf_unit()
    test_commands()
    test_quiz_card_render()
    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
