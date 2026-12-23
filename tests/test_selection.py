"""Offline tests for the multi-candidate selection flow."""

from __future__ import annotations

import json
import sys
import time
import types
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

if "astrbot" not in sys.modules:
    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")

    class _Logger:
        def info(self, msg, *a, **k):
            pass

        def warning(self, msg, *a, **k):
            pass

        def error(self, msg, *a, **k):
            pass

        def debug(self, msg, *a, **k):
            pass

    api.logger = _Logger()
    astrbot.api = api
    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api

from core.selection import (  # noqa: E402
    KIND_BANGUMI_SUBJECT,
    KIND_MOEGIRL_PAGE,
    SelectionItem,
    SelectionStore,
    SessionState,
    format_option_list,
)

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


def main() -> int:
    print("=" * 60)
    print("astrbot_plugin_acgn_query :: selection tests")
    print("=" * 60)

    print("\n[1] remember / select / current")
    store = SelectionStore(ttl=900)
    items = [
        SelectionItem(
            id=10380, title="命运石之门", subtitle="动画 ｜ 2011-04-06", kind=KIND_BANGUMI_SUBJECT
        ),
        SelectionItem(id=101788, title="神圣之门", subtitle="游戏", kind=KIND_BANGUMI_SUBJECT),
        SelectionItem(id=9757, title="御坂美琴", subtitle="", kind=KIND_MOEGIRL_PAGE),
    ]
    state = store.remember("umo:1", items, source="Bangumi", keyword="石头门")
    check("items stored", len(state.items) == 3)
    check("no current yet", state.current is None)
    check("keyword kept", state.keyword == "石头门")

    picked = store.select("umo:1", 2)
    check("select returns item", picked is not None and picked.id == 101788, str(picked))
    check("current updated", store.get("umo:1").current.id == 101788)
    check("current_index", store.get("umo:1").current_index == 2)

    check("select out of range", store.select("umo:1", 99) is None)
    check("select zero rejected", store.select("umo:1", 0) is None)
    check("select negative rejected", store.select("umo:1", -1) is None)

    print("\n[2] session isolation")
    check("other scope empty", store.get("umo:2") is None)
    store.remember("umo:2", [items[0]], source="Bangumi", keyword="x")
    check("scope 1 untouched", store.get("umo:1").current.id == 101788)
    check("scope 2 has its own", store.get("umo:2").current is None)

    print("\n[3] remember replaces previous state")
    store.remember("umo:1", [items[2]], source="萌娘百科", keyword="御坂")
    state1 = store.get("umo:1")
    check("list replaced", len(state1.items) == 1)
    check("current reset", state1.current is None and state1.current_index == 0)
    check("source replaced", state1.source == "萌娘百科")

    print("\n[4] set_current (explicit ID path)")
    store.set_current("umo:3", SelectionItem(id=10380, title="命运石之门"))
    check("current set", store.get("umo:3").current.id == 10380)
    check("items empty is fine", store.get("umo:3").items == [])

    print("\n[5] TTL expiry")
    short = SelectionStore(ttl=60)
    short.remember("s", items)
    # simulate expiry by rewinding updated_at
    short.get("s").updated_at -= 120
    check("expired scope pruned", short.get("s") is None)

    print("\n[6] max_sessions eviction")
    tiny = SelectionStore(ttl=900, max_sessions=4)
    for i in range(10):
        # 先设置时间戳再写入，避免插入即被淘汰
        tiny._states[f"u{i}"] = SessionState(items=[items[0]], updated_at=time.monotonic() + i)
        tiny._enforce_limit()
    check("session count bounded", tiny.size <= 4, str(tiny.size))
    check("newest kept", tiny.get("u9") is not None)
    check("oldest evicted", tiny.get("u0") is None)

    print("\n[7] clear")
    store.clear("umo:1")
    check("cleared", store.get("umo:1") is None)

    print("\n[7b] export_state / restore_state（重启后继续使用候选）")
    store.remember("persist", items, source="Bangumi", keyword="石头门")
    store.select("persist", 2)
    payload = store.export_state("persist")
    check(
        "导出包含全部字段",
        payload is not None and len(payload["items"]) == 3 and payload["current"]["id"] == 101788,
    )
    # 经过 JSON 往返（真实 storage 会序列化）
    payload = json.loads(json.dumps(payload, ensure_ascii=False))
    restarted = SelectionStore(ttl=900)
    check("恢复成功", restarted.restore_state("persist", payload) is True)
    restored = restarted.get("persist")
    check("恢复 items", restored is not None and len(restored.items) == 3)
    check("恢复 keyword/source", restored.keyword == "石头门" and restored.source == "Bangumi")
    check("恢复当前选择", restored.current is not None and restored.current.id == 101788)
    check("恢复 current_index", restored.current_index == 2)
    check("恢复后仍可再次选择", restarted.select("persist", 3).id == 9757)
    check("导出不存在的 scope 返回 None", store.export_state("nope") is None)
    old = dict(payload)
    old["saved_at"] = time.time() - 10000
    check("过期快照拒绝恢复", SelectionStore(ttl=60).restore_state("old", old) is False)
    check("非法快照安全拒绝", restarted.restore_state("bad", "not-a-dict") is False)

    print("\n[8] format_option_list")
    text = format_option_list(items, keyword="石头门", source="Bangumi", max_items=10)
    check("has header", "匹配到 3 个条目" in text, text[:60])
    check("numbered", "1. 命运石之门" in text)
    check("has subtitle", "动画 ｜ 2011-04-06" in text)
    check("has select hint", "/acgn select" in text, text[-80:])
    check("has id hint", "/acgn subject" in text)

    truncated = format_option_list(items, keyword="k", source="s", max_items=2)
    check("truncation notice", "还有 1 条未显示" in truncated, truncated)
    check("hides item 3", "3. 御坂美琴" not in truncated)

    empty = format_option_list([], keyword="不存在", source="Bangumi")
    check("empty message", "没有找到" in empty)

    print("\n[9] SelectionItem.display")
    check(
        "display joins",
        items[0].display() == "命运石之门 ｜ 动画 ｜ 2011-04-06",
        items[0].display(),
    )
    check("display without subtitle", SelectionItem(title="X").display() == "X")

    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
