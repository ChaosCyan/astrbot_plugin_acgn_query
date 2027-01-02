"""v1.4 新功能离线测试（不访问网络）。

覆盖：
- AniList 客户端（假 HttpClient）、trace.moe 结果归一化与成人过滤；
  - 个人收藏模型（远端为准：fetch_remote_shelf / update_remote_collection，假 BangumiClient）+ 个人主页统计；
  - 登录（私聊保护）、多用户隔离、想看/评分/短评/进度/书架/我的/统计/同步 指令；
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


async def _collect_pipeline(agen, event):
    """模拟 AstrBot 调度器：handler yield 后若 event 已 stop，就不再继续消费生成器。

    真实 4.30.5 的 PipelineScheduler 在 ``event.is_stopped()`` 时会 break/return，
    提前 stop_event 的“多次 yield / yield 后置处理”会被截断；离线 _collect 不会暴露该问题。
    """
    delivered = []
    async for item in agen:
        delivered.append(item)
        if event.is_stopped():
            break
    return delivered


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
        self.send_attempts = 0
        self.fail_next_sends = 0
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
        self.send_attempts += 1
        if self.fail_next_sends > 0:
            self.fail_next_sends -= 1
            raise RuntimeError("模拟主动消息发送失败")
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
        self.stopped = False

    def get_platform_name(self):
        return "aiocqhttp"

    def get_platform_id(self):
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
        self.stopped = True

    def is_stopped(self):
        return self.stopped

    def get_messages(self):
        return self.messages


class ImageStub:
    """type(segment).__name__.lower() 含 'image'，模拟 AstrBot Image 组件。"""

    url = ""

    def __init__(self, payload: bytes):
        self.payload = payload

    async def convert_to_base64(self):
        return base64.b64encode(self.payload).decode()


class ReplyStub:
    """模拟 AstrBot Reply 组件：chain 里带被引用消息的图片等组件。"""

    def __init__(self, chain=None):
        self.chain = chain or []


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
        self.fetch_limits = []
        self.fetch_all_calls = 0
        self.collection_total_calls = 0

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

    def _raw(self, sid: int, *, status=2, rate=0, comment="", ep_status=0, private=False) -> dict:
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
            "private": bool(private),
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
        return {
            "id": 200,
            "username": "tester",
            "nickname": "测试员",
            "avatar": "https://example.invalid/avatar-m.jpg",
            "avatar_large": "https://example.invalid/avatar-l.jpg",
            "sign": "看番，然后写代码。",
            "reg_time": "2020-01-02T03:04:05+08:00",
            "user_group": 1,
        }

    async def fetch_all_user_collections_with_total(
        self, username, access_token, *, max_items=3000, page_size=50
    ):
        if access_token != "valid-token":
            raise HttpError("HTTP 401", status=401)
        self.fetch_all_calls += 1
        self.fetch_limits.append(max_items)
        rows = [copy.deepcopy(item) for item in self.collections.values()]
        return rows[:max_items], len(rows)

    async def fetch_all_user_collections(
        self, username, access_token, *, max_items=3000, page_size=50
    ):
        rows, _total = await self.fetch_all_user_collections_with_total(
            username, access_token, max_items=max_items, page_size=page_size
        )
        return rows

    async def get_user_collections(
        self,
        username,
        access_token,
        *,
        limit=30,
        offset=0,
        subject_type=None,
        collection_type=None,
    ):
        if access_token != "valid-token":
            raise HttpError("HTTP 401", status=401)
        rows = [copy.deepcopy(item) for item in self.collections.values()]
        return {"data": rows[int(offset) : int(offset) + int(limit)], "total": len(rows)}

    async def get_user_collection_total(self, username, access_token):
        if access_token != "valid-token":
            raise HttpError("HTTP 401", status=401)
        self.collection_total_calls += 1
        return len(self.collections)

    async def get_user_collection(self, username, subject_id, access_token):
        if access_token != "valid-token":
            raise HttpError("HTTP 401", status=401)
        raw = self.collections.get(int(subject_id))
        return copy.deepcopy(raw) if raw is not None else None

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
        if "private" in payload:
            raw["private"] = bool(payload["private"])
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
        self.media_calls = []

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
                "mean_score": 87,
                "episodes": 24,
                "format": "TV",
                "status": "FINISHED",
                "season_year": 2011,
                "start_date": "2011-04-06",
                "start_year": 2011,
                "genres": ["Sci-Fi", "Thriller"],
                "tags": ["Time Travel", "Science Fiction"],
                "popularity": 12345,
                "favourites": 6789,
                "description": "未来的秋叶原，偶然的相遇。",
                "cover": "https://example.invalid/anilist-9253-m.jpg",
                "cover_large": "https://example.invalid/anilist-9253-l.jpg",
                "cover_color": "#6aa6ff",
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

    async def get_media(self, media_id):
        self.media_calls.append(int(media_id))
        if int(media_id) != 9253:
            return None
        return {
            "id": 9253,
            "title": "Steins;Gate",
            "title_english": "Steins;Gate",
            "title_romaji": "Steins;Gate",
            "title_native": "シュタインズ・ゲート",
            "synonyms": [],
            "score": 89,
            "mean_score": 87,
            "episodes": 24,
            "format": "TV",
            "status": "FINISHED",
            "season_year": 2011,
            "start_date": "2011-04-06",
            "start_year": 2011,
            "genres": ["Sci-Fi", "Thriller"],
            "tags": ["Time Travel", "Science Fiction"],
            "popularity": 12345,
            "favourites": 6789,
            "description": "未来的秋叶原，偶然的相遇。",
            "cover": "https://example.invalid/anilist-9253-m.jpg",
            "cover_large": "https://example.invalid/anilist-9253-l.jpg",
            "cover_color": "#6aa6ff",
            "site_url": "https://anilist.co/anime/9253",
            "studios": ["White Fox"],
            "duration": 24,
            "is_adult": False,
        }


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
                    "anilist_id": 9253,
                    "title": "Steins;Gate",
                    "title_english": "Steins;Gate",
                    "title_romaji": "Steins;Gate",
                    "title_native": "シュタインズ・ゲート",
                    "synonyms": [],
                    "episode": 2,
                    "from_time": 100.0,
                    "to_time": 105.0,
                    "at_time": 103.0,
                    "image": "https://api.trace.moe/image/steins-1",
                    "video": "https://api.trace.moe/video/steins-1",
                    "site_url": "https://anilist.co/anime/9253",
                },
                {
                    "similarity": 0.81,
                    "anilist_id": 999,
                    "title": "Other Show",
                    "title_english": "Other Show",
                    "title_romaji": "Other Show",
                    "title_native": "Other Show",
                    "synonyms": [],
                    "episode": 5,
                    "from_time": 10.0,
                    "to_time": 12.0,
                    "at_time": 11.0,
                    "image": "https://api.trace.moe/image/other-1",
                    "video": "https://api.trace.moe/video/other-1",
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
    season, year, items = run(client.seasonal(season="FALL", year=2026, limit=1))
    check(
        "AniList 本季解析",
        season == "FALL" and year == 2026 and items and items[0]["title"] == "S2",
    )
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
                            "idMal": 1001,
                            "synonyms": ["Alias A"],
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
    check(
        "trace.moe 归一化保留 AniList/MAL/别名",
        out["matches"][0]["anilist_id"] == 1
        and out["matches"][0]["mal_id"] == 1001
        and out["matches"][0]["synonyms"] == ["Alias A"],
    )
    check(
        "preview_image_url 指定大图",
        trace_mod.preview_image_url("https://api.trace.moe/image/abc", "l")
        == "https://api.trace.moe/image/abc?size=l",
    )
    check(
        "preview_image_url 保留原 query",
        trace_mod.preview_image_url("https://api.trace.moe/image/abc?foo=1", "m")
        == "https://api.trace.moe/image/abc?foo=1&size=m",
    )
    check(
        "preview_image_url 不改非 trace 链接",
        trace_mod.preview_image_url("https://example.com/image/abc.jpg", "l")
        == "https://example.com/image/abc.jpg",
    )
    feats = importlib.import_module(f"{PACKAGE}.features")
    bgm_candidates = [
        {
            "id": 1,
            "name": "ご注文はうさぎですか？",
            "name_cn": "请问您今天要来点兔子吗？",
            "date": "2014-04-10",
        },
        {
            "id": 2,
            "name": "ご注文はうさぎですか？？",
            "name_cn": "请问您今天要来点兔子吗？？",
            "date": "2015-10-10",
        },
    ]
    picked_bgm = feats._pick_image_search_bgm(
        bgm_candidates,
        {
            "title_english": "Is the Order a Rabbit?? Season 2",
            "title_native": "ご注文はうさぎですか？？",
        },
        year=2015,
    )
    check("以图搜番 BGM 候选按年份选中续作", bool(picked_bgm) and picked_bgm["id"] == 2)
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
    enriched = {
        "id": 90001,
        "name_cn": "命运石之门",
        "name": "STEINS;GATE",
        "date": "2011-04-06",
        "eps_count": 24,
        "platform": "TV",
        "rating": "8.8 分 / 1000 人评分",
        "tags": "命运石之门、科幻、悬疑、2011年4月、TV",
        "rank": "排名 #8",
        "summary": "命运石之门发生在秋叶原。故事从一部古怪电话开始……",
        "image": "https://example.invalid/sg.jpg",
    }
    clues = quiz_mod.build_clues(enriched)
    check(
        "猜番线索三条且不泄题",
        len(clues) == 3
        and "2011 年" in clues[0]
        and "24 集" in clues[0]
        and "科幻" in clues[1]
        and "命运石之门" not in clues[1]
        and "简介" in clues[2]
        and "命运石之门" not in clues[2]
        and "这部作品" in clues[2],
        str(clues),
    )
    check(
        "猜番计分：首答/答错/提示/下限",
        quiz_mod.score_for(0, 0) == 100
        and quiz_mod.score_for(1, 0) == 75
        and quiz_mod.score_for(1, 1) == 55
        and quiz_mod.score_for(2, 3) == 20,
        str([quiz_mod.score_for(w, h) for w, h in ((0, 0), (1, 0), (1, 1), (2, 3))]),
    )
    check(
        "猜番得分说明",
        quiz_mod.score_breakdown(0, 0) == "首答命中 +100 分"
        and "答错 1 次" in quiz_mod.score_breakdown(1, 1)
        and "+55 分" in quiz_mod.score_breakdown(1, 1),
        quiz_mod.score_breakdown(1, 1),
    )
    check(
        "猜番像素档位随答错推进",
        quiz_mod.stage_for_attempts(3) == 1
        and quiz_mod.stage_for_attempts(2) == 2
        and quiz_mod.stage_for_attempts(1) == 3,
    )
    board = quiz_mod.format_leaderboard(
        {
            "u1": {"name": "玩家甲", "score": 75, "correct": 1, "best_streak": 0},
            "u2": {"name": "玩家乙", "score": 100, "correct": 1, "best_streak": 1},
        }
    )
    check(
        "猜番排行榜按积分降序",
        board.index("玩家乙") < board.index("玩家甲") and "100 分" in board and "🥇" in board,
        board,
    )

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
    print("\n[2] 个人收藏：远端为准（remote-first）/ 直写 Bangumi / 统计")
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
    entry = shelf_mod.entry_from_subject(subject, status=1)
    check("entry 标题中文优先", entry["title"] == "命运石之门")
    check("entry 类型为 int", entry["subject_type"] == 2)
    check("entry 评分从 rating 解析", entry["score"] == 8.8)
    check("已取消本地 dirty 字段", "dirty" not in entry and "progress_dirty" not in entry)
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
        and "dirty" not in normalized,
    )
    check("远端 tags 保留", normalized["tags"] == ["科幻", "神作"])

    bgm = FakeBgm()
    account = {"username": "tester", "access_token": "valid-token"}

    # 1) 每次读取：全新拉取远端，不使用传入旧本地数据
    shelf, meta = run(shelf_mod.fetch_remote_shelf(bgm, account))
    check(
        "fetch_remote_shelf 拉取远端",
        len(shelf["items"]) == 1 and "50001" in shelf["items"],
        str(meta),
    )
    check(
        "fetch_remote_shelf 元信息 / 默认上限 3000",
        meta["remote_total"] == 1
        and meta["truncated"] is False
        and meta.get("limit") == 3000
        and shelf.get("limit") == 3000
        and bgm.fetch_limits[-1] == 3000,
        str(meta),
    )
    exact, exact_meta = run(shelf_mod.fetch_remote_shelf(bgm, account, max_items=1))
    check(
        "恰好等于上限（total==1）不误报超过",
        len(exact["items"]) == 1
        and exact_meta["truncated"] is False
        and exact_meta["remote_total"] == 1
        and exact_meta["limit"] == 1,
        str(exact_meta),
    )
    bgm.collections[60001] = bgm._raw(60001, status=1, rate=0)
    limited, limited_meta = run(shelf_mod.fetch_remote_shelf(bgm, account, max_items=1))
    check(
        "远端 total 大于上限才标记 truncated",
        len(limited["items"]) == 1
        and limited_meta["truncated"] is True
        and limited_meta["remote_total"] == 2
        and limited_meta["limit"] == 1
        and limited.get("limit") == 1,
        str(limited_meta),
    )
    del bgm.collections[60001]
    stale = {"version": 1, "items": {"99999": {"subject_id": 99999, "title": "旧缓存幽灵"}}}
    fresh, _meta = run(shelf_mod.fetch_remote_shelf(bgm, account))
    check(
        "全新快照不继承旧缓存",
        "99999" not in fresh["items"] and "50001" in fresh["items"],
        str(stale),
    )

    # 2) 直写：新条目 -> 想看
    e1 = run(shelf_mod.update_remote_collection(bgm, account, bgm._brief(12345), status=1))
    check("新条目直写远端（type=1）", bgm.collections[12345]["type"] == 1 and e1["status"] == 1)
    check("直写返回条目标题", e1["title"] == "命运石之门")
    check("直写调用 post_user_collection", any(call[0] == 12345 for call in bgm.post_calls))
    check("直写不产生本地 dirty 字段", "dirty" not in e1)

    # 3) 修改已有条目状态：保留远端原评分 / 短评 / 进度
    e2 = run(shelf_mod.update_remote_collection(bgm, account, bgm._brief(50001), status=2))
    last = [call for call in bgm.post_calls if call[0] == 50001][-1][1]
    check(
        "改状态保留原评分/短评",
        last["type"] == 2 and last["rate"] == 7 and last["comment"] == "已在追",
        str(last),
    )
    check(
        "远端改状态生效且读回原字段",
        bgm.collections[50001]["type"] == 2
        and e2["status"] == 2
        and e2["rate"] == 7
        and e2["comment"] == "已在追"
        and e2["ep_status"] == 2,
        str(e2),
    )

    # 4) 评分：保留状态/短评；新条目的评分默认收藏为看过(2)
    e3 = run(
        shelf_mod.update_remote_collection(
            bgm, account, bgm._brief(50001), rate=9, default_status=2
        )
    )
    check(
        "评分直写并保留状态/短评",
        bgm.collections[50001]["rate"] == 9
        and bgm.collections[50001]["type"] == 2
        and e3["comment"] == "已在追",
    )
    e5 = run(
        shelf_mod.update_remote_collection(
            bgm, account, bgm._brief(60001), rate=8, default_status=2
        )
    )
    check(
        "新评分条目默认看过",
        bgm.collections[60001]["type"] == 2
        and bgm.collections[60001]["rate"] == 8
        and e5["status"] == 2,
    )

    # 5) 短评：保留评分/状态
    e4 = run(
        shelf_mod.update_remote_collection(
            bgm, account, bgm._brief(50001), comment="二刷", default_status=2
        )
    )
    check(
        "短评直写并保留评分",
        bgm.collections[50001]["comment"] == "二刷"
        and bgm.collections[50001]["rate"] == 9
        and e4["rate"] == 9,
    )

    # 6) 进度：先读远端，设 ep_status，动画/三次元再写章节收藏；原本「想看」自动变「在看」
    e6 = run(
        shelf_mod.update_remote_collection(
            bgm,
            account,
            bgm._brief(12345),
            ep_status=2,
            default_status=3,
            auto_doing=True,
            push_episodes=True,
        )
    )
    check(
        "进度写入远端并转在看",
        bgm.collections[12345]["type"] == 3
        and bgm.collections[12345]["ep_status"] == 2
        and e6["status"] == 3,
    )
    patch_types = [call[2] for call in bgm.patch_calls if call[0] == 12345]
    check("剧集进度两次 PATCH", patch_types == [2, 0], str(patch_types))
    watched_ids = [call[1] for call in bgm.patch_calls if call[0] == 12345 and call[2] == 2][0]
    check(
        "前两集标记看过",
        len(watched_ids) == 2 and watched_ids == [1234501, 1234502],
        str(watched_ids),
    )

    # 7) 书籍：ep_status 走收藏 payload，不调用章节接口
    book_subject = {
        "id": 60002,
        "name": "Book B",
        "name_cn": "测试书",
        "type": "书籍",
        "eps_count": 0,
        "image": "https://example.invalid/60002.jpg",
    }
    before_patch = len(bgm.patch_calls)
    e7 = run(
        shelf_mod.update_remote_collection(
            bgm,
            account,
            book_subject,
            ep_status=5,
            default_status=3,
            auto_doing=True,
            push_episodes=False,
        )
    )
    book_post = [call for call in bgm.post_calls if call[0] == 60002][-1][1]
    check("书籍进度写入 payload", book_post.get("ep_status") == 5 and "ep_status" in book_post)
    check("书籍不走章节 PATCH", len(bgm.patch_calls) == before_patch)
    check("书籍进度条目", e7["ep_status"] == 5 and e7["status"] == 3)

    # 8) 写入失败：抛出错误，不伪造远端/本地状态
    bgm.fail_writes = True
    failed = False
    try:
        run(shelf_mod.update_remote_collection(bgm, account, bgm._brief(60003), status=5))
    except Exception:  # noqa: BLE001
        failed = True
    bgm.fail_writes = False
    check("写入失败会抛出（不假装成功）", failed and 60003 not in bgm.collections)

    # 9) 远端删除 → 下次拉取即消失；远端新增 → 立即可见
    del bgm.collections[60001]
    bgm.collections[60004] = bgm._raw(60004, status=1, rate=0)
    shelf2, meta2 = run(shelf_mod.fetch_remote_shelf(bgm, account))
    check("远端删除后不再出现", "60001" not in shelf2["items"])
    check("远端新增可拉取", "60004" in shelf2["items"] and shelf2["items"]["60004"]["status"] == 1)
    check("远端总数与快照一致", meta2["remote_total"] == len(shelf2["items"]), str(meta2))

    stats = shelf_mod.shelf_stats(shelf2)
    check("统计总数", stats["total"] == len(shelf2["items"]) and stats["total"] >= 4)
    check("统计平均分", stats["rated_count"] == 1 and stats["avg_score"] == 9.0, str(stats))
    text = shelf_mod.format_shelf_stats(stats, nickname="测试员")
    check("统计文本", "测试员" in text and "在看" in text)
    listing = shelf_mod.format_shelf_text(
        shelf_mod.sorted_shelf_entries(shelf2), status_label="全部"
    )
    check(
        "书架文本含标题",
        "追番动画" in listing and "待同步" not in listing and "dirty" not in listing,
    )


def test_real_api_shapes() -> None:
    print("\n[2c] 真实 Bangumi v0 原始结构回归（type=int / rating=dict / tags=list / eps）")
    shelf_mod = importlib.import_module(f"{PACKAGE}.core.shelf")
    bgm_mod = importlib.import_module(f"{PACKAGE}.core.bangumi")
    http_mod = importlib.import_module(f"{PACKAGE}.core.http")

    raw_anime = {
        "id": 12345,
        "type": 2,
        "name": "STEINS;GATE",
        "name_cn": "命运石之门",
        "summary": "<p>测试简介 &amp; 更多</p>",
        "date": "2011-04-06",
        "platform": "TV",
        "eps": 3,
        "total_episodes": 3,
        "images": {
            "large": "https://example.invalid/l.jpg",
            "common": "https://example.invalid/c.jpg",
            "medium": "https://example.invalid/m.jpg",
        },
        "rating": {"rank": 8, "total": 1000, "score": 8.8, "count": {"10": 5}},
        "tags": [{"name": "科幻", "count": 10}, {"name": "剧情", "count": 5}],
        "meta_tags": ["日本", "TV"],
    }
    raw_book = {
        "id": 60002,
        "type": 1,
        "name": "Book B",
        "name_cn": "测试书",
        "summary": "<p>书</p>",
        "date": "2020-01-01",
        "platform": "小说",
        "eps": 0,
        "images": {"common": "https://example.invalid/book.jpg"},
        "rating": {"rank": 100, "total": 20, "score": 7.5, "count": {}},
        "tags": [{"name": "小说", "count": 3}],
        "meta_tags": ["日本"],
    }

    # 1) 类型解析：真实 int、字符串数字、中文/英文名都支持
    for value, expected in [
        (1, 1),
        (2, 2),
        (3, 3),
        (4, 4),
        (5, 5),
        (6, 6),
        ("2", 2),
        ("动画", 2),
        ("书籍", 1),
        ("anime", 2),
        (True, 0),
        ("999", 0),
        (None, 0),
    ]:
        check(
            f"parse_subject_type({value!r}) == {expected}",
            shelf_mod.parse_subject_type(value) == expected,
            str(shelf_mod.parse_subject_type(value)),
        )

    # 2) 原始 subject → entry_from_subject：不再产生 subject_type=0 / 荒谬 score
    entry = shelf_mod.entry_from_subject(raw_anime)
    check(
        "原始 subject 的 int type 正确进入条目",
        entry["subject_type"] == 2 and entry["title"] == "命运石之门" and entry["eps"] == 3,
        str({k: entry[k] for k in ("subject_type", "title", "eps", "score")}),
    )
    check(
        "原始 subject 的 rating dict 正确解析评分",
        entry["score"] == 8.8 and entry["image"].endswith("/c.jpg"),
        str((entry["score"], entry["image"])),
    )
    book_entry = shelf_mod.entry_from_subject(raw_book)
    check(
        "原始 subject 书籍类型正确", book_entry["subject_type"] == 1 and book_entry["score"] == 7.5
    )

    # 3) 客户端 brief 归一化：type 中文、rating/rank/tags 文本、eps_count、url
    real_client = bgm_mod.BangumiClient(http_mod.HttpClient(cache_ttl=0), summary_max_chars=300)
    brief = real_client.brief_subject(raw_anime, full=True)
    check(
        "brief_subject 归一化 type/rating/rank/tags/eps",
        brief["type"] == "动画"
        and "8.8" in brief["rating"]
        and "排名" in brief["rank"]
        and "科幻" in brief["tags"]
        and brief["eps_count"] == 3
        and brief["url"].endswith("/subject/12345"),
        str(brief)[:260],
    )
    check(
        "brief_subject 保留摘要并去 HTML",
        "测试简介" in brief["summary"] and "<p>" not in brief["summary"],
    )

    # 4) _resolve_bangumi_target 合并 brief；/对比 用上真实格式字段
    main_mod = importlib.import_module(f"{PACKAGE}.main")

    class RealShapeBgm(FakeBgm):
        async def get_subject(self, subject_id):
            sid = int(subject_id)
            if sid == 12345:
                return copy.deepcopy(raw_anime)
            if sid == 60002:
                return copy.deepcopy(raw_book)
            raise HttpError("HTTP 404", status=404)

        def brief_subject(self, subject, **kwargs):
            return real_client.brief_subject(subject, **kwargs)

    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    bgm = RealShapeBgm()
    plugin.bangumi = bgm
    plugin.anilist = FakeAniList()
    plugin.tracemoe = FakeTrace()
    ev0 = VEvent(private=True, sender="shape")
    subject, pending, error = run(plugin._resolve_bangumi_target(ev0, "12345"))
    check(
        "_resolve_bangumi_target 输出归一化 brief",
        subject is not None
        and subject.get("type") == "动画"
        and subject.get("eps_count") == 3
        and isinstance(subject.get("rating"), str)
        and isinstance(subject.get("tags"), str)
        and isinstance(subject.get("rank"), str)
        and subject.get("url", "").endswith("/subject/12345"),
        str({k: subject.get(k) for k in ("type", "eps_count", "rating", "tags", "rank", "url")})
        if subject
        else error,
    )

    ev_cmp = VEvent(private=True, sender="shape")
    run(_collect(plugin.cmd_compare(ev_cmp, "12345")))
    cmp_text = "\n".join(ev_cmp.outputs)
    # 只检查 fallback 文本（render 不可用时）或渲染调用前的文本；此处 renderer.render 无浏览器返回 None
    check(
        "真实结构 /对比 正确显示类型/年份/集数/排名/标签",
        "动画 ｜ 2011" in cmp_text
        and "3 集" in cmp_text
        and "8.8" in cmp_text
        and "排名 #8" in cmp_text
        and "科幻" in cmp_text
        and "剧情" in cmp_text,
        cmp_text[:360],
    )

    # 5) /进度：真实 raw subject（int type）不再被误判为「不支持进度」
    run(
        plugin.userdata.save_account(
            "aiocqhttp:shape",
            {
                "access_token": "valid-token",
                "username": "tester",
                "nickname": "测试员",
                "user_id": 200,
            },
        )
    )
    ev_prog = VEvent(private=True, sender="shape")
    run(_collect(plugin.cmd_progress(ev_prog, "12345 2")))
    prog_text = "\n".join(ev_prog.outputs)
    check(
        "真实结构动画进度可写入",
        "进度更新为 2/3 集" in prog_text and "不支持进度" not in prog_text,
        prog_text[:240],
    )
    check(
        "真实结构动画进度：status=在看 + 剧集 PATCH",
        any(call[0] == 12345 for call in bgm.patch_calls)
        and bgm.collections.get(12345, {}).get("type") == 3,
        str(bgm.patch_calls),
    )

    ev_book = VEvent(private=True, sender="shape")
    run(_collect(plugin.cmd_progress(ev_book, "60002 5")))
    book_text = "\n".join(ev_book.outputs)
    book_posts = [call for call in bgm.post_calls if call[0] == 60002]
    check(
        "真实结构书籍进度写入 ep_status（不误判类型）",
        "进度更新为 5 集" in book_text
        and "不支持进度" not in book_text
        and bool(book_posts)
        and book_posts[-1][1].get("ep_status") == 5,
        f"{book_text[:120]} | {book_posts[-1][1] if book_posts else None}",
    )
    check("书籍进度不走动画章节 PATCH", not any(call[0] == 60002 for call in bgm.patch_calls))


def test_concurrency_safety() -> None:
    print("\n[2d] 并发安全：登出/在途刷新竞态、并发评分/短评读改写")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    bgm = FakeBgm()
    plugin.bangumi = bgm
    account = {
        "access_token": "valid-token",
        "username": "tester",
        "nickname": "测试员",
        "user_id": 200,
        "last_sync_at": 0,
    }
    run(plugin.userdata.save_account("aiocqhttp:u1", account))

    original_fetch = bgm.fetch_all_user_collections_with_total

    async def slow_fetch(*args, **kwargs):
        await asyncio.sleep(0.08)
        return await original_fetch(*args, **kwargs)

    bgm.fetch_all_user_collections_with_total = slow_fetch

    async def logout_during_refresh():
        acct = await plugin.userdata.get_account("aiocqhttp:u1")
        task_refresh = asyncio.create_task(plugin._refresh_remote_shelf("aiocqhttp:u1", acct))
        await asyncio.sleep(0.01)
        ev = VEvent(private=True, sender="u1")
        task_logout = asyncio.create_task(_collect(plugin.cmd_logout(ev)))
        return await asyncio.gather(task_refresh, task_logout, return_exceptions=True)

    results = run(logout_during_refresh())
    account_after = run(plugin.userdata.get_account("aiocqhttp:u1"))
    shelf_after = run(plugin.userdata.get_shelf("aiocqhttp:u1"))
    check(
        "登出与在途全量刷新并发后账号不会复活",
        account_after is None and not (shelf_after.get("items") or {}),
        f"account={account_after!r} shelf={len(shelf_after.get('items') or {})}",
    )
    check(
        "并发刷新/登出无未处理异常",
        not any(isinstance(item, Exception) for item in results),
        str([type(item).__name__ for item in results]),
    )

    # 账号已登出后，用旧账号快照发起刷新必须被拒绝且不能写回
    stale_acct = dict(account)
    rejected = False
    try:
        run(plugin._refresh_remote_shelf("aiocqhttp:u1", stale_acct))
    except RuntimeError as exc:
        rejected = "登录状态已变更" in str(exc)
    check(
        "过期账号快照刷新被拒绝（不复活账号/缓存）",
        rejected
        and run(plugin.userdata.get_account("aiocqhttp:u1")) is None
        and not (run(plugin.userdata.get_shelf("aiocqhttp:u1")).get("items") or {}),
    )
    bgm.fetch_all_user_collections_with_total = original_fetch

    # 并发 /评分 与 /短评：远端读取/写回产生真实交错时，按用户锁保证不丢字段
    class YieldBgm(FakeBgm):
        async def get_user_collection(self, username, subject_id, access_token):
            await asyncio.sleep(0.02)
            return await super().get_user_collection(username, subject_id, access_token)

        async def post_user_collection(self, subject_id, payload, access_token):
            await asyncio.sleep(0.02)
            return await super().post_user_collection(subject_id, payload, access_token)

    bgm2 = YieldBgm()
    plugin.bangumi = bgm2
    run(plugin.userdata.save_account("aiocqhttp:u1", dict(account)))

    async def concurrent_rate_comment():
        ev_rate = VEvent(private=True, sender="u1")
        ev_comment = VEvent(private=True, sender="u1")
        await asyncio.gather(
            _collect(plugin.cmd_rate(ev_rate, "12345 9")),
            _collect(plugin.cmd_comment(ev_comment, "12345 并发短评")),
        )
        return ev_rate, ev_comment

    ev_rate, ev_comment = run(concurrent_rate_comment())
    final = bgm2.collections.get(12345) or {}
    check(
        "并发 /评分 + /短评 两处修改都保留（无 lost update）",
        final.get("rate") == 9 and final.get("comment") == "并发短评" and final.get("type") == 2,
        str({k: final.get(k) for k in ("type", "rate", "comment")}),
    )
    check(
        "并发写指令均返回成功",
        any("9/10" in m for m in ev_rate.outputs)
        and any("保存短评" in m for m in ev_comment.outputs),
        f"{ev_rate.outputs} | {ev_comment.outputs}",
    )

    # 清理：避免影响后续测试的 user_key（本函数使用独立 plugin 实例，无全局状态）
    run(plugin.userdata.clear_account("aiocqhttp:u1"))


def test_group_privacy() -> None:
    print("\n[2e] 群聊隐私：私密收藏默认隐藏、写操作保留 private 标记")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    bgm = FakeBgm()
    plugin.bangumi = bgm
    run(
        plugin.userdata.save_account(
            "aiocqhttp:u1",
            {
                "access_token": "valid-token",
                "username": "tester",
                "nickname": "测试员",
                "user_id": 200,
            },
        )
    )
    bgm.collections[50001] = bgm._raw(50001, status=3)
    bgm.collections[60001] = bgm._raw(60001, status=3, private=True)

    async def _no_render(*args, **kwargs):
        return None

    async def _no_uri(*args, **kwargs):
        return ""

    plugin.renderer.render = _no_render
    plugin.renderer.image_uri = _no_uri

    group_shelf_ev = VEvent(private=False, sender="u1", group="g1")
    run(_collect(plugin.cmd_shelf(group_shelf_ev, "")))
    group_shelf_text = "\n".join(group_shelf_ev.outputs)
    check(
        "群聊 /书架 隐藏私密收藏并提示",
        "追番动画" in group_shelf_text
        and "作品甲" not in group_shelf_text
        and "群聊已隐藏 1 条私密收藏" in group_shelf_text,
        group_shelf_text[:300],
    )
    private_shelf_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_shelf(private_shelf_ev, "")))
    private_shelf_text = "\n".join(private_shelf_ev.outputs)
    check(
        "私聊 /书架 正常显示私密收藏",
        "作品甲" in private_shelf_text and "群聊已隐藏" not in private_shelf_text,
        private_shelf_text[:260],
    )

    group_stats_ev = VEvent(private=False, sender="u1", group="g1")
    run(_collect(plugin.cmd_stats(group_stats_ev)))
    group_stats_text = "\n".join(group_stats_ev.outputs)
    check(
        "群聊 /我的 统计排除私密并提示",
        "收藏总数 1" in group_stats_text and "群聊已隐藏 1 条私密收藏" in group_stats_text,
        group_stats_text[:360],
    )
    private_stats_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_stats(private_stats_ev)))
    private_stats_text = "\n".join(private_stats_ev.outputs)
    check(
        "私聊 /我的 包含全部收藏",
        "收藏总数 2" in private_stats_text and "群聊已隐藏" not in private_stats_text,
        private_stats_text[:260],
    )

    group_account_ev = VEvent(private=False, sender="u1", group="g1")
    run(_collect(plugin.cmd_account(group_account_ev)))
    group_account_text = "\n".join(group_account_ev.outputs)
    check(
        "群聊 /账号 不展示书架数量",
        "群聊中不展示书架数量" in group_account_text and "书架：" not in group_account_text,
        group_account_text[:260],
    )
    private_account_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_account(private_account_ev)))
    private_account_text = "\n".join(private_account_ev.outputs)
    check(
        "私聊 /账号 正常展示书架",
        "书架：2 部" in private_account_text,
        private_account_text[:260],
    )

    rate_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_rate(rate_ev, "60001 9")))
    check(
        "对私密收藏评分后 private 标记仍为 True（payload 保留）",
        bgm.collections[60001].get("private") is True
        and any(call[0] == 60001 and call[1].get("private") is True for call in bgm.post_calls),
        str({k: bgm.collections[60001].get(k) for k in ("private", "rate")}),
    )


def test_safe_int_parsing() -> None:
    print("\n[2f] 安全数字解析：Unicode 上标/圈号不再触发 int() ValueError")
    utils_mod = importlib.import_module(f"{PACKAGE}.core.utils")
    quiz_mod = importlib.import_module(f"{PACKAGE}.core.quiz")
    shelf_mod = importlib.import_module(f"{PACKAGE}.core.shelf")
    bgm_mod = importlib.import_module(f"{PACKAGE}.core.bangumi")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    check(
        "parse_ascii_int 只接受 ASCII 十进制",
        utils_mod.parse_ascii_int("²") is None
        and utils_mod.parse_ascii_int("①") is None
        and utils_mod.parse_ascii_int("１２") is None
        and utils_mod.parse_ascii_int(" 42 ") == 42
        and utils_mod.parse_ascii_int("-3") == -3
        and utils_mod.parse_ascii_int("+5") == 5
        and utils_mod.parse_ascii_int("abc", 7) == 7,
    )
    check(
        "各解析器面对 ²/① 不再抛异常",
        quiz_mod.parse_choice("²") is None
        and shelf_mod.parse_status("²") is None
        and shelf_mod.parse_subject_type("²") == 0
        and bgm_mod.resolve_subject_type("²") is None
        and bgm_mod.resolve_weekday("²") is None,
    )
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    check("commands._parse_int('²') == 0", plugin._parse_int("²") == 0)
    ev_select = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_select(ev_select, "²")))
    check("cmd_select 收到 ² 给可读提示", bool(ev_select.outputs), str(ev_select.outputs)[:120])

    plugin.bangumi = FakeBgm()
    ev_rate = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_rate(ev_rate, "²")))
    check(
        "cmd_rate 收到 ² 给用法提示",
        "用法" in "\n".join(ev_rate.outputs),
        str(ev_rate.outputs)[:160],
    )

    run(
        plugin.userdata.save_account(
            "aiocqhttp:u1",
            {
                "access_token": "valid-token",
                "username": "tester",
                "nickname": "测试员",
                "user_id": 200,
            },
        )
    )
    ev_progress = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_progress(ev_progress, "12345 ²")))
    check(
        "cmd_progress 收到 ² 给用法提示",
        "用法" in "\n".join(ev_progress.outputs),
        str(ev_progress.outputs)[:160],
    )


def test_subscription_scope_unification() -> None:
    print("\n[2g] 订阅 scope 统一：平台实例 id / unique_session / 旧记录迁移合并")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    digest_mod = importlib.import_module(f"{PACKAGE}.core.digest")
    console_mod = importlib.import_module(f"{PACKAGE}.core.console")
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    ctx = plugin.context
    store = digest_mod.SubscriptionStore(ctx.storage)

    class DefaultPlatformEvent(VEvent):
        def get_platform_name(self):
            return "aiocqhttp"

        def get_platform_id(self):
            return "default"

    group_ev = DefaultPlatformEvent(
        private=False, sender="u1", group="987654321", umo="default:GroupMessage:987654321"
    )
    check(
        "群聊 scope 使用平台实例 id（与 UMO 第一段一致）",
        plugin._scope(group_ev) == "group:default:987654321",
        plugin._scope(group_ev),
    )
    unique_ev = DefaultPlatformEvent(
        private=False,
        sender="u1",
        group="987654321",
        umo="default:GroupMessage:123456789_987654321",
    )
    check(
        "unique_session 下命令 scope 仍为真实群号",
        plugin._scope(unique_ev) == "group:default:987654321",
        plugin._scope(unique_ev),
    )
    check(
        "由隔离群 UMO 推导 scope 与命令一致",
        console_mod.derive_scope_from_session("default:GroupMessage:123456789_987654321")
        == "group:default:987654321",
    )
    check(
        "lark % 隔离会话 / slack _ 隔离会话归一",
        console_mod.derive_scope_from_session("lark:GroupMessage:123%oc_abc") == "group:lark:oc_abc"
        and console_mod.derive_scope_from_session("slack:GroupMessage:U123_C456")
        == "group:slack:C456",
    )
    check(
        "非法会话标识被拒绝（非 Message 类型）",
        not digest_mod.is_valid_session_umo("aiocqhttp:BadType:123")
        and not digest_mod.is_valid_session_umo("no-colon"),
    )

    # 旧命令记录（平台类型 scope）与 WebUI 记录（平台 id scope）迁移合并：以后一次操作（09:00 关闭）为准
    run(
        store.save(
            "group:aiocqhttp:987654321",
            {
                "session": "default:GroupMessage:987654321",
                "time": "08:30",
                "enabled": True,
                "last_date": "2026-12-24",
                "owner": "aiocqhttp:u1",
                "updated_at": 100,
            },
        )
    )
    run(
        store.save(
            "group:default:987654321",
            {
                "session": "default:GroupMessage:987654321",
                "time": "09:00",
                "enabled": False,
                "last_date": "",
                "owner": "default:u1",
                "updated_at": 200,
            },
        )
    )
    changed = run(digest_mod.migrate_subscription_scopes(store))
    after_migrate = run(store.list_all(include_disabled=True))
    check(
        "旧 scope 迁移并与 WebUI 记录合并（保留最新关闭/时间）",
        changed >= 2
        and len(after_migrate) == 1
        and after_migrate[0][0] == "group:default:987654321"
        and after_migrate[0][1].get("enabled") is False
        and after_migrate[0][1].get("time") == "09:00"
        and after_migrate[0][1].get("last_date") == "2026-12-24",
        str(after_migrate)[:300],
    )

    # 命令 /订阅 开启、关闭 命中同一条记录，不再重复/关不掉
    enable_ev = DefaultPlatformEvent(
        private=False,
        sender="u1",
        group="987654321",
        umo="default:GroupMessage:123456789_987654321",
    )
    run(_collect(plugin.cmd_subscribe(enable_ev, "开启 09:15")))
    records_after_enable = run(store.list_all(include_disabled=True))
    check(
        "命令 /订阅 开启命中 WebUI 记录（不重复、更新为 09:15）",
        len(records_after_enable) == 1
        and records_after_enable[0][0] == "group:default:987654321"
        and records_after_enable[0][1].get("enabled") is True
        and records_after_enable[0][1].get("time") == "09:15",
        str(records_after_enable)[:300],
    )
    close_ev = DefaultPlatformEvent(
        private=False, sender="u1", group="987654321", umo="default:GroupMessage:987654321"
    )
    run(_collect(plugin.cmd_subscribe(close_ev, "关闭")))
    records_after_close = run(store.list_all(include_disabled=True))
    check(
        "命令 /订阅 关闭真正关闭 WebUI 创建的记录",
        len(records_after_close) == 1 and records_after_close[0][1].get("enabled") is False,
        str(records_after_close)[:300],
    )

    # 反向：旧命令记录更新更晚（开启）→ 以开启为准
    run(
        store.save(
            "group:aiocqhttp:111",
            {
                "session": "default:GroupMessage:111",
                "time": "07:00",
                "enabled": True,
                "last_date": "",
                "updated_at": 300,
            },
        )
    )
    run(
        store.save(
            "group:default:111",
            {
                "session": "default:GroupMessage:111",
                "time": "08:00",
                "enabled": False,
                "last_date": "",
                "updated_at": 200,
            },
        )
    )
    run(digest_mod.migrate_subscription_scopes(store))
    rec111 = run(store.get("group:default:111"))
    check(
        "反向合并：较新的命令记录（开启/07:00）胜出",
        rec111 is not None and rec111.get("enabled") is True and rec111.get("time") == "07:00",
        str(rec111),
    )

    # WebUI 新增/保存不能信任任意 scope；按 session（含隔离后缀）推导 canonical
    saved = run(
        console_mod.save_subscription(
            plugin,
            {
                "session": "default:GroupMessage:555_222",
                "scope": "group:evil:999",
                "time": "10:00",
                "enabled": True,
            },
        )
    )
    check(
        "WebUI 保存忽略任意 scope，按隔离 UMO 推导规范 scope",
        saved.get("subscription", {}).get("scope") == "group:default:222"
        and run(store.get("group:evil:999")) is None,
        str(saved)[:260],
    )
    try:
        run(console_mod.save_subscription(plugin, {"session": "bad:NotMessage:1", "time": "08:00"}))
        check("WebUI 拒绝非法 UMO", False, "no error")
    except ValueError as exc:
        check("WebUI 拒绝非法 UMO", "unified_msg_origin" in str(exc), str(exc))

    listed = run(console_mod.list_subscriptions(plugin))
    check(
        "WebUI 列表只看到 canonical 记录（无重复）",
        all(not row["scope"].startswith("group:aiocqhttp:") for row in listed["subscriptions"])
        and listed["total"] == len(run(store.list_all(include_disabled=True))),
        str([row["scope"] for row in listed["subscriptions"]]),
    )


def test_storage_failure_semantics() -> None:
    print("\n[2h] 存储失败语义：登出/登录/绑定不假成功；KV 索引失败不丢旧键")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    console_mod = importlib.import_module(f"{PACKAGE}.core.console")
    storage_mod = importlib.import_module(f"{PACKAGE}.core.storage")

    class FailingStorage:
        def __init__(self, base):
            self.base = base
            self.fail_delete = False
            self.fail_set_prefixes: tuple[str, ...] = ()

        async def get(self, key, default=None):
            return await self.base.get(key, default)

        async def set(self, key, value):
            if any(str(key).startswith(prefix) for prefix in self.fail_set_prefixes):
                raise RuntimeError("模拟存储写入失败")
            return await self.base.set(key, value)

        async def delete(self, key):
            if self.fail_delete:
                raise RuntimeError("模拟存储删除失败")
            return await self.base.delete(key)

        async def keys(self):
            return await self.base.keys()

    # A) 命令 /冻鳗 登出：删除失败必须报失败，令牌不能仍被当作已退出
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    plugin.bangumi = FakeBgm()
    key = "aiocqhttp:u1"
    run(
        plugin.userdata.save_account(
            key,
            {
                "access_token": "valid-token",
                "username": "tester",
                "nickname": "测试员",
                "user_id": 200,
            },
        )
    )
    base = plugin.userdata.storage
    failing = FailingStorage(base)
    failing.fail_delete = True
    plugin.userdata.storage = failing
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_logout(ev)))
    logout_text = "\n".join(ev.outputs)
    check(
        "命令登出删除失败不假成功（账号/令牌仍在）",
        "已退出" not in logout_text
        and "失败" in logout_text
        and run(plugin.userdata.get_account(key)) is not None,
        logout_text[:240],
    )
    plugin.userdata.storage = base

    # B) WebUI logout 删除失败抛 ValueError
    failing.fail_delete = True
    plugin.userdata.storage = failing
    failed_msg = ""
    try:
        run(console_mod.logout_account(plugin, key))
    except ValueError as exc:
        failed_msg = str(exc)
    check(
        "WebUI 登出删除失败抛可读错误且账号保留",
        "失败" in failed_msg and run(plugin.userdata.get_account(key)) is not None,
        failed_msg,
    )
    plugin.userdata.storage = base

    # C) 登录 save_account 失败：不回复登录成功、不发起拉取
    plugin2 = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    bgm2 = FakeBgm()
    plugin2.bangumi = bgm2
    base2 = plugin2.userdata.storage
    failing2 = FailingStorage(base2)
    failing2.fail_set_prefixes = ("bangumi:account:v1:",)
    plugin2.userdata.storage = failing2
    login_ev = VEvent(private=True, sender="u2")
    run(_collect(plugin2.cmd_login(login_ev, "valid-token")))
    login_text = "\n".join(login_ev.outputs)
    check(
        "登录保存失败不报成功、不拉取",
        "登录失败" in login_text
        and "已登录 Bangumi" not in login_text
        and run(plugin2.userdata.get_account("aiocqhttp:u2")) is None
        and bgm2.fetch_all_calls == 0,
        login_text[:220],
    )
    plugin2.userdata.storage = base2

    # D) WebUI bind 保存失败抛错
    plugin3 = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    plugin3.bangumi = FakeBgm()
    base3 = plugin3.userdata.storage
    failing3 = FailingStorage(base3)
    failing3.fail_set_prefixes = ("bangumi:account:v1:",)
    plugin3.userdata.storage = failing3
    bind_err = ""
    try:
        run(console_mod.bind_account(plugin3, "aiocqhttp:u3", "valid-token"))
    except ValueError as exc:
        bind_err = str(exc)
    check(
        "WebUI 绑定保存失败不假成功",
        "保存" in bind_err
        and "失败" in bind_err
        and run(plugin3.userdata.get_account("aiocqhttp:u3")) is None,
        bind_err,
    )
    plugin3.userdata.storage = base3

    # E) 清除缓存失败抛错；缓存保留
    plugin4 = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    run(
        plugin4.userdata.save_shelf(
            "aiocqhttp:u4", {"version": 2, "items": {"1": {"subject_id": 1, "title": "x"}}}
        )
    )
    base4 = plugin4.userdata.storage
    failing4 = FailingStorage(base4)
    failing4.fail_delete = True
    plugin4.userdata.storage = failing4
    clear_err = ""
    try:
        run(console_mod.clear_user_shelf(plugin4, "aiocqhttp:u4"))
    except ValueError as exc:
        clear_err = str(exc)
    check(
        "清除缓存失败抛错且缓存保留",
        "失败" in clear_err and len(run(plugin4.userdata.get_shelf("aiocqhttp:u4"))["items"]) == 1,
        clear_err,
    )
    plugin4.userdata.storage = base4

    # F) PluginKVStorage：索引读一次失败不能缓存空集覆盖旧索引
    class FlakyKV:
        def __init__(self):
            self.data = {
                "__acgn_storage_index_v1": ["bangumi:account:v1:old:1", "shelf:v1:old:1"],
                "bangumi:account:v1:old:1": {"access_token": "tok"},
                "shelf:v1:old:1": {"items": {}},
            }
            self.fail_index_read = True
            self.fail_index_write = False

        async def get_kv_data(self, key, default=None):
            if key == "__acgn_storage_index_v1" and self.fail_index_read:
                self.fail_index_read = False
                raise RuntimeError("模拟索引读失败")
            return self.data.get(key, default)

        async def put_kv_data(self, key, value):
            if key == "__acgn_storage_index_v1" and self.fail_index_write:
                raise RuntimeError("模拟索引写失败")
            self.data[key] = value

        async def delete_kv_data(self, key):
            self.data.pop(key, None)

    fake = FlakyKV()
    kv = storage_mod.PluginKVStorage(fake)
    first_failed = False
    try:
        run(kv.set("pref:render_mode:new:1", "纯文本"))
    except RuntimeError:
        first_failed = True
    check(
        "KV 索引读失败：写入报错且不覆盖旧索引",
        first_failed
        and fake.data["__acgn_storage_index_v1"] == ["bangumi:account:v1:old:1", "shelf:v1:old:1"]
        and "pref:render_mode:new:1" not in fake.data,
        str(fake.data["__acgn_storage_index_v1"]),
    )
    run(kv.set("pref:render_mode:new:1", "纯文本"))
    check(
        "KV 索引读恢复后：旧键保留且新键入库",
        set(fake.data["__acgn_storage_index_v1"])
        == {"bangumi:account:v1:old:1", "shelf:v1:old:1", "pref:render_mode:new:1"}
        and sorted(run(kv.keys())) == sorted(fake.data["__acgn_storage_index_v1"]),
        str(fake.data["__acgn_storage_index_v1"]),
    )

    # G) 索引写失败：set 抛错；下次 set 自动补写完整索引（自愈）
    fake2 = FlakyKV()
    fake2.fail_index_read = False
    kv2 = storage_mod.PluginKVStorage(fake2)
    run(kv2.set("pref:a:1", "1"))
    fake2.fail_index_write = True
    index_failed = False
    try:
        run(kv2.set("pref:b:2", "2"))
    except RuntimeError:
        index_failed = True
    check(
        "KV 索引写失败：set 报错而非静默",
        index_failed and fake2.data.get("pref:b:2") == "2",
    )
    fake2.fail_index_write = False
    run(kv2.set("pref:b:2", "2"))
    check(
        "KV 索引写失败后：下一次 set 自愈补写完整索引",
        {"bangumi:account:v1:old:1", "shelf:v1:old:1", "pref:a:1", "pref:b:2"}
        <= set(fake2.data["__acgn_storage_index_v1"]),
        str(fake2.data["__acgn_storage_index_v1"]),
    )


def test_digest_content_failure_and_close_race() -> None:
    print("\n[2i] 日报内容生成失败重试 + 发送窗口内关闭订阅不被旧记录覆盖")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    digest_mod = importlib.import_module(f"{PACKAGE}.core.digest")
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    bgm = FakeBgm()
    plugin.bangumi = bgm
    ctx = plugin.context
    store = digest_mod.SubscriptionStore(ctx.storage)
    scope = "group:aiocqhttp:g1"
    record = {
        "session": "aiocqhttp:GroupMessage:g1",
        "time": "08:30",
        "enabled": True,
        "last_date": "",
        "owner": "aiocqhttp:u1",
        "updated_at": 100,
    }
    run(store.save(scope, record))
    rendered = {"calls": []}

    async def render(kind, card, **kwargs):
        rendered["calls"].append(kind)
        return "E:/fake/digest.jpg"

    async def image_uri(url, **kwargs):
        return "data:image/jpeg;base64,COVER" if url else ""

    plugin.renderer.render = render
    plugin.renderer.image_uri = image_uri
    original_calendar = bgm.get_calendar

    async def boom_calendar(*args, **kwargs):
        raise HttpError("模拟日历超时")

    bgm.get_calendar = boom_calendar
    sent = run(plugin._maybe_send_digests(dt.datetime(2026, 12, 24, 9, 0)))
    rec_failed = run(store.get(scope)) or {}
    check(
        "内容生成失败：不发送、不写 last_date、计一次重试",
        sent == 0
        and len(ctx.sent) == 0
        and rec_failed.get("last_date") == ""
        and rec_failed.get("retry_count") == 1,
        f"sent={sent} sent_ctx={len(ctx.sent)} rec={rec_failed}",
    )
    bgm.get_calendar = original_calendar
    sent_recovered = run(plugin._maybe_send_digests(dt.datetime(2026, 12, 24, 9, 1)))
    rec_ok = run(store.get(scope)) or {}
    check(
        "内容恢复后同日重试成功并写 last_date",
        sent_recovered == 1
        and len(ctx.sent) == 1
        and rec_ok.get("last_date") == "2026-12-24"
        and "retry_count" not in rec_ok,
        f"sent={sent_recovered} rec={rec_ok}",
    )

    # 发送窗口竞态：调度器正在构建内容时用户关闭订阅 → 不应发送/复活 enabled
    record2 = {
        **record,
        "last_date": "",
        "enabled": True,
        "updated_at": 200,
    }
    run(store.save(scope, record2))

    async def slow_calendar(*args, **kwargs):
        await asyncio.sleep(0.08)
        return await original_calendar(*args, **kwargs)

    bgm.get_calendar = slow_calendar

    async def close_during_build():
        ev = VEvent(private=False, sender="u1", group="g1")
        task = asyncio.create_task(plugin._maybe_send_digests(dt.datetime(2026, 12, 25, 9, 0)))
        await asyncio.sleep(0.01)
        await _collect(plugin.cmd_subscribe(ev, "关闭"))
        return await task

    sent_closed = run(close_during_build())
    rec_closed = run(store.get(scope)) or {}
    check(
        "构建期间关闭订阅：调度器重新读取后不发送、不覆盖 enabled=False",
        sent_closed == 0
        and len(ctx.sent) == 1
        and rec_closed.get("enabled") is False
        and rec_closed.get("last_date") == "",
        f"sent={sent_closed} ctx_sent={len(ctx.sent)} rec={rec_closed}",
    )


def test_webapi_lifecycle_guard() -> None:
    print("\n[2j] 停用/重载后的旧 Web API 清理与实例守卫")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    prefix = "/astrbot_plugin_acgn_query/"
    plugin.context.registered_web_apis = [
        (prefix + "status", plugin.web_api_status, ["GET"], "status"),
        (prefix + "accounts", plugin.web_api_accounts, ["GET"], "accounts"),
        ("/other_plugin/x", lambda: None, ["GET"], "other"),
    ]
    before = list(plugin.context.registered_web_apis)
    run(plugin.terminate())
    after = list(plugin.context.registered_web_apis)
    check(
        "terminate 清理本插件 Web API 路由、保留其他插件",
        len(before) == 3
        and len(after) == 1
        and after[0][0] == "/other_plugin/x"
        and plugin._terminated is True,
        str([a[0] for a in after]),
    )
    stale = run(plugin.web_api_status())
    message = stale.get("message") if isinstance(stale, dict) else str(stale)
    check(
        "已 terminate 的旧实例 handler 拒绝继续服务",
        isinstance(stale, dict) and stale.get("status") == "error" and "停用" in str(message),
        str(stale)[:160],
    )


def test_collection_continue_after_select() -> None:
    print("\n[2k] 多候选收藏写指令：/选择 后自动继续 想看/评分/进度，且不误写/不重复")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    selection_mod = importlib.import_module(f"{PACKAGE}.core.selection")
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)

    class MultiBgm(FakeBgm):
        async def search(self, keyword, **kwargs):
            self.search_calls.append(keyword)
            return [
                copy.deepcopy(self._brief(50001)),
                copy.deepcopy(self._brief(60001)),
                copy.deepcopy(self._brief(60002)),
            ]

    bgm = MultiBgm()
    plugin.bangumi = bgm
    run(
        plugin.userdata.save_account(
            "aiocqhttp:u1",
            {
                "access_token": "valid-token",
                "username": "tester",
                "nickname": "测试员",
                "user_id": 200,
            },
        )
    )
    key = "aiocqhttp:u1"

    async def _no_render(*args, **kwargs):
        return None

    async def _no_uri(*args, **kwargs):
        return ""

    plugin.renderer.render = _no_render
    plugin.renderer.image_uri = _no_uri

    # 1) 截图场景：/想看 魂环 多候选 → /选择 2 自动继续写入
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_want(ev, "魂环")))
    ev_text = "\n".join(ev.outputs)
    check(
        "多候选 /想看 不直接写远端，并提示选择后自动继续",
        not bgm.post_calls and "匹配到 3 个条目" in ev_text and "自动继续「想看」" in ev_text,
        ev_text[:320],
    )
    scope = plugin._scope(ev)
    pending = plugin.selection.get_pending(scope)
    check(
        "待续操作已保存并绑定候选 ID（kind=collection/action=status）",
        isinstance(pending, dict)
        and pending.get("action") == "status"
        and pending.get("status") == 1
        and set(pending.get("candidate_ids") or []) == {"50001", "60001", "60002"},
        str(pending),
    )
    # 待续操作随当前候选状态持久化（重载/重启后可继续）
    payload = json.loads(json.dumps(plugin.selection.export_state(scope), ensure_ascii=False))
    restarted = selection_mod.SelectionStore(ttl=900)
    check(
        "待续操作随候选状态导出/恢复",
        restarted.restore_state(scope, payload) is True
        and (restarted.get_pending(scope) or {}).get("action") == "status",
        str(payload.get("pending_action")),
    )

    sel_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_select(sel_ev, "2")))
    sel_text = "\n".join(sel_ev.outputs)
    check(
        "/选择 2 先展示详情，再自动继续上一条想看",
        "已选择 2. 作品甲" in sel_text
        and "将自动继续「想看」" in sel_text
        and "标记为「想看」" in sel_text
        and "已自动继续选择前的操作" in sel_text,
        sel_text[:360],
    )
    check(
        "自动继续写入选中条目（不是第一个候选）：Bangumi 收到 60001 type=1",
        bgm.collections.get(60001, {}).get("type") == 1
        and any(call[0] == 60001 and call[1].get("type") == 1 for call in bgm.post_calls)
        and not any(call[0] == 50001 for call in bgm.post_calls),
        str(bgm.post_calls[-2:]),
    )
    check(
        "自动继续同步本地缓存并消费 pending",
        run(plugin.userdata.get_shelf(key))["items"].get("60001", {}).get("status") == 1
        and plugin.selection.get_pending(scope) is None,
    )
    posts_after_once = len(bgm.post_calls)
    again_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_select(again_ev, "2")))
    check(
        "再次 /选择 2 只查看详情，不重复写 Bangumi",
        len(bgm.post_calls) == posts_after_once
        and "已自动继续选择前的操作" not in "\n".join(again_ev.outputs),
        "\n".join(again_ev.outputs)[:220],
    )

    # 2) /评分 多候选 → 选择 1 自动写入评分（保留已有状态 3）
    ev_rate = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_rate(ev_rate, "魂环 8")))
    check(
        "多候选 /评分 挂起 rate=8",
        (plugin.selection.get_pending(scope) or {}).get("action") == "rate"
        and (plugin.selection.get_pending(scope) or {}).get("rate") == 8,
        str(plugin.selection.get_pending(scope)),
    )
    sel_rate = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_select(sel_rate, "1")))
    rate_text = "\n".join(sel_rate.outputs)
    check(
        "选择后自动继续评分：写入 8/10 并保留原状态",
        "8/10" in rate_text
        and "已自动继续选择前的操作" in rate_text
        and bgm.collections.get(50001, {}).get("rate") == 8
        and bgm.collections.get(50001, {}).get("type") == 3
        and plugin.selection.get_pending(scope) is None,
        f"{rate_text[:220]} | {bgm.collections.get(50001)}",
    )

    # 3) /进度 多候选 → 选择 1 自动写入 2 集并推章节
    ev_prog = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_progress(ev_prog, "魂环 2")))
    check(
        "多候选 /进度 挂起 progress=2",
        (plugin.selection.get_pending(scope) or {}).get("action") == "progress"
        and (plugin.selection.get_pending(scope) or {}).get("progress") == 2,
        str(plugin.selection.get_pending(scope)),
    )
    sel_prog = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_select(sel_prog, "1")))
    prog_text = "\n".join(sel_prog.outputs)
    check(
        "选择后自动继续进度：更新为 2/3 集并写章节",
        "2/3 集" in prog_text
        and "已自动继续选择前的操作" in prog_text
        and run(plugin.userdata.get_shelf(key))["items"].get("50001", {}).get("ep_status") == 2
        and any(call[0] == 50001 for call in bgm.patch_calls),
        prog_text[:260],
    )

    # 4) 新搜索会清除旧 pending：/想看 多候选 → /番组 多候选 → /选择 2 不再写「想看」
    ev_old = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_want(ev_old, "魂环")))
    check("旧待续操作已挂起", plugin.selection.get_pending(scope) is not None)
    ev_search = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_bgm_search(ev_search, "魂环")))
    check(
        "新的 /番组 候选会清除旧待续操作",
        plugin.selection.get_pending(scope) is None,
        str(plugin.selection.get_pending(scope)),
    )
    posts_before_select = len(bgm.post_calls)
    sel_after_search = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_select(sel_after_search, "2")))
    check(
        "新搜索后的 /选择 不执行旧操作",
        len(bgm.post_calls) == posts_before_select
        and "已自动继续选择前的操作" not in "\n".join(sel_after_search.outputs),
        "\n".join(sel_after_search.outputs)[:220],
    )

    # 5) 显式 ID 写指令会清除旧 pending，避免后续选择误触发
    ev_pending2 = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_want(ev_pending2, "魂环")))
    check("显式 ID 前挂起旧操作", plugin.selection.get_pending(scope) is not None)
    ev_direct = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_want(ev_direct, "60002")))
    check(
        "数值 ID 直接写入并清除待续操作",
        plugin.selection.get_pending(scope) is None
        and bgm.collections.get(60002, {}).get("type") == 1,
        str(plugin.selection.get_pending(scope)),
    )
    # 进度超过总集数时，选择后给出可读错误而不是写入
    ev_prog_bad = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_progress(ev_prog_bad, "魂环 99")))
    sel_prog_bad = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_select(sel_prog_bad, "2")))
    check(
        "选择后继续进度仍校验总集数（99 > 12）且不写入",
        "超过了条目总集数" in "\n".join(sel_prog_bad.outputs)
        and run(plugin.userdata.get_shelf(key))["items"].get("60001", {}).get("ep_status", 0) != 99,
        "\n".join(sel_prog_bad.outputs)[:220],
    )

    # 6) 群聊候选是共享的，但待续操作绑定发起人：B 选择不会把 A 的「想看」写到 B 的账号
    run(
        plugin.userdata.save_account(
            "aiocqhttp:u2",
            {
                "access_token": "valid-token",
                "username": "tester2",
                "nickname": "测试员2",
                "user_id": 201,
            },
        )
    )
    group_ev = VEvent(private=False, sender="u1", group="g1")
    run(_collect(plugin.cmd_want(group_ev, "魂环")))
    group_scope = plugin._scope(group_ev)
    group_pending = plugin.selection.get_pending(group_scope)
    check(
        "群聊候选待续操作记录发起人",
        (group_pending or {}).get("owner") == "aiocqhttp:u1",
        str(group_pending),
    )
    posts_before_other = len(bgm.post_calls)
    other_ev = VEvent(private=False, sender="u2", group="g1")
    run(_collect(plugin.cmd_select(other_ev, "2")))
    check(
        "群聊中他人 /选择 只查看详情，不自动写其 Bangumi 账号",
        len(bgm.post_calls) == posts_before_other
        and "已自动继续选择前的操作" not in "\n".join(other_ev.outputs)
        and plugin.selection.get_pending(group_scope) is None,
        "\n".join(other_ev.outputs)[:260],
    )


def test_write_candidate_index_and_cover_defaults() -> None:
    print("\n[2l] 写指令数字目标按候选序号（/想看 2）+ 候选卡全部封面/旧默认迁移")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    bgm_mod = importlib.import_module(f"{PACKAGE}.core.bangumi")
    http_mod = importlib.import_module(f"{PACKAGE}.core.http")

    # 1) 404 错误文案：不再直接抛原始 JSON，给出可操作提示
    err = bgm_mod.BangumiClient._friendly(
        http_mod.HttpError('HTTP 404 ({"title":"Not Found"})', status=404)
    )
    check(
        "404 友好提示不暴露原始 JSON、提示候选序号用法",
        "404" in err and "Not Found" not in err and "/冻鳗 选择 <序号>" in err,
        err,
    )

    class ManyBgm(FakeBgm):
        async def search(self, keyword, **kwargs):
            self.search_calls.append(keyword)
            return [
                copy.deepcopy(self._brief(sid))
                for sid in (50001, 60001, 60002, 60003, 60004, 60005, 12345, 70001)
            ]

    # 2) 封面默认 10：候选卡展示的所有候选都应有封面（旧默认 4 只取前 4 张）
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    bgm = ManyBgm()
    plugin.bangumi = bgm
    run(
        plugin.userdata.save_account(
            "aiocqhttp:u1",
            {
                "access_token": "valid-token",
                "username": "tester",
                "nickname": "测试员",
                "user_id": 200,
            },
        )
    )
    plugin._summary["render_mode"] = "图片卡片"
    cover_uris: list[str] = []

    async def fake_uri(url, **kwargs):
        cover_uris.append(str(url))
        return "data:image/jpeg;base64,COVER" if url else ""

    async def fake_render(*args, **kwargs):
        return None

    plugin.renderer.image_uri = fake_uri
    plugin.renderer.render = fake_render
    check(
        "候选封面默认上限升为 10",
        plugin._summary.get("cover_limit") == 10,
        str(plugin._summary.get("cover_limit")),
    )
    ev_cov = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_want(ev_cov, "魂环")))
    check(
        "候选卡为所有展示候选加载封面（8 条候选 → 8 次封面下载，而非仅 4 次）",
        len(cover_uris) == 8 and all(url.endswith(".jpg") for url in cover_uris),
        str(cover_uris),
    )
    # 候选卡 hint 同时提示 /想看 <序号> 快捷写法
    cov_text = "\n".join(ev_cov.outputs)
    check(
        "候选提示同时给出 /选择 与直接 /想看 <序号>",
        "自动继续「想看」" in cov_text and "/冻鳗 想看 <序号>" in cov_text,
        cov_text[:340],
    )

    # 3) 关键修复：/想看 魂环 → /想看 2（不是 /选择 2）应写入选中的第 2 条，而非 ID 2
    ev_idx = VEvent(private=True, sender="u1")
    posts_before = len(bgm.post_calls)
    run(_collect(plugin.cmd_want(ev_idx, "2")))
    idx_text = "\n".join(ev_idx.outputs)
    check(
        "/想看 2 按候选序号选中第 2 条并写入（不请求 collection/2）",
        "已将《作品甲》标记为「想看」并写入 Bangumi" in idx_text
        and bgm.collections.get(60001, {}).get("type") == 1
        and any(
            call[0] == 60001 and call[1].get("type") == 1 for call in bgm.post_calls[posts_before:]
        )
        and not any(call[0] == 2 for call in bgm.post_calls)
        and plugin.selection.get_pending(plugin._scope(ev_idx)) is None,
        f"{idx_text[:240]} | posts={[c[0] for c in bgm.post_calls[posts_before:]]}",
    )
    check(
        "候选序号写入后当前选择更新为第 2 条",
        (plugin.selection.get(plugin._scope(ev_idx)).current or None) is not None
        and str(plugin.selection.get(plugin._scope(ev_idx)).current.id) == "60001",
    )

    # 4) /评分 魂环 8 → /评分 2 8 快捷写法
    ev_rate = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_rate(ev_rate, "魂环 8")))
    ev_rate2 = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_rate(ev_rate2, "2 8")))
    rate_text = "\n".join(ev_rate2.outputs)
    check(
        "/评分 2 8 按候选序号写入第 2 条（保留原状态）",
        "8/10" in rate_text
        and "并写入 Bangumi" in rate_text
        and bgm.collections.get(60001, {}).get("rate") == 8
        and bgm.collections.get(60001, {}).get("type") == 1,
        f"{rate_text[:200]} | {bgm.collections.get(60001)}",
    )

    # 5) /进度 魂环 2 → /进度 2 2 快捷写法
    ev_prog = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_progress(ev_prog, "魂环 2")))
    ev_prog2 = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_progress(ev_prog2, "2 2")))
    prog_text = "\n".join(ev_prog2.outputs)
    check(
        "/进度 2 2 按候选序号写入第 2 条并自动转在看",
        "进度更新为 2/12 集" in prog_text
        and bgm.collections.get(60001, {}).get("type") == 3
        and run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]
        .get("60001", {})
        .get("ep_status")
        == 2
        and any(call[0] == 60001 for call in bgm.patch_calls),
        prog_text[:240],
    )

    # 6) 普通 /番组 候选清单（无 pending）后直接 /想看 2 也按候选序号
    plugin2 = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    bgm2 = ManyBgm()
    plugin2.bangumi = bgm2
    run(
        plugin2.userdata.save_account(
            "aiocqhttp:u2",
            {
                "access_token": "valid-token",
                "username": "tester2",
                "nickname": "测试员2",
                "user_id": 202,
            },
        )
    )
    plugin2.renderer.image_uri = fake_uri
    plugin2.renderer.render = fake_render
    ev_search = VEvent(private=True, sender="u2")
    run(_collect(plugin2.cmd_bgm_search(ev_search, "魂环")))
    ev_want = VEvent(private=True, sender="u2")
    run(_collect(plugin2.cmd_want(ev_want, "2")))
    check(
        "普通搜索候选后 /想看 2 也按候选序号写入",
        "已将《作品甲》标记为「想看」并写入 Bangumi" in "\n".join(ev_want.outputs)
        and bgm2.collections.get(60001, {}).get("type") == 1
        and not any(call[0] == 2 for call in bgm2.post_calls),
        "\n".join(ev_want.outputs)[:220],
    )

    # 7) 旧默认 search_cover_limit=4 一次性迁移到 10；之后用户手动 4 会被尊重
    class SaveConfig(dict):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.saved = 0

        def save_config(self):
            self.saved += 1

    cfg = SaveConfig(copy.deepcopy(CONFIG))
    cfg["reply"]["search_cover_limit"] = 4
    plugin3 = main_mod.AcgnQueryPlugin(FakeContext(), cfg)
    check("迁移前旧配置 cover_limit=4", plugin3._summary.get("cover_limit") == 4)
    run(plugin3._migrate_legacy_cover_limit())
    marker = run(plugin3.context.storage.get("migration:v1.4.9:cover_limit_10", None))
    check(
        "旧默认 4 自动迁移为 10（保存配置 + 热应用 + 写迁移标记）",
        cfg["reply"]["search_cover_limit"] == 10
        and plugin3._summary.get("cover_limit") == 10
        and cfg.saved >= 1
        and marker is True,
        f"cfg={cfg['reply']['search_cover_limit']} summary={plugin3._summary.get('cover_limit')} saved={cfg.saved} marker={marker}",
    )
    cfg["reply"]["search_cover_limit"] = 4
    plugin3._apply_config()
    run(plugin3._migrate_legacy_cover_limit())
    check(
        "迁移标记生效后尊重用户手动设置 4",
        cfg["reply"]["search_cover_limit"] == 4 and plugin3._summary.get("cover_limit") == 4,
        str(cfg["reply"]["search_cover_limit"]),
    )
    # 新配置（未设置该键）默认 10
    plugin4 = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    check("未显式配置时 cover_limit 默认 10", plugin4._summary.get("cover_limit") == 10)


def test_real_pipeline_multi_yield() -> None:
    print("\n[2m] AstrBot 调度器 stop_event 语义：多 yield / yield 后置写入不被截断")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    digest_mod = importlib.import_module(f"{PACKAGE}.core.digest")

    class MultiBgm(FakeBgm):
        async def search(self, keyword, **kwargs):
            self.search_calls.append(keyword)
            return [
                copy.deepcopy(self._brief(50001)),
                copy.deepcopy(self._brief(60001)),
                copy.deepcopy(self._brief(60002)),
            ]

    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    bgm = MultiBgm()
    plugin.bangumi = bgm
    plugin._summary["render_mode"] = "图片卡片"
    run(
        plugin.userdata.save_account(
            "aiocqhttp:u1",
            {
                "access_token": "valid-token",
                "username": "tester",
                "nickname": "测试员",
                "user_id": 200,
            },
        )
    )

    async def fake_render(kind, card, **kwargs):
        return f"E:/fake/{kind}.jpg"

    async def fake_uri(url, **kwargs):
        return "data:image/jpeg;base64,COVER" if url else ""

    async def fake_pixel_uri(url, **kwargs):
        return "data:image/jpeg;base64,PIXEL" if url else ""

    plugin.renderer.render = fake_render
    plugin.renderer.image_uri = fake_uri
    plugin.renderer.pixelated_uri = fake_pixel_uri

    # 1) 候选卡 + 引导文本 是两个 yield；真实调度器下两者都应送达
    ev = VEvent(private=True, sender="u1")
    run(_collect_pipeline(plugin.cmd_want(ev, "魂环"), ev))
    check(
        "真实调度器：多候选 /想看 的候选图 + 引导文案都送达",
        ev.images == ["E:/fake/options.jpg"]
        and any("自动继续「想看」" in out for out in ev.outputs)
        and any("已列出候选" in out for out in ev.outputs),
        f"images={ev.images} outputs={ev.outputs}",
    )
    check(
        "真实调度器：/想看 多候选仍挂起待续操作",
        (plugin.selection.get_pending(plugin._scope(ev)) or {}).get("action") == "status",
    )

    # 2) /选择 2：先 yield 详情图，再自动写入并 yield 回执——不能因提前 stop_event 截断
    sel = VEvent(private=True, sender="u1")
    run(_collect_pipeline(plugin.cmd_select(sel, "2"), sel))
    check(
        "真实调度器：/选择 2 发送详情图后仍继续写入 Bangumi 并回执",
        sel.images == ["E:/fake/subject.jpg"]
        and bgm.collections.get(60001, {}).get("type") == 1
        and any("已自动继续选择前的操作" in out for out in sel.outputs),
        f"images={sel.images} outputs={sel.outputs} bgm={bgm.collections.get(60001)}",
    )

    # 3) /今日新番：yield 图卡后还需写 last_date（放在 yield 之后）；不能被截断
    scope = plugin._scope(sel)
    store = digest_mod.SubscriptionStore(plugin.context.storage)
    run(
        store.save(
            scope,
            {
                "session": sel.unified_msg_origin,
                "time": "08:30",
                "enabled": True,
                "last_date": "",
                "owner": "aiocqhttp:u1",
                "updated_at": 100,
            },
        )
    )
    before_posts = len(bgm.post_calls)
    today_ev = VEvent(private=True, sender="u1")
    run(_collect_pipeline(plugin.cmd_today(today_ev, ""), today_ev))
    rec = run(store.get(scope)) or {}
    check(
        "真实调度器：/今日新番 发送图卡后仍写入 last_date",
        today_ev.images == ["E:/fake/digest.jpg"]
        and rec.get("last_date") == dt.datetime.now().date().isoformat()
        and len(bgm.post_calls) == before_posts,
        f"images={today_ev.images} last_date={rec.get('last_date')}",
    )

    # 4) 猜番答对：答案文本 + 条目详情图 两个 yield 都应送达
    quiz_ev = VEvent(private=True, sender="u1")
    run(_collect_pipeline(plugin.cmd_quiz(quiz_ev, "开始"), quiz_ev))
    state = plugin._quiz_states.get(plugin._scope(quiz_ev), {})
    current = state.get("current") or {}
    check(
        "真实调度器：猜番开始输出题目图",
        quiz_ev.images and quiz_ev.images[-1] == "E:/fake/quiz.jpg",
        str(quiz_ev.images),
    )
    imgs_before = len(quiz_ev.images)
    answer_letter = "ABCD"[current.get("answer_index", 0)]
    run(_collect_pipeline(plugin.cmd_quiz(quiz_ev, answer_letter), quiz_ev))
    check(
        "真实调度器：猜番答对后答案文字 + 详情图都送达",
        any("答对了" in out for out in quiz_ev.outputs)
        and len(quiz_ev.images) == imgs_before + 1
        and quiz_ev.images[-1] == "E:/fake/subject.jpg",
        f"images={quiz_ev.images} outputs={quiz_ev.outputs[-3:]}",
    )

    # 5) 普通单 yield 命令仍应提前 stop（不回退到 LLM）
    status_ev = VEvent(private=True, sender="u1")
    run(_collect_pipeline(plugin.cmd_status(status_ev), status_ev))
    check(
        "单 yield 命令保持 stop_event 语义",
        status_ev.is_stopped() and bool(status_ev.outputs),
        f"stopped={status_ev.is_stopped()} outputs={len(status_ev.outputs)}",
    )


def test_entity_name_search() -> None:
    print("\n[2n] 人物/角色名称走萌娘百科搜索；数字 ID 与 /作品 保留 Bangumi")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    bgm_mod = importlib.import_module(f"{PACKAGE}.core.bangumi")
    selection_mod = importlib.import_module(f"{PACKAGE}.core.selection")

    check(
        "角色名归一化：牧瀬紅莉栖 == 牧濑红莉栖",
        bgm_mod.normalize_entity_name("牧瀬紅莉栖") == bgm_mod.normalize_entity_name("牧濑红莉栖"),
        bgm_mod.normalize_entity_name("牧瀬紅莉栖"),
    )
    check(
        "名称匹配分：完全相等 3 / 包含 2 / 无关 0",
        bgm_mod.entity_name_score("牧濑红莉栖", "牧濑红莉栖") == 3
        and bgm_mod.entity_name_score("牧濑红莉栖(永远的7日之都)", "牧濑红莉栖") == 2
        and bgm_mod.entity_name_score("牧瀬昴", "牧濑红莉栖") == 0,
    )

    class FakeMoegirl:
        def __init__(self):
            self.search_calls = []
            self.page_calls = []
            self.catalog = {
                "牧濑红莉栖": ["牧濑红莉栖", "牧濑红莉栖(永远的7日之都)"],
                "花泽香菜": ["花泽香菜", "花泽香菜(天气之子)"],
                "牧濑": ["牧濑红莉栖", "牧濑红莉栖(永远的7日之都)"],
                "花泽": ["花泽香菜", "花泽香菜(天气之子)", "花泽类"],
                "命运石": ["命运石之门系列", "命运石之门(游戏)"],
            }

        async def search(self, keyword, *, limit=None):
            self.search_calls.append(keyword)
            titles = self.catalog.get(keyword, [])
            return [
                {
                    "title": title,
                    "description": f"{title} 简介",
                    "url": f"https://zh.moegirl.org.cn/{title}",
                }
                for title in titles[: limit or 5]
            ]

        async def fetch_title_images(self, titles, *, width=400):
            return {}

        async def get_page_resolved(self, title, *, intro_only=False, section=""):
            self.page_calls.append(title)
            return {
                "title": title,
                "pageid": 90001,
                "content": f"萌娘百科正文：{title}。",
                "truncated": False,
                "full_length": 20,
                "sections": ["简介"],
                "matched_section": "",
                "url": f"https://zh.moegirl.org.cn/{title}",
                "note": "",
                "image": "",
            }

        async def get_wiki_facts(self, title):
            return {"本名": "牧濑红莉栖"} if "牧濑红莉栖" in title else {}

        async def suggest_titles(self, title, *, limit=5):
            return []

    class EntityBgm(FakeBgm):
        def __init__(self):
            super().__init__()
            self.characters = {
                12393: {"name": "牧瀬紅莉栖", "gender": "female", "summary": "助手简介"},
                32457: {"name": "牧瀬昴", "gender": "female", "summary": "其他角色"},
                201: {"name": "花澤カナ", "gender": "female", "summary": "角色甲"},
                202: {"name": "花澤環", "gender": "female", "summary": "角色乙"},
            }
            self.persons = {
                4765: {
                    "name": "花澤香菜",
                    "gender": "female",
                    "career": "artist、seiyu",
                    "summary": "声优简介",
                },
                48365: {"name": "花澤友梨", "gender": "female", "career": "", "summary": "人物乙"},
                50703: {
                    "name": "牧瀬初雲",
                    "gender": "male",
                    "career": "artist",
                    "summary": "漫画家",
                },
            }
            self.char_search_calls = []
            self.person_search_calls = []
            self.character_detail_calls = []
            self.person_detail_calls = []
            self.character_works_calls = []
            self.person_works_calls = []
            self.subject_detail_calls = []
            self.fail_search = False

        def _entity(self, kind, eid):
            src = self.characters[eid] if kind == "character" else self.persons[eid]
            return {
                "id": eid,
                "name": src["name"],
                "kind": kind,
                "type_label": "角色" if kind == "character" else "人物",
                "gender": src.get("gender", ""),
                "career": src.get("career", ""),
                "summary": src.get("summary", ""),
                "image": f"https://example.invalid/{kind}-{eid}.jpg",
            }

        async def search(self, keyword, **kwargs):
            self.search_calls.append(keyword)
            if self.fail_search:
                raise RuntimeError("模拟 Bangumi 搜索故障")
            if keyword == "魂环":
                return [
                    {**self._brief(60001), "id": 60001, "name_cn": "作品甲", "name": "Work A"},
                    {**self._brief(60002), "id": 60002, "name_cn": "作品乙", "name": "Work B"},
                ]
            if keyword == "牧濑红莉栖":
                return [
                    {
                        **self._brief(12345),
                        "id": 11136,
                        "name_cn": "牧场物语 矿石镇的伙伴们",
                        "name": "Harvest Moon",
                    },
                    {
                        **self._brief(12345),
                        "id": 18975,
                        "name_cn": "牧场物语",
                        "name": "Harvest Moon 2",
                    },
                ]
            if keyword in ("命运石之门", "命运石", "命运"):
                return [self._brief(12345)]
            return []

        async def get_characters(self, subject_id, *, limit=15):
            return [
                {"name": "冈部伦太郎", "relation": "主角", "actors": ["宫野真守"]},
                {"name": "牧瀬紅莉栖", "relation": "主角", "actors": ["今井麻美"]},
            ]

        async def get_subject_detailed(self, subject_id):
            self.subject_detail_calls.append(int(subject_id))
            return await super().get_subject_detailed(subject_id)

        async def search_characters(self, keyword, *, limit=10):
            self.char_search_calls.append(keyword)
            table = {
                "花澤": [201, 202],
                "牧濑红莉栖": [12393, 32457],
                "牧濑": [12393, 32457],
                "牧瀬紅莉栖": [12393, 32457],
            }
            return [self._entity("character", eid) for eid in table.get(keyword, [])][:limit]

        async def search_persons(self, keyword, *, limit=10):
            self.person_search_calls.append(keyword)
            table = {
                "牧濑红莉栖": [50703],
                "花泽香菜": [4765, 48365],
                "花澤": [4765, 48365],
            }
            return [self._entity("person", eid) for eid in table.get(keyword, [])][:limit]

        async def get_character(self, character_id):
            cid = int(character_id)
            self.character_detail_calls.append(cid)
            src = self.characters[cid]
            return {
                "id": cid,
                "name": src["name"],
                "gender": src["gender"],
                "birthday": "7月25日",
                "summary": src["summary"],
                "url": f"https://bgm.tv/character/{cid}",
            }

        async def get_person(self, person_id):
            pid = int(person_id)
            self.person_detail_calls.append(pid)
            src = self.persons[pid]
            return {
                "id": pid,
                "name": src["name"],
                "gender": src["gender"],
                "birthday": "2月25日",
                "career": src["career"],
                "summary": src["summary"],
                "url": f"https://bgm.tv/person/{pid}",
            }

        async def get_character_subjects(self, character_id, *, limit=20, offset=0):
            self.character_works_calls.append((int(character_id), int(limit)))
            return [
                {"id": 3154, "name": "命运石之门", "type": "游戏", "staff": "主角"},
                {"id": 3155, "name": "命运石之门 0", "type": "游戏", "staff": "配角"},
            ][:limit]

        async def get_person_subjects(self, person_id, *, limit=20, offset=0):
            self.person_works_calls.append((int(person_id), int(limit)))
            return [
                {"id": 3154, "name": "命运石之门", "type": "动画", "staff": "原画"},
                {"id": 50001, "name": "追番动画", "type": "动画", "staff": "配音"},
            ][:limit]

    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    bgm = EntityBgm()
    moe = FakeMoegirl()
    plugin.bangumi = bgm
    plugin.moegirl = moe

    async def _empty_uri(url, **kwargs):
        return ""

    plugin.renderer.image_uri = _empty_uri

    def run_cmd(name, arg=""):
        ev = VEvent(private=True, sender="u1")
        run(_collect(getattr(plugin, name)(ev, arg)))
        return ev, "\n".join(ev.outputs)

    # 1) /人物 角色 <角色名>：只搜萌娘百科，精确标题直接出正文，不调 Bangumi 搜索/角色库
    before_bgm_search = len(bgm.search_calls)
    ev, text = run_cmd("cmd_person", "角色 牧濑红莉栖")
    current = plugin.selection.get(plugin._scope(ev)).current
    check(
        "/人物 角色 牧濑红莉栖 走萌百并直接展示条目正文",
        "牧濑红莉栖" in text
        and "萌娘百科正文：牧濑红莉栖" in text
        and "用法：" not in text
        and len(moe.search_calls) == 1
        and moe.search_calls[-1] == "牧濑红莉栖"
        and "牧濑红莉栖" in moe.page_calls
        and len(bgm.search_calls) == before_bgm_search
        and len(bgm.char_search_calls) == 0
        and len(bgm.person_search_calls) == 0,
        f"{text[:260]} | moe={moe.search_calls} bgm={bgm.search_calls}",
    )
    check(
        "萌百直接展示后当前选择为 moegirl_page",
        current is not None
        and current.kind == selection_mod.KIND_MOEGIRL_PAGE
        and current.title == "牧濑红莉栖",
        str(current),
    )

    # 2) /人物 <人物名>：同样走萌百（花泽香菜 → 萌百正文），不查 Bangumi
    before_bgm_search = len(bgm.search_calls)
    ev, text = run_cmd("cmd_person", "花泽香菜")
    check(
        "/人物 花泽香菜 走萌百并直接展示条目正文",
        "花泽香菜" in text
        and "萌娘百科正文：花泽香菜" in text
        and len(bgm.search_calls) == before_bgm_search
        and len(bgm.person_search_calls) == 0
        and len(bgm.char_search_calls) == 0,
        f"{text[:240]} | moe={moe.page_calls[-1:]}",
    )

    # 3) /人物 牧濑红莉栖（不带“角色”）：也走萌百，不再自动切 Bangumi 角色
    before_bgm_search = len(bgm.search_calls)
    ev, text = run_cmd("cmd_person", "牧濑红莉栖")
    check(
        "/人物 牧濑红莉栖 走萌百，不调 Bangumi 角色/人物搜索",
        "萌娘百科正文：牧濑红莉栖" in text
        and len(bgm.search_calls) == before_bgm_search
        and len(bgm.char_search_calls) == 0
        and len(bgm.person_search_calls) == 0
        and "已切换" not in text,
        text[:240],
    )

    # 4) /角色 <角色名>：无精确作品匹配时改搜萌百（不查 Bangumi 角色/人物库）
    ev, text = run_cmd("cmd_characters", "牧濑红莉栖")
    check(
        "/角色 牧濑红莉栖 改搜萌百并直接出正文",
        "萌娘百科正文：牧濑红莉栖" in text
        and "用法：" not in text
        and "牧场物语" not in text
        and len(bgm.char_search_calls) == 0
        and len(bgm.person_search_calls) == 0
        and 12393 not in bgm.character_detail_calls,
        f"{text[:240]} | moe={moe.search_calls[-3:]}",
    )

    # 5) /角色 <人物名>：同样走萌百
    ev, text = run_cmd("cmd_characters", "花泽香菜")
    check(
        "/角色 花泽香菜 改搜萌百并直接出正文",
        "萌娘百科正文：花泽香菜" in text
        and len(bgm.person_search_calls) == 0
        and len(bgm.char_search_calls) == 0,
        text[:240],
    )

    # 6) 多个萌百结果（非精确标题）→ 萌百候选卡 → /选择 1 展示萌百条目
    ev, text = run_cmd("cmd_person", "角色 花泽")
    state = plugin.selection.get(plugin._scope(ev))
    check(
        "多萌百候选：列表含花泽香菜等且状态为 moegirl_page",
        "花泽香菜" in text
        and "花泽类" in text
        and "匹配到 3 个条目" in text
        and "萌娘百科" in text
        and state is not None
        and [item.kind for item in state.items] == ["moegirl_page"] * 3,
        text[:280],
    )
    ev_sel, sel_text = run_cmd("cmd_select", "1")
    check(
        "萌百候选 /选择 1 展示萌娘百科正文（不是 Bangumi 档案）",
        "萌娘百科正文：花泽香菜" in sel_text
        and 201 not in bgm.character_detail_calls
        and 4765 not in bgm.person_detail_calls,
        sel_text[:240],
    )

    # 7) /角色 <完整作品名> 仍保留 Bangumi 作品角色表；不调萌百/不调角色库
    before_keywords = set(moe.search_calls)
    ev, text = run_cmd("cmd_characters", "命运石之门")
    check(
        "/角色 命运石之门 仍输出 Bangumi 作品角色与声优表",
        "角色列表" in text
        and "牧瀬紅莉栖" in text
        and "CV：今井麻美" in text
        and set(moe.search_calls) == before_keywords
        and "命运石之门" not in moe.search_calls,
        f"{text[:240]} | moe={moe.search_calls[-3:]}",
    )

    # 8) /角色 <作品名简写>：有萌百结果时先给萌百候选；萌百无结果才回退模糊作品
    ev, text = run_cmd("cmd_characters", "命运石")
    check(
        "/角色 命运石 有萌百结果时返回萌百候选",
        "命运石之门系列" in text and "萌娘百科" in text,
        text[:240],
    )
    ev, text = run_cmd("cmd_characters", "命运")
    check(
        "/角色 命运 萌百无结果时回退到 Bangumi 模糊作品候选/角色表",
        "角色列表" in text and "牧瀬紅莉栖" in text,
        text[:240],
    )

    # 9) 数字 ID 仍走 Bangumi：/人物 4765、/人物 角色 12393
    ev, text = run_cmd("cmd_person", "4765")
    check(
        "/人物 4765 数字 ID 仍查 Bangumi 人物",
        "花澤香菜" in text and 4765 in bgm.person_detail_calls and "用法：" not in text,
        text[:220],
    )
    ev, text = run_cmd("cmd_person", "角色 12393")
    check(
        "/人物 角色 12393 数字 ID 仍查 Bangumi 角色",
        "牧瀬紅莉栖" in text and 12393 in bgm.character_detail_calls,
        text[:220],
    )

    # 10) 萌百关闭时按名称查询给出明确提示、不偷偷搜 Bangumi；数字 ID 仍可用
    plugin.moegirl = None
    before_chars = len(bgm.char_search_calls)
    before_persons = len(bgm.person_search_calls)
    before_bgm_search = len(bgm.search_calls)
    ev, text = run_cmd("cmd_person", "角色 牧濑红莉栖")
    check(
        "萌百关闭：/人物 角色 <名称> 提示启用萌百且不搜 Bangumi",
        "萌娘百科查询已在插件配置中关闭" in text
        and len(bgm.char_search_calls) == before_chars
        and len(bgm.person_search_calls) == before_persons
        and len(bgm.search_calls) == before_bgm_search,
        text[:240],
    )
    ev, text = run_cmd("cmd_characters", "牧濑红莉栖")
    check(
        "萌百关闭：/角色 <人名> 不静默、不搜 Bangumi 角色/人物库",
        "萌娘百科查询已在插件配置中关闭" in text
        and "用法：" not in text
        and len(bgm.char_search_calls) == before_chars
        and len(bgm.person_search_calls) == before_persons,
        text[:240],
    )
    ev, text = run_cmd("cmd_person", "角色 12393")
    check("萌百关闭：数字 ID 仍可查 Bangumi", "牧瀬紅莉栖" in text)
    plugin.moegirl = moe

    # 10b) Bangumi 故障/关闭时，按人名查询仍走萌百，不被 Bangumi 阻断
    bgm.fail_search = True
    ev, text = run_cmd("cmd_characters", "牧濑红莉栖")
    check(
        "Bangumi 作品名识别失败时 /角色 <人名> 仍走萌百",
        "萌娘百科正文：牧濑红莉栖" in text and "Bangumi 查询失败" not in text,
        text[:240],
    )
    bgm.fail_search = False
    saved_bgm = plugin.bangumi
    plugin.bangumi = None
    ev, text = run_cmd("cmd_person", "角色 牧濑红莉栖")
    check(
        "Bangumi 关闭时 /人物 角色 <名称> 仍走萌百",
        "萌娘百科正文：牧濑红莉栖" in text,
        text[:240],
    )
    ev, text = run_cmd("cmd_characters", "牧濑红莉栖")
    check(
        "Bangumi 关闭时 /角色 <人名> 仍走萌百",
        "萌娘百科正文：牧濑红莉栖" in text,
        text[:240],
    )
    ev, text = run_cmd("cmd_person", "角色 12393")
    check(
        "Bangumi 关闭时数字 ID 给出明确关闭提示",
        "Bangumi 查询已在插件配置中关闭" in text,
        text[:200],
    )
    ev, text = run_cmd("cmd_characters", "命运石之门")
    check(
        "Bangumi 关闭时 /角色 <作品名> 明确提示无法查作品角色表",
        "萌娘百科没有找到" in text and "Bangumi 查询已关闭" in text,
        text[:260],
    )
    plugin.bangumi = saved_bgm

    # 11) /作品 名称搜索仍走 Bangumi（萌百没有结构化作品表）
    before_chars, before_persons = len(bgm.char_search_calls), len(bgm.person_search_calls)
    ev, text = run_cmd("cmd_works", "角色 牧濑红莉栖 5")
    check(
        "/作品 角色 牧濑红莉栖 5 仍用 Bangumi 名称查询",
        "角色登场作品：牧瀬紅莉栖" in text
        and "命运石之门" in text
        and (12393, 5) in bgm.character_works_calls
        and len(bgm.char_search_calls) > before_chars,
        f"{text[:220]} | calls={bgm.character_works_calls[-2:]}",
    )
    before_chars = len(bgm.char_search_calls)
    ev, text = run_cmd("cmd_works", "角色 花澤")
    state = plugin.selection.get(plugin._scope(ev))
    check(
        "/作品 角色 花澤 多候选仍输出 Bangumi 角色候选卡",
        "花澤カナ" in text
        and "花澤環" in text
        and state is not None
        and [item.kind for item in state.items] == ["bangumi_character"] * 2
        and len(bgm.char_search_calls) > before_chars,
        text[:260],
    )
    ev_sel, sel_text = run_cmd("cmd_select", "1")
    check(
        "/作品 候选 /选择 1 仍展示 Bangumi 角色档案",
        "角色：花澤カナ" in sel_text and 201 in bgm.character_detail_calls,
        sel_text[:220],
    )
    ev, text = run_cmd("cmd_works", "")
    check(
        "选中 Bangumi 角色后 /作品 使用当前选择",
        "角色登场作品：花澤カナ" in text and (201, 20) in bgm.character_works_calls,
        text[:220],
    )
    ev, text = run_cmd("cmd_works", "牧濑红莉栖")
    check(
        "/作品 牧濑红莉栖 自动跨类型到角色登场作品",
        "匹配到 Bangumi 角色" in text and "角色登场作品：牧瀬紅莉栖" in text,
        text[:260],
    )
    ev, text = run_cmd("cmd_works", "花泽香菜 3")
    check(
        "/作品 花泽香菜 3 查询人物参与作品",
        "人物参与作品：花澤香菜" in text and (4765, 3) in bgm.person_works_calls,
        f"{text[:220]} | calls={bgm.person_works_calls[-2:]}",
    )

    # 12) 多候选条目静默修复与无匹配提示
    ev, text = run_cmd("cmd_subject", "魂环")
    state = plugin.selection.get(plugin._scope(ev))
    check(
        "/条目 魂环 多候选正常输出候选卡（不再静默）",
        "匹配到 2 个条目" in text
        and "作品甲" in text
        and "作品乙" in text
        and state is not None
        and len(state.items) == 2,
        repr(text[:240]),
    )
    ev_sel, sel_text = run_cmd("cmd_select", "2")
    check(
        "条目候选 /选择 2 正常出详情",
        "已选择 2. 作品乙" in sel_text and 60002 in bgm.subject_detail_calls,
        sel_text[:220],
    )
    ev, text = run_cmd("cmd_person", "不存在的人")
    check(
        "萌百无匹配名称给出明确提示",
        "萌娘百科没有找到" in text and "标题开头匹配" in text,
        text[:260],
    )


def test_profile_unit() -> None:
    print("\n[2b] Bangumi 个人主页：统计（高分 12 / 最近 10 / 上限 3000）+ 文本 + 卡片数据")
    profile_mod = importlib.import_module(f"{PACKAGE}.core.profile")
    cards_mod = importlib.import_module(f"{PACKAGE}.core.cards")
    profile = {
        "id": 200,
        "username": "tester",
        "nickname": "测试员",
        "avatar": "https://example.invalid/a-m.jpg",
        "avatar_large": "https://example.invalid/a-l.jpg",
        "sign": "看番，然后写代码。",
        "reg_time": "2020-01-02T03:04:05+08:00",
    }
    items = {
        "1": {
            "subject_id": 1,
            "subject_type": 2,
            "title": "命运石之门",
            "image": "https://example.invalid/1.jpg",
            "status": 2,
            "rate": 9,
            "comment": "神作",
            "tags": ["科幻", "神作"],
            "ep_status": 24,
            "remote_updated_at": "2026-12-22T10:00:00+08:00",
        },
        "2": {
            "subject_id": 2,
            "subject_type": 1,
            "title": "测试书",
            "image": "",
            "status": 1,
            "rate": 0,
            "comment": "",
            "tags": ["科幻"],
            "ep_status": 0,
            "remote_updated_at": "2026-12-20T10:00:00+08:00",
        },
        "3": {
            "subject_id": 3,
            "subject_type": 2,
            "title": "在看动画",
            "image": "https://example.invalid/3.jpg",
            "status": 3,
            "rate": 7,
            "comment": "",
            "tags": ["日常"],
            "ep_status": 4,
            "remote_updated_at": "2026-12-23T10:00:00+08:00",
        },
    }
    # 追加 13 条：其中 10 条有评分（8 分）→ 共 12 条已评分，验证高分作品 12 条 / 最近更新 10 条
    for idx in range(4, 17):
        items[str(idx)] = {
            "subject_id": idx,
            "subject_type": 2,
            "title": f"作品{idx:02d}",
            "image": f"https://example.invalid/{idx}.jpg",
            "status": 2,
            "rate": 8 if idx <= 13 else 0,
            "comment": "",
            "tags": ["动画"] if idx == 4 else [],
            "ep_status": 1,
            "remote_updated_at": f"2026-12-{17 - idx:02d}T10:00:00+08:00",
        }
    shelf = {"version": 1, "remote_total": 16, "limit": 3000, "items": items}
    stats = profile_mod.build_profile_stats(profile, shelf, now=1790000000)
    check(
        "资料统计：昵称/用户名/UID",
        stats["nickname"] == "测试员" and stats["username"] == "tester" and stats["user_id"] == 200,
    )
    check(
        "资料统计：头像/签名/注册时间",
        stats["avatar"].endswith("a-l.jpg")
        and "看番" in stats["sign"]
        and stats["reg_time"] == "2020-01-02",
    )
    check(
        "收藏总数/已评分/平均分",
        stats["total"] == 16 and stats["rated_count"] == 12 and stats["avg_score"] == 8.0,
        f"{stats['total']}/{stats['rated_count']}/{stats['avg_score']}",
    )
    check(
        "状态分布",
        stats["by_status"] == {3: 1, 1: 1, 2: 14, 4: 0, 5: 0},
        str(stats["by_status"]),
    )
    check(
        "追番集数（动画/三次元 ep_status）",
        stats["episode_total"] == 41,
        str(stats["episode_total"]),
    )
    check(
        "类型分布",
        {row["name"]: row["count"] for row in stats["type_rows"]} == {"动画": 15, "书籍": 1},
        str(stats["type_rows"]),
    )
    check(
        "常用标签排序", stats["tag_rows"][0] == {"name": "科幻", "count": 2}, str(stats["tag_rows"])
    )
    check(
        "高分作品 12 条（按评分降序）",
        len(stats["top_works"]) == 12
        and stats["top_works"][0]["title"] == "命运石之门"
        and stats["top_works"][0]["rate"] == 9
        and stats["top_works"][-1]["title"] == "在看动画"
        and stats["top_works"][-1]["rate"] == 7,
        str([(w["title"], w["rate"]) for w in stats["top_works"]]),
    )
    check(
        "最近更新 10 条（按时间倒序）",
        len(stats["recent"]) == 10
        and stats["recent"][0]["title"] == "在看动画"
        and stats["recent"][0]["status"] == "在看"
        and stats["recent"][-1]["title"] == "作品10",
        str([r["title"] for r in stats["recent"]]),
    )
    check("短评条数", stats["comment_count"] == 1)
    check(
        "未超上限无截断提示",
        stats["truncated"] is False
        and stats["truncated_note"] == ""
        and stats["collection_limit"] == 3000,
    )
    text = profile_mod.compose_profile_text(profile, stats)
    check(
        "个人主页文本降级（含 12 高分 / 10 最近）",
        "测试员" in text
        and "Bangumi 个人主页" in text
        and "收藏总数 16" in text
        and "平均分 8.00" in text
        and "待同步" not in text
        and text.count("★") == 12
        and "作品10" in text
        and "最近更新：" in text,
    )
    check(
        "文本最近更新含 10 条", text.split("最近更新：", 1)[1].split("\n", 1)[0].count("《") == 10
    )
    card = cards_mod.profile_card(stats=stats)
    check(
        "个人主页卡片数据（12 高分 / 10 最近）",
        card["kind"] == "profile"
        and card["nickname"] == "测试员"
        and card["total"] == 16
        and card["avg_score_text"] == "8.00"
        and len(card["top_works"]) == 12
        and len(card["recent"]) == 10
        and card["truncated_note"] == "",
        f"top={len(card['top_works'])} recent={len(card['recent'])}",
    )

    # 超过上限：动态提示 3000（不再写死 500）
    trunc_shelf = {
        "version": 1,
        "remote_total": 3000,
        "limit": 3000,
        "truncated": True,
        "items": {key: items[key] for key in ("1", "2", "3")},
    }
    trunc_stats = profile_mod.build_profile_stats(profile, trunc_shelf, now=1790000000)
    check(
        "超上限提示动态使用 3000",
        trunc_stats["truncated"] is True
        and trunc_stats["collection_limit"] == 3000
        and trunc_stats["truncated_note"] == "收藏超过 3000 条，仅统计前 3000 条",
        trunc_stats.get("truncated_note", ""),
    )
    trunc_text = profile_mod.compose_profile_text(profile, trunc_stats)
    check(
        "文本超上限提示为 3000 条", "仅统计前 3000 条" in trunc_text and "500 条" not in trunc_text
    )
    trunc_card = cards_mod.profile_card(stats=trunc_stats)
    check(
        "卡片超上限提示为 3000 条",
        "3000" in trunc_card["truncated_note"] and trunc_card["truncated"] is True,
        trunc_card.get("truncated_note", ""),
    )

    empty_stats = profile_mod.build_profile_stats(
        {"id": 1, "username": "newbie", "nickname": "萌新"}, {"items": {}}, now=1790000000
    )
    check(
        "空收藏也能生成主页卡",
        empty_stats["total"] == 0
        and empty_stats["avg_score"] == 0.0
        and "萌新" in profile_mod.compose_profile_text({"nickname": "萌新"}, empty_stats),
    )
    empty_card = cards_mod.profile_card(stats=empty_stats)
    check(
        "空收藏卡片安全",
        empty_card["top_works"] == []
        and empty_card["tag_rows"] == []
        and empty_card["recent"] == [],
    )

    import jinja2

    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(_TEMPLATE_DIR)), autoescape=False)
    card_for_render = copy.deepcopy(card)
    card_for_render["avatar"] = "data:image/jpeg;base64,AVATAR"
    card_for_render["top_works"][0]["cover"] = "data:image/jpeg;base64,COVER"
    html_profile = env.get_template("card_profile.html").render(card=card_for_render)
    check(
        "个人主页模板渲染资料",
        "测试员" in html_profile
        and "@tester" in html_profile
        and "UID 200" in html_profile
        and "2020-01-02" in html_profile
        and "看番，然后写代码。" in html_profile
        and "data:image/jpeg;base64,AVATAR" in html_profile,
    )
    check(
        "个人主页模板渲染统计/标签/高分作品 12 条",
        "收藏总数" in html_profile
        and ">16<" in html_profile
        and "8.00" in html_profile
        and "在看" in html_profile
        and "科幻" in html_profile
        and "命运石之门" in html_profile
        and "data:image/jpeg;base64,COVER" in html_profile
        and "已写 1 条短评" in html_profile
        and "Top 12" in html_profile
        and "作品10" in html_profile
        and "作品13" in html_profile,
        "top12/cover/works13 check",
    )
    check(
        "个人主页模板渲染最近更新 10 条/页脚",
        "最近更新" in html_profile
        and "最近 10 条" in html_profile
        and "在看动画" in html_profile
        and "我是冻鳗糕手" in html_profile,
    )
    check(
        "个人主页模板满足视口约定",
        'name="viewport"' in html_profile
        and "width=820" in html_profile
        and "width: 776px" in html_profile
        and "min-height: 100vh" in html_profile,
    )
    trunc_html = env.get_template("card_profile.html").render(card=trunc_card)
    check(
        "个人主页模板渲染动态 3000 条提示",
        "仅统计前 3000 条" in trunc_html and "500 条" not in trunc_html,
    )
    empty_html = env.get_template("card_profile.html").render(card=empty_card)
    check(
        "个人主页模板空收藏安全",
        "萌新" in empty_html
        and "还没有收藏记录" in empty_html
        and "Top " not in empty_html
        and "最近更新" not in empty_html,
    )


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

    async def _fake_profile_uri(url, **kwargs):
        return "data:image/jpeg;base64,PROFILEIMG" if url else ""

    plugin.renderer.image_uri = _fake_profile_uri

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
        "已登录 Bangumi：测试员" in login_text
        and "@tester" in login_text
        and "已从 Bangumi 拉取收藏：1 条" in login_text,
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
    check(
        "账号状态实时拉取书架",
        "已从 Bangumi 实时拉取" in "\n".join(acct_ev.outputs),
        str(acct_ev.outputs),
    )

    # 想看（新增）→ 直接写入 Bangumi
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_want(ev, "12345")))
    check(
        "想看指令直写 Bangumi 成功",
        "并写入 Bangumi" in "\n".join(ev.outputs)
        and any("标记为「想看」" in m for m in ev.outputs),
        str(ev.outputs),
    )
    check(
        "想看写入本地状态 1",
        run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]["12345"]["status"] == 1,
    )
    check(
        "想看直接写 Bangumi 远端",
        bgm.collections.get(12345, {}).get("type") == 1
        and any(call[0] == 12345 and call[1]["type"] == 1 for call in bgm.post_calls),
    )

    # 评分（显式 ID）→ 直接写 Bangumi 且保留已有状态/短评
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_rate(ev, "12345 9")))
    check(
        "评分指令直写 Bangumi",
        "9/10" in "\n".join(ev.outputs)
        and "并写入 Bangumi" in "\n".join(ev.outputs)
        and run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]["12345"]["rate"] == 9
        and bgm.collections[12345]["rate"] == 9,
        str(ev.outputs),
    )
    check(
        "评分保留原状态",
        bgm.collections[12345]["type"] == 1
        and run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]["12345"]["status"] == 1,
    )
    # 短评（显式 ID）→ 直接写 Bangumi 且保留评分
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_comment(ev, "12345 神作，强烈推荐")))
    check(
        "短评指令直写 Bangumi",
        "已为《命运石之门》保存短评" in "\n".join(ev.outputs)
        and "并写入 Bangumi" in "\n".join(ev.outputs),
    )
    check(
        "短评写入远端并缓存（保留评分）",
        run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]["12345"]["comment"]
        == "神作，强烈推荐"
        and bgm.collections[12345]["comment"] == "神作，强烈推荐"
        and bgm.collections[12345]["rate"] == 9,
    )
    # 进度（显式 ID）→ 直接写 Bangumi 且原「想看」自动转「在看」
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_progress(ev, "12345 2")))
    check(
        "进度指令直写 Bangumi",
        "进度更新为 2/3 集" in "\n".join(ev.outputs) and "并写入 Bangumi" in "\n".join(ev.outputs),
        str(ev.outputs),
    )
    progress_entry = run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"]["12345"]
    check(
        "进度写入远端并缓存",
        progress_entry["ep_status"] == 2
        and progress_entry["status"] == 3
        and bgm.collections[12345]["type"] == 3
        and bgm.collections[12345]["ep_status"] == 2,
        str(progress_entry),
    )
    check("进度推送剧集", any(call[0] == 12345 for call in bgm.patch_calls))
    check(
        "无本地 dirty 待同步状态",
        "dirty" not in progress_entry
        and "progress_dirty" not in progress_entry
        and "待同步" not in "\n".join(ev.outputs),
    )

    # 书架：每次都从 Bangumi 重新拉取（远端新增/删除立即可见）
    bgm.collections[60002] = bgm._raw(60002, status=2, rate=6)
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_shelf(ev, "")))
    shelf_text = "\n".join(ev.outputs)
    check("书架展示条目", "命运石之门" in shelf_text and "追番动画" in shelf_text, shelf_text[:300])
    check("书架每次自动拉取到远端新增", "作品乙" in shelf_text, shelf_text[:300])
    del bgm.collections[60002]
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_shelf(ev, "")))
    check(
        "书架每次自动反映远端删除",
        "作品乙" not in "\n".join(ev.outputs),
        "\n".join(ev.outputs)[:300],
    )

    # 统计 / 我的 → 个人主页图卡（资料 + 收藏统计，实时拉取）
    bgm.collections[50001]["tags"] = ["科幻", "神作"]
    profile_rendered = []

    async def fake_profile_render(kind, card, **kwargs):
        profile_rendered.append((kind, card))
        return "E:/fake/profile-card.jpg"

    plugin.renderer.render = fake_profile_render
    ev = VEvent(private=True, sender="u1")
    plugin._prefs[plugin._scope(ev)] = "图片卡片"
    run(_collect(plugin.cmd_stats(ev)))
    check("统计指令渲染个人主页图片", ev.images == ["E:/fake/profile-card.jpg"], str(ev.images))
    check(
        "个人主页卡 kind/profile", bool(profile_rendered) and profile_rendered[-1][0] == "profile"
    )
    profile_card = profile_rendered[-1][1] if profile_rendered else {}
    check(
        "个人主页卡含资料与统计",
        profile_card.get("nickname") == "测试员"
        and profile_card.get("username") == "tester"
        and profile_card.get("total") == 2
        and profile_card.get("rated_count") == 2
        and profile_card.get("avg_score_text") == "8.00"
        and profile_card.get("episode_total") == 4
        and profile_card.get("avatar", "").startswith("data:image/")
        and len(profile_card.get("top_works") or []) == 2
        and any(tag.get("name") == "科幻" for tag in profile_card.get("tag_rows") or []),
        str(profile_card)[:300],
    )
    # 纯文本偏好 → 个人主页文本降级
    ev_text = VEvent(private=True, sender="u1")
    plugin._prefs[plugin._scope(ev_text)] = "纯文本"
    run(_collect(plugin.cmd_stats(ev_text)))
    profile_text = "\n".join(ev_text.outputs)
    check(
        "统计纯文本降级含资料与统计",
        "测试员 的 Bangumi 个人主页" in profile_text
        and "@tester" in profile_text
        and "收藏总数 2" in profile_text
        and "平均分 8.00" in profile_text
        and "数据来自 Bangumi 实时拉取" in profile_text,
        profile_text[:300],
    )
    plugin._prefs.pop(plugin._scope(ev_text), None)
    # /冻鳗 我的（别名）同款图卡
    ev_me = VEvent(private=True, sender="u1")
    plugin._prefs[plugin._scope(ev_me)] = "图片卡片"
    run(_collect(plugin.cmd_profile(ev_me)))
    check(
        "/我的 指令发送个人主页图卡",
        ev_me.images == ["E:/fake/profile-card.jpg"]
        and profile_rendered[-1][1].get("kind") == "profile"
        and "个人主页" not in "\n".join(ev_me.outputs),
    )
    plugin._prefs.pop(plugin._scope(ev_me), None)

    # 显式指定 ID 的 评分/短评/进度 不需要当前选择
    # 同步（单向刷新）：远端新增 60001 → 拉取；绝不推送本地/远端任何修改
    bgm.collections[60001] = bgm._raw(60001, status=1, rate=0)
    posts_before = len(bgm.post_calls)
    patches_before = len(bgm.patch_calls)
    ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_sync(ev)))
    sync_text = "\n".join(ev.outputs)
    check(
        "同步指令为单向刷新",
        "已从 Bangumi 刷新收藏" in sync_text
        and "已取消双向同步" in sync_text
        and "双向同步完成" not in sync_text,
        sync_text[:300],
    )
    check(
        "同步指令不推送/不修改远端",
        len(bgm.post_calls) == posts_before and len(bgm.patch_calls) == patches_before,
    )
    check(
        "同步后缓存有远端新增条目",
        "60001" in run(plugin.userdata.get_shelf("aiocqhttp:u1"))["items"],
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

    # 引用（回复）含图片的消息：AstrBot Reply.chain 里带 Image → 应能识别
    quote_ev = VEvent(
        private=True,
        sender="u1",
        messages=[ReplyStub(chain=[ImageStub(b"\xff\xd8\xffquoted")])],
    )
    run(_collect(plugin.cmd_image_search(quote_ev, "")))
    quote_text = "\n".join(quote_ev.outputs)
    check(
        "引用图片消息可识别（Reply.chain）",
        "以图搜番结果" in quote_text
        and "Steins;Gate" in quote_text
        and trace.payload == b"\xff\xd8\xffquoted",
        quote_text[:200],
    )
    # 引用链里混入空引用/非图片段时，仍应继续找到后面的引用图片
    quote_mixed = VEvent(
        private=True,
        sender="u1",
        messages=[
            ReplyStub(chain=[]),
            ReplyStub(chain=[ImageStub(b"\xff\xd8\xffqqquote")]),
        ],
    )
    run(_collect(plugin.cmd_image_search(quote_mixed, "")))
    check(
        "引用图 + 空引用混合时仍可识别",
        "以图搜番结果" in "\n".join(quote_mixed.outputs)
        and trace.payload == b"\xff\xd8\xffqqquote",
    )
    # 当前消息原生图片优先于引用图
    both_ev = VEvent(
        private=True,
        sender="u1",
        messages=[
            ReplyStub(chain=[ImageStub(b"\xff\xd8\xffquoted-old")]),
            ImageStub(b"\xff\xd8\xffdirect-new"),
        ],
    )
    run(_collect(plugin.cmd_image_search(both_ev, "")))
    check("当前消息原生图片优先于引用图", trace.payload == b"\xff\xd8\xffdirect-new")
    # 嵌套引用（引用一条引用图片的消息）
    nested_ev = VEvent(
        private=True,
        sender="u1",
        messages=[ReplyStub(chain=[ReplyStub(chain=[ImageStub(b"\xff\xd8\xffnested")])])],
    )
    run(_collect(plugin.cmd_image_search(nested_ev, "")))
    check(
        "嵌套引用图片可识别",
        "以图搜番结果" in "\n".join(nested_ev.outputs) and trace.payload == b"\xff\xd8\xffnested",
    )
    # 兼容 dict 形式的 Reply 组件（{type: reply, data: {chain: [...]}}）
    dict_reply_ev = VEvent(
        private=True,
        sender="u1",
        messages=[{"type": "reply", "data": {"chain": [ImageStub(b"\xff\xd8\xffdict")]}}],
    )
    run(_collect(plugin.cmd_image_search(dict_reply_ev, "")))
    check(
        "dict 形式引用图片可识别",
        "以图搜番结果" in "\n".join(dict_reply_ev.outputs) and trace.payload == b"\xff\xd8\xffdict",
    )

    # 图文卡片：命中后补全 AniList / Bangumi，输出专属 image_search 卡
    async def fake_bgm_search(keyword, **kwargs):
        if keyword and ("Steins" in keyword or "シュタイン" in keyword):
            return [bgm._brief(12345)]
        return []

    orig_bgm_search = bgm.search
    orig_image_uri = plugin.renderer.image_uri
    orig_bytes_uri = getattr(plugin.renderer, "bytes_uri", None)
    orig_render = plugin.renderer.render
    bgm.search = fake_bgm_search
    fetched_urls: list[str] = []

    async def fake_card_image_uri(url, **kwargs):
        fetched_urls.append(str(url))
        return f"data:image/jpeg;base64,{len(fetched_urls)}"

    encoded_payloads: list[bytes] = []

    def fake_card_bytes_uri(data, **kwargs):
        encoded_payloads.append(data)
        return "data:image/jpeg;base64,QUERY"

    rendered_cards: list[tuple[str, dict]] = []

    async def fake_card_render(kind, card, **kwargs):
        rendered_cards.append((kind, card))
        return "E:/fake/image-search.jpg"

    plugin.renderer.image_uri = fake_card_image_uri
    plugin.renderer.bytes_uri = fake_card_bytes_uri
    plugin.renderer.render = fake_card_render
    card_ev = VEvent(private=True, sender="u_imgcard", messages=[ImageStub(b"\xff\xd8\xffcard")])
    plugin._prefs[plugin._scope(card_ev)] = "图片卡片"
    run(_collect(plugin.cmd_image_search(card_ev, "")))
    card_kind, image_card = rendered_cards[-1] if rendered_cards else ("", {})
    check(
        "以图搜番输出专属卡片",
        card_kind == "image_search" and "E:/fake/image-search.jpg" in card_ev.images,
        str(card_kind),
    )
    check(
        "以图搜番卡片补全双站档案",
        image_card.get("title") == "命运石之门"
        and image_card.get("original", "").startswith("STEINS;GATE")
        and image_card.get("bgm", {}).get("score") == "8.8"
        and image_card.get("anilist", {}).get("score") == "89",
        str(image_card)[:300],
    )
    check(
        "以图搜番卡片含命中画面/集数/时间/相似度",
        image_card.get("similarity") == 96
        and image_card.get("episode_label") == "第 2 集"
        and image_card.get("time_label") == "01:40 – 01:45"
        and image_card.get("query_image") == "data:image/jpeg;base64,QUERY"
        and image_card.get("scene_image") == "data:image/jpeg;base64,1"
        and image_card.get("poster", "").startswith("data:image/jpeg;base64,"),
        str(
            {
                key: image_card.get(key)
                for key in ("similarity", "episode_label", "time_label", "query_image")
            }
        )[:300],
    )
    check(
        "以图搜番卡片含标签/简介/其他候选/链接",
        "科幻" in image_card.get("tags", [])
        and "测试简介" in image_card.get("synopsis", "")
        and len(image_card.get("alternates", [])) == 1
        and image_card["alternates"][0]["title"] == "Other Show"
        and any(link.get("label") == "Bangumi" for link in image_card.get("links", [])),
        str(image_card.get("alternates"))[:200],
    )
    check(
        "以图搜番卡片带插件市场入口",
        "我是冻鳗糕手" in image_card.get("market_hint", ""),
        str(image_card.get("market_hint")),
    )
    check(
        "以图搜番命中帧用大图/候选缩略图",
        any("size=l" in url for url in fetched_urls)
        and any("size=m" in url for url in fetched_urls),
        str(fetched_urls),
    )
    check(
        "以图搜番用户截图走 bytes_uri",
        bool(encoded_payloads) and encoded_payloads[0] == b"\xff\xd8\xffcard",
    )
    bgm.search = orig_bgm_search
    plugin.renderer.image_uri = orig_image_uri
    if orig_bytes_uri is not None:
        plugin.renderer.bytes_uri = orig_bytes_uri
    plugin.renderer.render = orig_render

    no_image_ev = VEvent(private=True, sender="u1")
    run(_collect(plugin.cmd_image_search(no_image_ev, "")))
    no_image_text = "\n".join(no_image_ev.outputs)
    check(
        "无图时提示支持同条或引用图片",
        "没有找到可用的图片" in no_image_text
        and "引用一条含图片的消息" in no_image_text
        and "同一条消息" in no_image_text,
        no_image_text,
    )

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

    # 发送失败：不写 last_date；同一天重试；连续 3 次失败当天抑制；次日恢复
    ctx.fail_next_sends = 1
    attempts_before = ctx.send_attempts
    sent_failed = run(plugin._maybe_send_digests(dt.datetime(2026, 12, 26, 9, 15)))
    rec_failed = run(store.get(scope1)) or {}
    check(
        "发送失败不写 last_date，记录 retry_count=1",
        sent_failed == 0
        and ctx.send_attempts == attempts_before + 1
        and rec_failed.get("last_date") == "2026-12-25"
        and rec_failed.get("retry_count") == 1
        and rec_failed.get("retry_date") == "2026-12-26",
        str({k: rec_failed.get(k) for k in ("last_date", "retry_count", "retry_date")}),
    )
    sent_before_retry = len(ctx.sent)
    sent_retry = run(plugin._maybe_send_digests(dt.datetime(2026, 12, 26, 9, 16)))
    rec_retried = run(store.get(scope1)) or {}
    check(
        "同一天下一个 tick 重试成功并清除 retry 状态",
        sent_retry == 1
        and len(ctx.sent) == sent_before_retry + 1
        and rec_retried.get("last_date") == "2026-12-26"
        and "retry_count" not in rec_retried
        and "retry_date" not in rec_retried,
        str({k: rec_retried.get(k) for k in ("last_date", "retry_count", "retry_date")}),
    )

    ctx.fail_next_sends = 5
    attempts_before = ctx.send_attempts
    outcomes = [
        run(plugin._maybe_send_digests(dt.datetime(2026, 12, 27, 9, 15 + i))) for i in range(4)
    ]
    rec_suppressed = run(store.get(scope1)) or {}
    check(
        "连续 3 次失败后当天抑制重试（第 4 次不再尝试）",
        outcomes == [0, 0, 0, 0]
        and ctx.send_attempts == attempts_before + 3
        and ctx.fail_next_sends == 2
        and rec_suppressed.get("last_date") == "2026-12-26"
        and rec_suppressed.get("retry_count") == 3
        and rec_suppressed.get("retry_suppressed_date") == "2026-12-27",
        f"outcomes={outcomes} attempts={ctx.send_attempts - attempts_before} rec={rec_suppressed}",
    )
    ctx.fail_next_sends = 0
    sent_recovered = run(plugin._maybe_send_digests(dt.datetime(2026, 12, 28, 9, 15)))
    rec_recovered = run(store.get(scope1)) or {}
    check(
        "次日恢复重试并成功发送（失败抑制不跨天）",
        sent_recovered == 1
        and rec_recovered.get("last_date") == "2026-12-28"
        and "retry_suppressed_date" not in rec_recovered,
        str(
            {k: rec_recovered.get(k) for k in ("last_date", "retry_count", "retry_suppressed_date")}
        ),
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
        "像素猜番" in quiz_text
        and any(work in quiz_text for work in ("作品甲", "作品乙", "作品丙", "作品丁", "作品戊")),
        quiz_text[:260],
    )
    check("猜番形成状态", current.get("subject_id") in {60001, 60002, 60003, 60004, 60005})
    run(_collect(plugin.cmd_quiz(quiz_ev, "提示")))
    check(
        "猜番提示",
        any("新线索" in m and ("2020 年" in m or "12 集" in m) for m in quiz_ev.outputs),
    )
    answer_letter = "ABCD"[current.get("answer_index", 0)]
    before = len(quiz_ev.outputs)
    run(_collect(plugin.cmd_quiz(quiz_ev, answer_letter)))
    answer_text = "\n".join(quiz_ev.outputs[before:])
    check(
        "猜番答对",
        "答对了" in answer_text and "答对 1 题" in answer_text and "80 分" in answer_text,
        answer_text[:260],
    )
    check("答对后自动展示详情", "作品" in answer_text)

    # 无空格指令：/冻鳗 猜A-D（不经 LLM）→ 直接作答
    run(_collect(plugin.cmd_quiz(quiz_ev, "开始")))
    state2 = plugin._quiz_states.get(plugin._scope(quiz_ev), {})
    current2 = state2.get("current") or {}
    letter2 = "ABCD"[current2.get("answer_index", 0)]
    before = len(quiz_ev.outputs)
    run(_collect(getattr(plugin, f"cmd_guess_{letter2.lower()}")(quiz_ev)))
    compact_correct = "\n".join(quiz_ev.outputs[before:])
    check(
        "无空格 /猜X 直接走猜番并答对（不落入 LLM）",
        "答对了" in compact_correct and "答对 2 题" in compact_correct,
        compact_correct[:200],
    )
    check(
        "四个无空格猜番 handler 均存在",
        all(callable(getattr(plugin, f"cmd_guess_{x}", None)) for x in "abcd"),
    )
    run(_collect(plugin.cmd_quiz(quiz_ev, "开始")))
    state3 = plugin._quiz_states.get(plugin._scope(quiz_ev), {})
    current3 = state3.get("current") or {}
    answer3 = "ABCD"[current3.get("answer_index", 0)]
    wrong3 = next(letter for letter in "ABCD" if letter != answer3)
    before_wrong = len(quiz_ev.outputs)
    run(_collect(getattr(plugin, f"cmd_guess_{wrong3.lower()}")(quiz_ev)))
    check(
        "无空格 /猜X 答错时仍由猜番提示而非 LLM",
        "不对哦" in "\n".join(quiz_ev.outputs[before_wrong:]),
        "\n".join(quiz_ev.outputs[before_wrong:])[:200],
    )

    run(_collect(plugin.cmd_quiz(quiz_ev, "开始")))
    run(_collect(plugin.cmd_quiz(quiz_ev, "跳过")))
    check("跳过看答案", any("答案是：" in m for m in quiz_ev.outputs[-3:]))
    run(_collect(plugin.cmd_quiz(quiz_ev, "结束")))
    check("结束猜番", "已结束猜番" in quiz_ev.outputs[-1])
    run(_collect(plugin.cmd_guess_a(quiz_ev)))
    check("无进行中猜番时 /猜A 给出猜番提示", "当前没有进行中的猜番" in quiz_ev.outputs[-1])

    # 像素猜番新流程：重发/换题/答错揭像素/已排除/提示扣分/个人积分/排行榜
    g1 = VEvent(private=False, sender="u_qa", group="quizg")
    g2 = VEvent(private=False, sender="u_qb", group="quizg")
    run(_collect(plugin.cmd_quiz(g1, "规则")))
    check(
        "猜番规则说明",
        "像素猜番规则" in g1.outputs[-1]
        and "3 次" in g1.outputs[-1]
        and "首答正确 100 分" in g1.outputs[-1],
        g1.outputs[-1][:200],
    )
    run(_collect(plugin.cmd_quiz(g1, "开始")))
    g_scope = plugin._scope(g1)
    g_state = plugin._quiz_states.get(g_scope, {})
    g_cur = g_state.get("current") or {}
    check(
        "像素猜番开局状态",
        g_cur.get("attempts_left") == 3
        and g_cur.get("stage") == 1
        and len(g_cur.get("clues") or []) >= 1
        and g_cur.get("eliminated") == []
        and "像素猜番" in g1.outputs[-1]
        and "已解锁线索" not in g1.outputs[-1],
        g1.outputs[-1][:260],
    )
    round_before = int(g_state.get("round") or 0)
    before = len(g1.outputs)
    run(_collect(plugin.cmd_quiz(g1, "开始")))
    check(
        "进行中重发当前题目而非换题",
        int(plugin._quiz_states[g_scope].get("round") or 0) == round_before
        and "还在进行中" in g1.outputs[-1],
        g1.outputs[-1][:200],
    )
    before = len(g1.outputs)
    run(_collect(plugin.cmd_quiz(g1, "下一题")))
    g_state = plugin._quiz_states.get(g_scope, {})
    g_cur = g_state.get("current") or {}
    check(
        "下一题强制换题并公布上题答案",
        int(g_state.get("round") or 0) == round_before + 1
        and any("已换题，上一题答案是" in out for out in g1.outputs[before:])
        and g_cur.get("attempts_left") == 3,
    )
    wrong_a = next(i for i in range(4) if i != g_cur.get("answer_index"))
    before = len(g1.outputs)
    run(_collect(plugin.cmd_quiz(g1, "ABCD"[wrong_a])))
    g_state = plugin._quiz_states.get(g_scope, {})
    g_cur = g_state.get("current") or {}
    check(
        "答错扣除机会/推进像素/排除选项并重发题目",
        g_cur.get("attempts_left") == 2
        and g_cur.get("stage") == 2
        and wrong_a in (g_cur.get("eliminated") or [])
        and any("不对哦" in out for out in g1.outputs[before:])
        and "（已排除）" in g1.outputs[-1]
        and "还剩 2 次机会" in g1.outputs[before],
        g1.outputs[-1][:300],
    )
    before = len(g1.outputs)
    run(_collect(plugin.cmd_quiz(g1, "ABCD"[wrong_a])))
    check(
        "已排除选项不重复扣机会",
        plugin._quiz_states[g_scope]["current"]["attempts_left"] == 2
        and "已经排除" in g1.outputs[-1],
        g1.outputs[-1][:200],
    )
    before = len(g1.outputs)
    run(_collect(plugin.cmd_quiz(g1, "提示")))
    g_state = plugin._quiz_states.get(g_scope, {})
    g_cur = g_state.get("current") or {}
    check(
        "提示解锁线索并计入扣分",
        g_cur.get("hint_level") == 1
        and any("新线索" in out for out in g1.outputs[before:])
        and "已解锁线索" in g1.outputs[-1]
        and "当前得分上限：55 分" in g1.outputs[-1],
        g1.outputs[-1][:300],
    )
    answer_a = int(g_cur.get("answer_index") or 0)
    before = len(g1.outputs)
    run(_collect(plugin.cmd_quiz(g1, "ABCD"[answer_a])))
    g_state = plugin._quiz_states.get(g_scope, {})
    scores = g_state.get("scores") or {}
    qa = scores.get("u_qa") or {}
    check(
        "答对按答错与提示扣分并记录个人积分",
        g_state.get("current") is None
        and qa.get("score") == 55
        and qa.get("correct") == 1
        and "答对了" in g1.outputs[before]
        and "答对 1 题" in g1.outputs[before],
        str(qa)[:200],
    )
    check("答对后展示作品详情", "作品" in "\n".join(g1.outputs[before:]))

    # 三次机会用尽 → 自动揭晓答案
    run(_collect(plugin.cmd_quiz(g1, "开始")))
    g_cur = plugin._quiz_states[g_scope]["current"]
    answer_b = int(g_cur.get("answer_index") or 0)
    wrongs_b = [i for i in range(4) if i != answer_b]
    before = len(g1.outputs)
    for wrong in wrongs_b[:2]:
        run(_collect(plugin.cmd_quiz(g1, "ABCD"[wrong])))
    g_after_second = plugin._quiz_states[g_scope]["current"]
    after_second_left = g_after_second.get("attempts_left")
    after_second_stage = g_after_second.get("stage")
    run(_collect(plugin.cmd_quiz(g1, "ABCD"[wrongs_b[2]])))
    g_state = plugin._quiz_states.get(g_scope, {})
    check(
        "三次机会用尽自动揭晓",
        after_second_left == 1
        and after_second_stage == 3
        and g_state.get("current") is None
        and any("3 次机会用完了" in out for out in g1.outputs[before:])
        and any("答案是" in out for out in g1.outputs[before:]),
        f"after2={after_second_left}/{after_second_stage} "
        f"current={bool(g_state.get('current'))} outputs={g1.outputs[before:]}",
    )

    # 第二个玩家首答命中 100 分 → 排行榜反超；结束显示最终榜单
    run(_collect(plugin.cmd_quiz(g1, "开始")))
    g_cur = plugin._quiz_states[g_scope]["current"]
    before = len(g2.outputs)
    run(_collect(plugin.cmd_quiz(g2, "ABCD"[int(g_cur.get("answer_index") or 0)])))
    check(
        "第二位玩家首答命中 +100 分",
        ((plugin._quiz_states[g_scope].get("scores") or {}).get("u_qb") or {}).get("score") == 100
        and "首答命中 +100 分" in g2.outputs[before],
        g2.outputs[before][:200],
    )
    run(_collect(plugin.cmd_quiz(g1, "排行")))
    board_text = g1.outputs[-1]
    check(
        "排行榜按积分降序展示玩家",
        "猜番排行榜" in board_text
        and board_text.index("群友u_qb") < board_text.index("群友u_qa")
        and "100 分" in board_text
        and "55 分" in board_text,
        board_text[:300],
    )
    run(_collect(plugin.cmd_quiz(g1, "结束")))
    end_text = g1.outputs[-1]
    check(
        "结束猜番输出最终榜单并清理状态",
        "已结束猜番" in end_text
        and "最终排行榜" in end_text
        and "累计 155 分" in end_text
        and g_scope not in plugin._quiz_states,
        end_text[:300],
    )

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
    check("quiz_card 标题", card["title"] == "像素里藏着哪部动画？" and card["round"] == 2)
    check(
        "quiz_card 默认像素/机会/计分",
        card["stage"] == 1
        and card["stages"] == 3
        and card["attempts_left"] == 3
        and card["max_attempts"] == 3
        and len(card["attempts"]) == 3,
    )
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(_TEMPLATE_DIR)), autoescape=False)
    html = env.get_template("card_quiz.html").render(card=card)
    check("quiz 模板渲染封面", 'src="data:image/jpeg;base64,AAA"' in html)
    check("quiz 模板渲染选项/提示", "命运石之门" in html and "2011 年" in html and "猜 A-D" in html)
    check("quiz 模板含插件市场入口", "插件市场搜「我是冻鳗糕手」" in html)
    check(
        "quiz 模板含像素猜番/机会/计分",
        "像素猜番" in html and "像素 1/3" in html and "全群剩余机会" in html,
    )
    advanced = cards.quiz_card(
        cover="data:image/jpeg;base64,AAA",
        options=[
            {"key": "A", "text": "命运石之门", "eliminated": True},
            {"key": "B", "text": "作品乙", "eliminated": False},
            {"key": "C", "text": "作品丙", "eliminated": False},
            {"key": "D", "text": "作品丁", "eliminated": False},
        ],
        round_no=3,
        stage=2,
        stages=3,
        attempts_left=2,
        max_attempts=3,
        clues=["2020 年首播 · 12 集 · TV", "8.8 分 ｜ 标签：科幻"],
        hints_used=2,
        hints_total=3,
        score_note="首答满分 100 · 答错 −25 · 提示 −20",
    )
    html_adv = env.get_template("card_quiz.html").render(card=advanced)
    check(
        "quiz 模板含已排除/像素档位/线索",
        "已排除" in html_adv
        and 'class="opt eliminated"' in html_adv
        and "像素 2/3" in html_adv
        and "2020 年首播" in html_adv
        and "2/3" in html_adv
        and "首答满分 100" in html_adv,
    )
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
        footer="回复 /冻鳗 订阅 关闭 退订 · /冻鳗 今日新番 · 插件市场搜「我是冻鳗糕手」",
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
    check("digest 模板含插件市场入口", "插件市场搜「我是冻鳗糕手」" in html_d)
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


def test_guide_and_compare_upgrade() -> None:
    print("\n[2p] 图文指南 / 裸 /冻鳗 / 对比·推荐自动续执行 / 富信息对比卡")
    main_mod = importlib.import_module(f"{PACKAGE}.main")
    cards_mod = importlib.import_module(f"{PACKAGE}.core.cards")
    anilist_mod = importlib.import_module(f"{PACKAGE}.core.anilist")
    guide_mod = importlib.import_module(f"{PACKAGE}.core.guide")

    plugin = main_mod.AcgnQueryPlugin(FakeContext(), CONFIG)
    plugin._summary["render_mode"] = "图片卡片"
    plugin.anilist = FakeAniList()
    rendered: dict[str, list] = {"calls": []}
    cover_calls: list[str] = []

    async def fake_render(kind, card, **kwargs):
        rendered["calls"].append((kind, copy.deepcopy(card)))
        return f"E:/fake/{kind}.jpg"

    async def fake_uri(url, **kwargs):
        cover_calls.append(str(url))
        return "data:image/jpeg;base64,COVER" if url else ""

    plugin.renderer.render = fake_render
    plugin.renderer.image_uri = fake_uri

    # 1) /冻鳗 指南 与裸 /冻鳗 都输出图文指南
    ev_guide = VEvent(private=True, sender="g1")
    run(_collect(plugin.cmd_help(ev_guide)))
    guide_call = rendered["calls"][-1]
    guide_card = guide_call[1]
    check(
        "/冻鳗 指南 输出 guide 图卡",
        guide_call[0] == "guide"
        and ev_guide.images == ["E:/fake/guide.jpg"]
        and not ev_guide.outputs,
        f"{guide_call[0]} images={ev_guide.images} outputs={ev_guide.outputs}",
    )
    check(
        "指南卡含标题/版本/Logo/步骤/分组/技巧",
        guide_card.get("title") == "我是冻鳗糕手"
        and guide_card.get("version") == main_mod.PLUGIN_VERSION
        and guide_card.get("logo", "").startswith("data:image/png;base64,")
        and len(guide_card.get("steps") or []) == 4
        and len(guide_card.get("sections") or []) >= 5
        and len(guide_card.get("tips") or []) == 4,
        f"version={guide_card.get('version')} sections={len(guide_card.get('sections') or [])}",
    )
    check(
        "指南卡含零门槛与插件市场入口",
        "零门槛" in guide_card.get("promo_left", "")
        and "插件市场搜「我是冻鳗糕手」" in guide_card.get("promo_right", ""),
        f"{guide_card.get('promo_left')} / {guide_card.get('promo_right')}",
    )
    all_guide_cmds = "\n".join(
        item.get("cmd", "")
        for section in guide_card.get("sections") or []
        for item in section.get("items") or []
    )
    check(
        "指南卡覆盖搜索/详情/对比/收藏/订阅/指南",
        all(
            needle in all_guide_cmds
            for needle in (
                "/冻鳗 搜索",
                "/冻鳗 对比",
                "/冻鳗 想看",
                "/冻鳗 订阅",
                "/冻鳗 我的",
                "/冻鳗 指南",
            )
        ),
        all_guide_cmds[:240],
    )

    ev_bare = VEvent(private=True, sender="g2")
    run(_collect(plugin.cmd_guide_entry(ev_bare)))
    bare_call = rendered["calls"][-1]
    check(
        "裸 /冻鳗（cmd_guide_entry）输出 guide 图卡并停止事件",
        bare_call[0] == "guide"
        and ev_bare.images == ["E:/fake/guide.jpg"]
        and ev_bare.is_stopped(),
        f"{bare_call[0]} images={ev_bare.images} stopped={ev_bare.is_stopped()}",
    )

    ev_guard = VEvent(private=True, sender="g3")
    run(_collect(plugin.cmd_guide_entry(ev_guard, "指南")))
    check(
        "cmd_guide_entry 带参数时不重复触发子指令",
        not ev_guard.images and not ev_guard.outputs and not ev_guard.is_stopped(),
        f"images={ev_guard.images} outputs={ev_guard.outputs}",
    )

    # 纯文本偏好仍回退到原 HELP_TEXT（保持可读文本）
    ev_text = VEvent(private=True, sender="g4")
    plugin._prefs[plugin._scope(ev_text)] = "纯文本"
    run(_collect(plugin.cmd_help(ev_text)))
    text_guide = "\n".join(ev_text.outputs)
    check(
        "纯文本偏好下 /指南 回退帮助文本",
        not ev_text.images and "/冻鳗 今日新番" in text_guide and "/冻鳗 对比" in text_guide,
        text_guide[:200],
    )
    plugin._prefs.pop(plugin._scope(ev_text), None)

    en_guide = guide_mod.build_guide_payload("en-US", "9.9.9")
    check(
        "英文指南卡内容为英文命令",
        en_guide.get("title") == "ACGN Master"
        and any(
            "/acgn compare" in item["cmd"] for sec in en_guide["sections"] for item in sec["items"]
        ),
        str(en_guide)[:160],
    )
    check(
        "英文指南卡含零门槛与市场入口",
        "no LLM or API key" in en_guide.get("promo", {}).get("left", "")
        and "plugin market" in en_guide.get("promo", {}).get("right", ""),
        str(en_guide.get("promo")),
    )

    # 2) 多候选 /对比 → /选择 N → 自动继续对比 + 富信息对比卡
    class MultiBgm(FakeBgm):
        async def search(self, keyword, **kwargs):
            self.search_calls.append(keyword)
            return [
                copy.deepcopy(self._brief(12345)),
                copy.deepcopy(self._brief(50001)),
                copy.deepcopy(self._brief(60001)),
            ]

    bgm = MultiBgm()
    plugin.bangumi = bgm
    plugin.anilist = FakeAniList()
    plugin._summary["render_mode"] = "图片卡片"
    plugin.renderer.render = fake_render
    plugin.renderer.image_uri = fake_uri

    ev_cmp = VEvent(private=True, sender="c1")
    run(_collect_pipeline(plugin.cmd_compare(ev_cmp, "石头门"), ev_cmp))
    cmp_text = "\n".join(ev_cmp.outputs)
    cmp_scope = plugin._scope(ev_cmp)
    cmp_pending = plugin.selection.get_pending(cmp_scope)
    check(
        "多候选 /对比 列出候选并提示选择后自动继续",
        ev_cmp.images == ["E:/fake/options.jpg"]
        and "自动继续「对比」" in cmp_text
        and "已列出候选" in cmp_text,
        f"images={ev_cmp.images} text={cmp_text[:220]}",
    )
    check(
        "多候选 /对比 挂起 compare 待续操作（绑定候选与发起人）",
        isinstance(cmp_pending, dict)
        and cmp_pending.get("kind") == "compare"
        and cmp_pending.get("action") == "compare"
        and cmp_pending.get("label") == "对比"
        and set(cmp_pending.get("candidate_ids") or []) == {"12345", "50001", "60001"}
        and cmp_pending.get("owner") == "aiocqhttp:c1",
        str(cmp_pending),
    )

    rendered["calls"].clear()
    sel_cmp = VEvent(private=True, sender="c1")
    run(_collect_pipeline(plugin.cmd_select(sel_cmp, "1"), sel_cmp))
    sel_kinds = [kind for kind, _card in rendered["calls"]]
    check(
        "/选择 1 先出详情图，再自动输出对比图",
        sel_cmp.images == ["E:/fake/subject.jpg", "E:/fake/compare.jpg"]
        and sel_kinds == ["subject", "compare"],
        f"images={sel_cmp.images} kinds={sel_kinds}",
    )
    check(
        "自动继续对比消费 pending 且不重复",
        plugin.selection.get_pending(cmp_scope) is None,
        str(plugin.selection.get_pending(cmp_scope)),
    )
    cmp_card = rendered["calls"][-1][1]
    check(
        "对比卡标题/原名/副标题/双封面",
        cmp_card.get("kind") == "compare"
        and cmp_card.get("title") == "命运石之门"
        and cmp_card.get("original") == "STEINS;GATE"
        and "动画" in cmp_card.get("subtitle", "")
        and "2011" in cmp_card.get("subtitle", "")
        and cmp_card.get("cover_bgm", "").startswith("data:image")
        and cmp_card.get("cover_anilist", "").startswith("data:image"),
        f"title={cmp_card.get('title')} sub={cmp_card.get('subtitle')}",
    )
    sides = cmp_card.get("sides") or []
    check(
        "对比卡双站评分/百分制进度条/统计",
        len(sides) == 2
        and [s.get("name") for s in sides] == ["Bangumi", "AniList"]
        and [s.get("score") for s in sides] == ["8.8", "89"]
        and [s.get("unit") for s in sides] == ["/10", "/100"]
        and [s.get("bar") for s in sides] == [88, 89]
        and any(st.get("label") == "排名" and st.get("value") == "#8" for st in sides[0]["stats"])
        and any("1,000" in st.get("value", "") for st in sides[0]["stats"])
        and any(st.get("label") == "均分" and st.get("value") == "87" for st in sides[1]["stats"])
        and any(
            st.get("label") == "热度" and st.get("value") == "12,345" for st in sides[1]["stats"]
        )
        and any(
            st.get("label") == "收藏" and st.get("value") == "6,789" for st in sides[1]["stats"]
        ),
        str(sides)[:420],
    )
    rows_by_label = {row.get("label"): row for row in cmp_card.get("rows") or []}
    check(
        "对比卡档案对照含排名/集数/首播/状态/制作",
        rows_by_label.get("排名", {}).get("left") == "排名 #8"
        and rows_by_label.get("排名", {}).get("right") == "不提供排名"
        and rows_by_label.get("集数", {}).get("left") == "3 集"
        and rows_by_label.get("集数", {}).get("right") == "24 集"
        and rows_by_label.get("首播", {}).get("left") == "2011-04-06"
        and rows_by_label.get("首播", {}).get("right") == "2011-04-06"
        and rows_by_label.get("状态", {}).get("right") == "已完结"
        and rows_by_label.get("制作", {}).get("right") == "White Fox",
        str(rows_by_label)[:420],
    )
    check(
        "对比卡标签/简介/评分差/来源链接/说明",
        cmp_card.get("tags_bgm") == ["科幻", "剧情"]
        and "Sci-Fi" in cmp_card.get("tags_anilist", [])
        and "Time Travel" in cmp_card.get("tags_anilist", [])
        and "测试简介" in cmp_card.get("synopsis", "")
        and cmp_card.get("delta") == "两站评分接近"
        and len(cmp_card.get("links") or []) == 2
        and "百分制" in cmp_card.get("note", ""),
        f"tags={cmp_card.get('tags_anilist')} delta={cmp_card.get('delta')} links={len(cmp_card.get('links') or [])}",
    )
    check(
        "对比卡封面分别下载 Bangumi 图与 AniList 大图",
        any("12345.jpg" in url for url in cover_calls)
        and any("anilist-9253-l.jpg" in url for url in cover_calls),
        str(cover_calls[-6:]),
    )

    # 模板实际渲染（Jinja2）与收藏写卡一致性
    import jinja2

    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(_TEMPLATE_DIR)), autoescape=False)
    html_compare = env.get_template("card_compare.html").render(card=cmp_card)
    check(
        "对比模板渲染评分/统计/标签/简介/封面",
        all(
            needle in html_compare
            for needle in (
                "多站评分对比",
                "命运石之门",
                "STEINS;GATE",
                "8.8",
                "89",
                "排名 #8",
                "White Fox",
                "Time Travel",
                "两站评分接近",
                "测试简介",
                "我是冻鳗糕手",
                "data:image/jpeg;base64,COVER",
            )
        )
        and "width: 776px" in html_compare
        and "min-height: 100vh" in html_compare,
        html_compare[:260],
    )
    html_guide = env.get_template("card_guide.html").render(
        card=cards_mod.guide_card(
            guide_mod.build_guide_payload("zh-CN", main_mod.PLUGIN_VERSION),
            logo=guide_card.get("logo", ""),
        )
    )
    check(
        "指南模板渲染标题/步骤/分组/技巧/Logo",
        all(
            needle in html_guide
            for needle in (
                "我是冻鳗糕手",
                "ACGN 综合使用指南",
                "GUIDE",
                "搜索与选择",
                "发现与互动",
                "小技巧",
                "data:image/png;base64,",
                "width: 776px",
                "min-height: 100vh",
            )
        ),
        html_guide[:260],
    )

    # 再次 /选择 1 只出详情，不重复对比
    rendered["calls"].clear()
    sel_again = VEvent(private=True, sender="c1")
    run(_collect_pipeline(plugin.cmd_select(sel_again, "1"), sel_again))
    check(
        "再次 /选择 不重复自动对比",
        sel_again.images == ["E:/fake/subject.jpg"]
        and [kind for kind, _c in rendered["calls"]] == ["subject"],
        f"images={sel_again.images} kinds={[k for k, _c in rendered['calls']]}",
    )

    # 3) 文本降级仍保留原有字段并补充新信息
    async def _no_render(*args, **kwargs):
        return None

    plugin.renderer.render = _no_render
    ev_cmp_text = VEvent(private=True, sender="c2")
    run(_collect(plugin.cmd_compare(ev_cmp_text, "12345")))
    direct_text = "\n".join(ev_cmp_text.outputs)
    check(
        "/对比 文本降级保留完整信息",
        all(
            needle in direct_text
            for needle in (
                "Bangumi：8.8 分",
                "AniList：89/100",
                "均分 87",
                "热度 12,345",
                "收藏 6,789",
                "制作：White Fox",
                "两站评分接近",
                "简介：测试简介",
            )
        ),
        direct_text[:420],
    )
    plugin.renderer.render = fake_render

    # 4) 群聊中他人 /选择 不代为执行发起人的对比
    plugin.bangumi = MultiBgm()
    plugin.anilist = FakeAniList()
    g_cmp = VEvent(private=False, group="888", sender="a1")
    run(_collect_pipeline(plugin.cmd_compare(g_cmp, "石头门"), g_cmp))
    g_scope = plugin._scope(g_cmp)
    g_pending = plugin.selection.get_pending(g_scope)
    check(
        "群聊 /对比 待续操作绑定发起人",
        isinstance(g_pending, dict)
        and g_pending.get("kind") == "compare"
        and g_pending.get("owner") == "aiocqhttp:a1",
        str(g_pending),
    )
    g_sel = VEvent(private=False, group="888", sender="b2")
    run(_collect_pipeline(plugin.cmd_select(g_sel, "2"), g_sel))
    check(
        "群聊他人 /选择 仅看详情，不代为自动对比",
        g_sel.images == ["E:/fake/subject.jpg"] and plugin.selection.get_pending(g_scope) is None,
        f"images={g_sel.images} pending={plugin.selection.get_pending(g_scope)}",
    )

    # 5) /推荐 多候选同样在选择后自动继续
    plugin.bangumi = MultiBgm()
    plugin.anilist = FakeAniList()
    rec_ev = VEvent(private=True, sender="r1")
    run(_collect_pipeline(plugin.cmd_recommend(rec_ev, "魂环"), rec_ev))
    rec_scope = plugin._scope(rec_ev)
    rec_pending = plugin.selection.get_pending(rec_scope)
    check(
        "多候选 /推荐 挂起 recommend 待续并提示自动继续",
        rec_ev.images == ["E:/fake/options.jpg"]
        and isinstance(rec_pending, dict)
        and rec_pending.get("kind") == "recommend"
        and "自动继续「推荐」" in "\n".join(rec_ev.outputs),
        f"pending={rec_pending} outputs={rec_ev.outputs[:2]}",
    )
    rendered["calls"].clear()
    rec_sel = VEvent(private=True, sender="r1")
    run(_collect_pipeline(plugin.cmd_select(rec_sel, "2"), rec_sel))
    rec_kinds = [kind for kind, _card in rendered["calls"]]
    rec_card = rendered["calls"][-1][1] if rendered["calls"] else {}
    check(
        "/选择 2 先出详情再自动出相似推荐",
        rec_sel.images == ["E:/fake/subject.jpg", "E:/fake/recommend.jpg"]
        and rec_kinds == ["subject", "recommend"]
        and rec_card.get("kind") == "recommend"
        and rec_card.get("title") == "喜欢《追番动画》的人还喜欢"
        and any(entry.get("title") == "Rec Alpha" for entry in rec_card.get("entries") or [])
        and plugin.selection.get_pending(rec_scope) is None
        and plugin.anilist.rec_calls[-1][0] == 9253,
        f"images={rec_sel.images} kinds={rec_kinds} rec_calls={plugin.anilist.rec_calls}",
    )

    # 6) AniList 富字段归一化（含封面大图/标签去剧透/日期/热度）
    norm = anilist_mod._normalize_media(
        {
            "id": 9253,
            "type": "ANIME",
            "title": {
                "romaji": "Steins;Gate",
                "english": "Steins;Gate",
                "native": "シュタインズ・ゲート",
            },
            "averageScore": 89,
            "meanScore": 87,
            "episodes": 24,
            "format": "TV",
            "status": "FINISHED",
            "seasonYear": 2011,
            "startDate": {"year": 2011, "month": 4, "day": 6},
            "endDate": {"year": 2011, "month": 9, "day": 27},
            "genres": ["Sci-Fi", "Thriller"],
            "tags": [
                {"name": "Time Travel", "rank": 99, "isMediaSpoiler": False},
                {"name": "Spoiler Tag", "rank": 98, "isMediaSpoiler": True},
                {"name": "Science Fiction", "rank": 95, "isMediaSpoiler": False},
            ],
            "popularity": 12345,
            "favourites": 6789,
            "description": "未来的秋叶原。",
            "duration": 24,
            "source": "VISUAL_NOVEL",
            "coverImage": {
                "extraLarge": "https://example.invalid/al-xl.jpg",
                "large": "https://example.invalid/al-l.jpg",
                "medium": "https://example.invalid/al-m.jpg",
            },
            "siteUrl": "https://anilist.co/anime/9253",
            "studios": {"nodes": [{"name": "White Fox"}]},
        }
    )
    check(
        "AniList 富字段归一化：封面/热度/标签/日期/简介",
        isinstance(norm, dict)
        and norm.get("cover_large") == "https://example.invalid/al-xl.jpg"
        and norm.get("popularity") == 12345
        and norm.get("favourites") == 6789
        and norm.get("start_date") == "2011-04-06"
        and norm.get("end_date") == "2011-09-27"
        and norm.get("start_year") == 2011
        and norm.get("description") == "未来的秋叶原。"
        and "Time Travel" in (norm.get("tags") or [])
        and "Spoiler Tag" not in (norm.get("tags") or [])
        and norm.get("duration") == 24
        and norm.get("source") == "VISUAL_NOVEL",
        str(norm)[:420],
    )
    check(
        "AniList GraphQL 查询请求富字段",
        all(
            field in anilist_mod._MEDIA_FIELDS
            for field in (
                "popularity",
                "favourites",
                "description(",
                "tags {",
                "startDate {",
                "extraLarge",
            )
        ),
        anilist_mod._MEDIA_FIELDS[:300],
    )


def test_rich_card_routes() -> None:
    """放送/本季/推荐/作品/档案/剧集/角色/相关/书架均走独立富卡片。"""
    print("\n[2g] 富卡片路由：所有集合类指令不再回退到通用列表卡")
    main_mod = importlib.import_module(f"{PACKAGE}.main")

    class RichBgm(FakeBgm):
        async def get_episodes(self, subject_id, *, limit=20):
            return [
                {
                    "id": 1,
                    "sort": 1,
                    "name": "第1话 标题",
                    "name_jp": "Episode 1",
                    "airdate": "2011-04-06",
                    "duration": "00:23:40",
                },
                {
                    "id": 2,
                    "sort": 2,
                    "name": "第2话 标题",
                    "name_jp": "Episode 2",
                    "airdate": "2011-04-13",
                    "duration": "00:23:40",
                },
            ]

        async def get_characters(self, subject_id, *, limit=15):
            return [
                {
                    "id": 1,
                    "name": "冈部伦太郎",
                    "relation": "主角",
                    "actors": ["宫野真守"],
                    "image": "https://example.invalid/char1.jpg",
                },
                {
                    "id": 2,
                    "name": "牧濑红莉栖",
                    "relation": "主角",
                    "actors": ["今井麻美"],
                    "image": "https://example.invalid/char2.jpg",
                },
            ]

        async def get_related(self, subject_id, *, limit=12):
            return [
                {
                    "id": 2,
                    "name": "关联作品",
                    "original": "Related Work",
                    "relation": "续集",
                    "type": "动画",
                    "image": "https://example.invalid/rel.jpg",
                }
            ]

        async def get_character(self, character_id):
            return {
                "id": int(character_id),
                "name": "牧濑红莉栖",
                "gender": "女",
                "birthday": "7月25日",
                "blood_type": "O",
                "summary": "未来道具研究所的成员，傲娇的天才少女。",
                "image": "https://example.invalid/character.jpg",
                "url": "https://bgm.tv/character/1",
            }

        async def get_person(self, person_id):
            return {
                "id": int(person_id),
                "name": "花泽香菜",
                "gender": "女",
                "birthday": "1989年2月25日",
                "career": "声优",
                "summary": "日本声优、演员、歌手。",
                "image": "https://example.invalid/person.jpg",
                "url": "https://bgm.tv/person/1",
            }

        async def get_character_subjects(self, character_id, *, limit=20, offset=0):
            return [
                {
                    "id": 12345,
                    "name": "命运石之门",
                    "original": "STEINS;GATE",
                    "type": "动画",
                    "staff": "主角",
                    "eps": "25",
                    "image": "https://example.invalid/work.jpg",
                }
            ]

        async def get_person_subjects(self, person_id, *, limit=20, offset=0):
            return [
                {
                    "id": 12345,
                    "name": "命运石之门",
                    "original": "STEINS;GATE",
                    "type": "动画",
                    "staff": "配音",
                    "eps": "25",
                    "image": "https://example.invalid/work.jpg",
                }
            ]

    cfg = copy.deepcopy(CONFIG)
    cfg["reply"]["render_mode"] = "图片卡片"
    plugin = main_mod.AcgnQueryPlugin(FakeContext(), cfg)
    bgm = RichBgm()
    plugin.bangumi = bgm
    plugin.anilist = FakeAniList()
    captured: list[tuple[str, dict]] = []

    async def fake_render(kind, card, **kwargs):
        captured.append((kind, copy.deepcopy(card)))
        return f"E:/fake/{kind}.jpg"

    async def fake_uri(url, **kwargs):
        return "data:image/jpeg;base64,COVER" if url else ""

    plugin.renderer.render = fake_render
    plugin.renderer.image_uri = fake_uri

    def last(kind):
        return next(card for name, card in reversed(captured) if name == kind)

    def run_cmd(coro):
        captured.clear()
        ev = VEvent(private=True, sender="rich")
        run(_collect(coro(ev)))
        return ev

    ev = run_cmd(lambda event: plugin.cmd_calendar(event, "星期三"))
    card = last("schedule")
    check(
        "放送：独立 schedule 卡片与封面",
        ev.images == ["E:/fake/schedule.jpg"]
        and card.get("single") is True
        and card["days"][0]["items"][0]["cover"].startswith("data:image/jpeg"),
        f"images={ev.images} title={card.get('title')}",
    )

    ev = run_cmd(lambda event: plugin.cmd_season(event, "5"))
    card = last("season")
    check(
        "本季：独立 season 卡片与热度字段",
        ev.images == ["E:/fake/season.jpg"]
        and card["kind"] == "season"
        and len(card["entries"]) == 2
        and card["entries"][0]["title"] == "Season Pick One",
        str(ev.images),
    )

    ev = run_cmd(lambda event: plugin.cmd_recommend(event, "12345"))
    card = last("recommend")
    check(
        "推荐：独立 recommend 卡片、源封面与条目",
        ev.images == ["E:/fake/recommend.jpg"]
        and card["kind"] == "recommend"
        and card["title"] == "喜欢《命运石之门》的人还喜欢"
        and card["source_info"]["cover"].startswith("data:image/jpeg")
        and card["entries"][0]["title"] == "Rec Alpha",
        f"images={ev.images} title={card.get('title')}",
    )

    ev = run_cmd(lambda event: plugin.cmd_works(event, "角色 1"))
    card = last("works")
    check(
        "作品：独立 works 卡片、头像与条目封面",
        ev.images == ["E:/fake/works.jpg"]
        and card["kind"] == "works"
        and card["profile"]["cover"].startswith("data:image/jpeg")
        and card["entries"][0]["cover"].startswith("data:image/jpeg"),
        f"images={ev.images} entries={len(card.get('entries') or [])}",
    )

    ev = run_cmd(lambda event: plugin.cmd_person(event, "角色 1"))
    card = last("entity")
    check(
        "人物/角色档案：独立 entity 卡片与头像",
        ev.images == ["E:/fake/entity.jpg"]
        and card["kind"] == "entity"
        and card["badge"] == "🎭 角色档案"
        and card["cover"].startswith("data:image/jpeg"),
        f"images={ev.images}",
    )

    ev = run_cmd(lambda event: plugin.cmd_episodes(event, "12345"))
    card = last("episodes")
    check(
        "剧集：独立 episodes 卡片与条目头部封面",
        ev.images == ["E:/fake/episodes.jpg"]
        and card["kind"] == "episodes"
        and len(card["entries"]) == 2
        and card["subject"]["cover"].startswith("data:image/jpeg"),
        f"images={ev.images} episodes={len(card.get('entries') or [])}",
    )

    ev = run_cmd(lambda event: plugin.cmd_characters(event, "12345"))
    card = last("characters")
    check(
        "角色：独立 characters 卡片与角色头像",
        ev.images == ["E:/fake/characters.jpg"]
        and card["kind"] == "characters"
        and len(card["entries"]) == 2
        and card["entries"][0]["cover"].startswith("data:image/jpeg")
        and card["entries"][0]["cv"] == "宫野真守",
        f"images={ev.images}",
    )

    ev = run_cmd(lambda event: plugin.cmd_related(event, "12345"))
    card = last("related")
    check(
        "相关：独立 related 卡片、分组与封面",
        ev.images == ["E:/fake/related.jpg"]
        and card["kind"] == "related"
        and card["groups"][0]["items"][0]["cover"].startswith("data:image/jpeg"),
        f"images={ev.images}",
    )

    login_ev = VEvent(private=True, sender="rich")
    run(_collect(plugin.cmd_login(login_ev, "valid-token")))
    ev = run_cmd(lambda event: plugin.cmd_shelf(event, ""))
    card = last("shelf")
    check(
        "书架：独立 shelf 卡片、封面与书籍条目",
        ev.images == ["E:/fake/shelf.jpg"]
        and card["kind"] == "shelf"
        and card["entries"][0]["cover"].startswith("data:image/jpeg")
        and card["title"].endswith("测试员 的书架"),
        f"images={ev.images} title={card.get('title')} entries={len(card.get('entries') or [])}",
    )


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: v1.4 feature tests")
    print("=" * 60)
    test_anilist_unit()
    test_shelf_unit()
    test_real_api_shapes()
    test_concurrency_safety()
    test_group_privacy()
    test_safe_int_parsing()
    test_subscription_scope_unification()
    test_storage_failure_semantics()
    test_digest_content_failure_and_close_race()
    test_collection_continue_after_select()
    test_write_candidate_index_and_cover_defaults()
    test_real_pipeline_multi_yield()
    test_entity_name_search()
    test_webapi_lifecycle_guard()
    test_profile_unit()
    test_commands()
    test_quiz_card_render()
    test_guide_and_compare_upgrade()
    test_rich_card_routes()
    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
