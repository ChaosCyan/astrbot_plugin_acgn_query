"""Tool-construction test: mirrors AstrBot's FunctionTool contract.

Verifies, without AstrBot installed, that:
  * the pydantic FunctionTool base reproduces AstrBot's ToolSchema validator
  * every tool's `parameters` passes jsonschema Draft202012 META_SCHEMA validation
  * tools are constructible via the same keyword style used at runtime
  * `run()` signatures match the executor convention run(event, **tool_args)

Usage:
    python tests/test_tools_contract.py
"""

from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
# Import as a package (the way AstrBot loads plugins) so that relative imports
# like `from ..core import ...` inside tools/acgn.py resolve correctly.
PARENT = PLUGIN_ROOT.parent
if str(PARENT) not in sys.path:
    sys.path.insert(0, str(PARENT))
PACKAGE = PLUGIN_ROOT.name

# ------------------------------------------------- stubs for the astrbot package
if "astrbot" not in sys.modules:
    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    core = types.ModuleType("astrbot.core")
    agent = types.ModuleType("astrbot.core.agent")
    tool_mod = types.ModuleType("astrbot.core.agent.tool")
    event_mod = types.ModuleType("astrbot.api.event")

    class _Logger:
        def info(self, msg, *a, **k):
            print(f"[INFO] {msg}")

        def warning(self, msg, *a, **k):
            print(f"[WARN] {msg}")

        def error(self, msg, *a, **k):
            print(f"[ERROR] {msg}")

        def debug(self, msg, *a, **k):
            pass

    # Mirror AstrBot's real definition (pydantic dataclass + jsonschema validator)
    import jsonschema
    from pydantic import model_validator
    from pydantic.dataclasses import dataclass as pdataclass

    @pdataclass
    class ToolSchema:
        name: str
        description: str
        parameters: dict[str, Any]

        @model_validator(mode="after")
        def validate_parameters(self) -> ToolSchema:
            jsonschema.validate(self.parameters, jsonschema.Draft202012Validator.META_SCHEMA)
            return self

    @pdataclass
    class FunctionTool(ToolSchema):
        handler: Any = None
        handler_module_path: str | None = None
        active: bool = True
        is_background_task: bool = False

        async def call(self, context, **kwargs):
            raise NotImplementedError

    tool_mod.FunctionTool = FunctionTool
    tool_mod.ToolSchema = ToolSchema

    class AstrMessageEvent:  # minimal stand-in
        def __init__(self, text: str = ""):
            self.message_str = text

    event_mod.AstrMessageEvent = AstrMessageEvent

    # filter: attributes on the *class body* are evaluated at import time, so a
    # permissive namespace that supports nested command groups is enough.
    def _passthrough(*args, **kwargs):
        def deco(fn):
            return fn

        return deco

    def _group_deco(*args, **kwargs):
        def deco(fn):
            fn.command = _passthrough
            fn.group = _group_deco
            fn.command_group = _group_deco
            return fn

        return deco

    event_mod.filter = types.SimpleNamespace(
        command=_passthrough,
        command_group=_group_deco,
        permission_type=_passthrough,
        event_message_type=_passthrough,
        regex=_passthrough,
        custom_filter=_passthrough,
        EventMessageType=types.SimpleNamespace(ALL=0),
        PermissionType=types.SimpleNamespace(ADMIN=0),
    )

    class AstrBotConfig(dict):
        def save_config(self) -> None:
            pass

    class Star:
        def __init__(self, context=None):
            self.context = context

        async def text_to_image(self, text, return_url=True):
            return "http://example.invalid/x.png"

        async def html_render(self, tmpl=None, data=None, return_url=True, options=None):
            """模拟 AstrBot 的图片渲染：写一个真实文件并返回本地路径。"""
            import hashlib
            import os
            import tempfile

            payload = f"{tmpl}{data}{options}".encode("utf-8", errors="replace")
            digest = hashlib.md5(payload).hexdigest()[:12]
            path = os.path.join(tempfile.gettempdir(), f"acgn_fake_render_{digest}.png")
            with open(path, "wb") as handle:
                handle.write(b"\x89PNG\r\n\x1a\n" + b"0" * 4096)
            return path

    star_mod = types.ModuleType("astrbot.api.star")
    star_mod.Context = type("Context", (), {})
    star_mod.Star = Star

    msg_comp = types.ModuleType("astrbot.api.message_components")

    class Plain:
        def __init__(self, text=""):
            self.text = text

    class Image:
        def __init__(self, file: str = "", url: str = "", path: str = ""):
            self.file = file
            self.url = url
            self.path = path

        @classmethod
        def fromFileSystem(cls, path: str, **_kwargs) -> Image:
            return cls(file=f"file:///{path}", path=path)

        @classmethod
        def fromURL(cls, url: str, **_kwargs) -> Image:
            return cls(file=url, url=url)

        @classmethod
        def fromBytes(cls, data: bytes, **_kwargs) -> Image:
            return cls(file=f"base64://{len(data)}")

    msg_comp.Plain = Plain
    msg_comp.Image = Image

    cmd_filter = types.ModuleType("astrbot.core.star.filter.command")

    class GreedyStr(str):
        pass

    cmd_filter.GreedyStr = GreedyStr

    api.AstrBotConfig = AstrBotConfig
    api.logger = _Logger()
    astrbot.api = api
    sys.modules.update(
        {
            "astrbot": astrbot,
            "astrbot.api": api,
            "astrbot.api.star": star_mod,
            "astrbot.api.message_components": msg_comp,
            "astrbot.core": core,
            "astrbot.core.agent": agent,
            "astrbot.core.agent.tool": tool_mod,
            "astrbot.api.event": event_mod,
            "astrbot.core.star": types.ModuleType("astrbot.core.star"),
            "astrbot.core.star.filter": types.ModuleType("astrbot.core.star.filter"),
            "astrbot.core.star.filter.command": cmd_filter,
        }
    )

# the plugin imports `from astrbot.core.agent.tool import FunctionTool`
import importlib  # noqa: E402

_pkg_core_http = importlib.import_module(f"{PACKAGE}.core.http")
_pkg_core_bgm = importlib.import_module(f"{PACKAGE}.core.bangumi")
_pkg_core_moe = importlib.import_module(f"{PACKAGE}.core.moegirl")
_pkg_tools = importlib.import_module(f"{PACKAGE}.tools.acgn")

HttpClient = _pkg_core_http.HttpClient
BangumiClient = _pkg_core_bgm.BangumiClient
MoegirlClient = _pkg_core_moe.MoegirlClient
ToolContext = _pkg_tools.ToolContext
build_tools = _pkg_tools.build_tools

PASS = 0
FAIL = 0


class _CallContext:
    """最小 ContextWrapper：FunctionTool.call(context) 只需要 context.context.event。"""

    def __init__(self, event):
        self.event = event
        self.context = self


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
    print("astrbot_plugin_acgn_query :: tool contract tests")
    print("=" * 60)

    http = HttpClient()
    ctx = ToolContext(
        bangumi=BangumiClient(http),
        moegirl=MoegirlClient(http),
        bangumi_enabled=True,
        moegirl_enabled=True,
    )

    print("\n[1] build_tools with both sources enabled")
    tools = build_tools(ctx)
    check("tool count == 9", len(tools) == 9, str(len(tools)))
    names = [t.name for t in tools]
    print("    tools:", ", ".join(names))
    for expected in [
        "moegirl_search",
        "moegirl_article",
        "bangumi_search",
        "bangumi_subject",
        "bangumi_episodes",
        "bangumi_characters",
        "bangumi_related",
        "bangumi_calendar",
        "bangumi_person",
    ]:
        check(f"has {expected}", expected in names)

    print("\n[2] pydantic/jsonschema validation already ran during construction")
    for tool in tools:
        schema = tool.parameters
        props = schema.get("properties") or {}
        required = schema.get("required", [])
        ok_required = all(item in props for item in required)
        check(
            f"{tool.name}: schema sane",
            schema.get("type") == "object" and isinstance(props, dict) and ok_required,
            f"required={required}",
        )
        # NOTE: handlers intentionally give every argument a default so that a
        # model omitting an argument cannot trigger a TypeError; required-ness is
        # enforced by the JSON schema, not by the Python signature.
        check(f"{tool.name}: has description", bool(tool.description.strip()))

    print("\n[3] handler is callable and its params cover the declared schema")
    import functools
    import inspect

    for tool in tools:
        check(f"{tool.name}: has handler", callable(tool.tool_handler))
        # tool_handler signature: (ctx, event, **args); 通过 call() 由执行器调用
        func = tool.tool_handler
        sig = inspect.signature(func)
        params = list(sig.parameters)
        check(
            f"{tool.name}: handler signature (ctx, event, ...)",
            len(params) >= 2 and params[0] == "ctx" and params[1] == "event",
            str(params),
        )
        declared = set((tool.parameters.get("properties") or {}).keys())
        actual = set(params[2:])
        # every declared param must be accepted by the handler
        check(
            f"{tool.name}: declared params accepted by handler",
            declared <= actual,
            f"declared-not-in-handler={declared - actual}",
        )
        # required params are enforced by the schema; handlers may still default
        # them defensively, so we only assert they are accepted.
        required = set(tool.parameters.get("required", []))
        check(
            f"{tool.name}: required params accepted",
            required <= actual,
            str(required - actual),
        )

    print("\n[4] disabled sources drop their tools")
    only_bgm = build_tools(
        ToolContext(
            bangumi=BangumiClient(HttpClient()), bangumi_enabled=True, moegirl_enabled=False
        )
    )
    check(
        "moegirl disabled -> no moegirl tools",
        all(not t.name.startswith("moegirl") for t in only_bgm),
    )
    only_moe = build_tools(
        ToolContext(
            moegirl=MoegirlClient(HttpClient()), bangumi_enabled=False, moegirl_enabled=True
        )
    )
    check(
        "bangumi disabled -> no bangumi tools",
        all(not t.name.startswith("bangumi") for t in only_moe),
    )

    print("\n[5] guard rails return friendly errors instead of raising")

    class _Ev:
        message_str = ""

    async def guarded() -> None:
        # a tool bound to a context without any client must refuse politely
        bare_ctx = ToolContext()
        bare_tools = build_tools(bare_ctx)
        t = next(x for x in bare_tools if x.name == "moegirl_search")
        out = await t.call(_CallContext(_Ev()), keyword="test")
        check("unbound client returns message", isinstance(out, str) and "关闭" in out, out)

        t2 = next(t for t in tools if t.name == "moegirl_article")
        out2 = await t2.call(_CallContext(_Ev()), title="")
        check("empty title handled", isinstance(out2, str) and "请提供" in out2, out2)

        t3 = next(t for t in tools if t.name == "bangumi_subject")
        out3 = await t3.call(_CallContext(_Ev()), subject_id=0, name="")
        check("missing args handled", "需要提供" in out3, out3)

        t4 = next(t for t in tools if t.name == "bangumi_person")
        out4 = await t4.call(_CallContext(_Ev()), id=0)
        check("missing id handled", "请提供" in out4, out4)

        # missing title must not raise even when a client exists
        t5 = next(t for t in tools if t.name == "moegirl_search")
        out5 = await t5.call(_CallContext(_Ev()), keyword="")
        check("empty keyword handled", "请提供" in out5, out5)

    asyncio.run(guarded())

    print("\n[6] 新功能：信息框字段进工具、人物/角色作品进工具")

    class FakeMoeClient:
        async def get_page_resolved(self, title, **kwargs):
            return {
                "title": "一方通行",
                "content": "一方通行是《魔法禁书目录》的登场角色。",
                "sections": ["人物介绍"],
                "url": "https://zh.moegirl.org.cn/一方通行",
                "truncated": False,
                "full_length": 22,
            }

        async def get_wiki_facts(self, title):
            return {
                "basic": [{"label": "本名", "value": "姓是两个字，名是三个字"}],
                "extra": [{"label": "能力", "value": "一方通行"}],
                "extra_title": "学园都市-书库：资料",
            }

    class FakeBangumiClient:
        async def get_person(self, person_id):
            return {
                "id": 200,
                "name": "佐藤卓哉",
                "url": "https://bgm.tv/person/200",
                "summary": "动画监督。",
            }

        async def get_person_subjects(self, person_id, *, limit=20):
            return [
                {
                    "id": 3621,
                    "name": "魔神坛斗士",
                    "type": "动画",
                    "staff": "补间动画",
                }
            ]

        async def get_character(self, character_id):
            return {"id": 12392, "name": "冈部伦太郎", "url": "https://bgm.tv/character/12392"}

        async def get_character_subjects(self, character_id, *, limit=20):
            return [{"id": 3154, "name": "命运石之门", "type": "游戏", "staff": "主角"}]

    async def new_features() -> None:
        ctx2 = ToolContext(
            bangumi=FakeBangumiClient(),
            moegirl=FakeMoeClient(),
            bangumi_enabled=True,
            moegirl_enabled=True,
        )
        tools2 = build_tools(ctx2)
        moe_article = next(t for t in tools2 if t.name == "moegirl_article")
        out = await moe_article.call(_CallContext(_Ev()), title="一方通行")
        check(
            "moegirl_article 注入基本信息",
            "【基本信息】" in out and "本名：姓是两个字" in out,
            out[:160],
        )
        check(
            "moegirl_article 注入资料表",
            "【学园都市-书库：资料】" in out and "能力：一方通行" in out,
        )
        check("moegirl_article 保留正文", "一方通行是《魔法禁书目录》的登场角色。" in out)

        person_tool = next(t for t in tools2 if t.name == "bangumi_person")
        out2 = await person_tool.call(_CallContext(_Ev()), id=200, kind="person")
        check(
            "bangumi_person 附带人物参与作品",
            "人物参与作品：佐藤卓哉" in out2 and "魔神坛斗士" in out2,
            out2[:200],
        )
        out3 = await person_tool.call(_CallContext(_Ev()), id=12392, kind="character")
        check(
            "bangumi_person 附带角色登场作品",
            "角色登场作品：冈部伦太郎" in out3 and "命运石之门" in out3,
            out3[:200],
        )

    asyncio.run(new_features())

    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
