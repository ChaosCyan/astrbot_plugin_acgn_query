"""插件市场规范自检。

对照 AstrBot 官方文档（插件元数据、插件市场 JSON 规范、插件开发原则）检查本插件的
发布合规性：

  * metadata.yaml 必填字段、类型、取值范围与占位符；
  * _conf_schema.json 的字段合法性（类型、slider 适用范围、secret 适用范围）；
  * 敏感信息是否用 secret 遮罩；
  * 是否使用官方不建议的 requests 库；
  * 压缩包体积（< 16MB）与内容（不含 __pycache__ / .git / 开发产物）。

用法：
    python tests/test_market_compliance.py
    python tests/test_market_compliance.py --strict   # 占位符视为失败（发布前用）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_NAME = PLUGIN_ROOT.name

# 官方文档列出的平台适配器 key（ADAPTER_NAME_2_TYPE 的 key）
VALID_PLATFORMS = {
    "aiocqhttp",
    "qq_official",
    "qq_official_webhook",
    "telegram",
    "wecom",
    "wecom_ai_bot",
    "lark",
    "dingtalk",
    "discord",
    "slack",
    "kook",
    "vocechat",
    "weixin_official_account",
    "weixin_oc",
    "satori",
    "misskey",
    "line",
    "matrix",
    "mattermost",
    "webchat",
}

# 官方文档推荐的插件市场分类 ID（plugin-new.md / 插件市场规范 2026-11-25）
VALID_CATEGORIES = {
    "utility",
    "ai_context",
    "entertainment",
    "game",
    "media",
    "productivity",
    "integration",
    "platform_adapter",
    "provider_adapter",
    "other",
}

# 官方文档：配置类型支持 string/text/int/float/bool/object/list/dict/template_list
VALID_SCHEMA_TYPES = {
    "string",
    "text",
    "int",
    "float",
    "bool",
    "object",
    "list",
    "dict",
    "template_list",
    "file",
}

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
REPO_RE = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+/?$")
PLACEHOLDERS = ("your-github-name", "your-name/repo", "example.com")

PASS = 0
FAIL = 0
WARN = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS  {label}")
    else:
        FAIL += 1
        print(f"  FAIL  {label}  {detail}")


def warn(label: str, detail: str = "") -> None:
    global WARN
    WARN += 1
    print(f"  WARN  {label}  {detail}")


def load_metadata() -> dict:
    import yaml

    text = (PLUGIN_ROOT / "metadata.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    return data if isinstance(data, dict) else {}


def test_required_files() -> None:
    print("\n[1] 必需文件")
    for name in (
        "main.py",
        "__init__.py",
        "metadata.yaml",
        "_conf_schema.json",
        "config.schema.json",
        "requirements.txt",
        "README.md",
        "LICENSE",
        "logo.png",
    ):
        check(f"存在 {name}", (PLUGIN_ROOT / name).is_file())
    check("存在 templates/ 目录", (PLUGIN_ROOT / "templates").is_dir())
    for html in (
        "card_subject.html",
        "card_moegirl.html",
        "card_options.html",
        "card_image_search.html",
        "card_schedule.html",
        "card_season.html",
        "card_recommend.html",
        "card_works.html",
        "card_episodes.html",
        "card_characters.html",
        "card_related.html",
        "card_entity.html",
        "card_shelf.html",
        "card_quiz.html",
        "card_digest.html",
        "card_profile.html",
        "card_guide.html",
        "card_compare.html",
    ):
        check(f"存在模板 {html}", (PLUGIN_ROOT / "templates" / html).is_file())
    for name in (
        "views/dashboard/index.html",
        "views/dashboard/app.js",
        "views/dashboard/style.css",
    ):
        check(f"存在插件视图 {name}", (PLUGIN_ROOT / name).is_file())


def test_metadata(strict: bool) -> None:
    print("\n[2] metadata.yaml（官方插件元数据规范）")
    meta = load_metadata()
    check("可被 YAML 解析", bool(meta), "解析结果为空")

    required = ["name", "display_name", "desc", "version", "author", "repo"]
    for key in required:
        check(f"包含必填字段 {key}", bool(str(meta.get(key) or "").strip()))

    name = str(meta.get("name") or "")
    check("name 与目录名一致", name == PLUGIN_NAME, f"{name} != {PLUGIN_NAME}")
    check(
        "name 为 astrbot_plugin_ 前缀的英文标识",
        bool(re.fullmatch(r"astrbot_plugin_[a-z0-9_]+", name)),
        name,
    )

    version = str(meta.get("version") or "")
    check("version 为语义化版本（不带 v 前缀）", bool(SEMVER_RE.match(version)), version)

    author = str(meta.get("author") or "")
    check("author 不含 /（plugin_id 以 / 分隔）", "/" not in author, author)
    check("author 非空且不过长", 1 <= len(author) <= 64, author)

    repo = str(meta.get("repo") or "")
    check("repo 为 GitHub HTTPS 仓库地址", bool(REPO_RE.match(repo)), repo)

    astrbot_version = str(meta.get("astrbot_version") or "")
    if astrbot_version:
        check(
            "astrbot_version 未加 v 前缀",
            not astrbot_version.lstrip().startswith("v"),
            astrbot_version,
        )
        check(
            "astrbot_version 形如 >=4.16 或 >=4.16,<5",
            bool(re.match(r"^[<>=!~^][\d\w.\-,\s<>=!~^]*$", astrbot_version)),
            astrbot_version,
        )

    platforms = meta.get("support_platforms") or []
    check("support_platforms 为列表", isinstance(platforms, list), str(type(platforms)))
    if isinstance(platforms, list):
        unknown = [p for p in platforms if p not in VALID_PLATFORMS]
        check("support_platforms 均为官方 key", not unknown, str(unknown))
        check("support_platforms 无重复", len(platforms) == len(set(platforms)), str(platforms))

    category = str(meta.get("category") or "")
    check("category 为官方推荐分类 ID", category in VALID_CATEGORIES, category)

    views = meta.get("views") or []
    check("views 为列表", isinstance(views, list), str(type(views)))
    if isinstance(views, list):
        dashboard = next(
            (v for v in views if isinstance(v, dict) and v.get("name") == "dashboard"), None
        )
        check("声明了 dashboard 视图", dashboard is not None, str(views))
        if dashboard:
            check("dashboard target 为 plugin_page", dashboard.get("target") == "plugin_page")
            check("dashboard 有 title", bool(str(dashboard.get("title") or "").strip()))

    raw_text = (PLUGIN_ROOT / "metadata.yaml").read_text(encoding="utf-8")
    check(
        "version 用引号包裹为字符串（官方建议）",
        bool(re.search(r'^version:\s*["\']', raw_text, re.M)),
    )

    tags = meta.get("tags") or []
    check("tags 为字符串列表", isinstance(tags, list) and all(isinstance(t, str) for t in tags))
    check("tags 数量精简（<= 8）", len(tags) <= 8, str(len(tags)))
    check(
        "tags 无空项/首尾空白/重复",
        all(t.strip() == t and t for t in tags) and len(tags) == len(set(tags)),
        str(tags),
    )

    short = str(meta.get("short_desc") or "")
    check("short_desc 一句话（<= 50 字）", 0 < len(short) <= 50, f"{len(short)} 字")

    desc = str(meta.get("desc") or "")
    check("desc 简洁（30–120 字）", 30 <= len(desc.strip()) <= 120, f"{len(desc)} 字")
    check(
        "desc 不含版本历史/更新日志",
        not re.search(r"v\d+\.\d+", desc) and "CHANGELOG" not in desc.upper(),
        desc[:80],
    )
    check(
        "desc 为单段纯文本（无 Markdown 反引号）",
        "`" not in desc and "\n" not in desc.strip(),
        desc[:80],
    )
    check(
        "tags/简介覆盖追番/动漫/动画/QQ机器人并强调免 Key",
        {"追番", "动漫", "动画", "QQ机器人"} <= set(tags)
        and "追番" in desc
        and "动漫" in desc
        and "指令模式无需 LLM / API Key" in desc,
        str(tags),
    )

    text = (PLUGIN_ROOT / "metadata.yaml").read_text(encoding="utf-8")
    hits = [p for p in PLACEHOLDERS if p in text]
    if hits:
        if strict:
            check("无未替换的占位符", False, str(hits))
        else:
            warn("存在占位符，发布前必须替换（--strict 会失败）", str(hits))
    else:
        check("无未替换的占位符", True)


def test_conf_schema() -> None:
    print("\n[3] config.schema.json / _conf_schema.json（配置 schema 规范）")
    schema = json.loads((PLUGIN_ROOT / "config.schema.json").read_text(encoding="utf-8"))
    legacy = json.loads((PLUGIN_ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    check("config.schema.json 为合法 JSON 且是对象", isinstance(schema, dict))
    check("新旧 schema 内容一致（旧版本仍读 _conf_schema.json）", schema == legacy)

    problems: list[str] = []
    secrets_ok: list[str] = []

    def walk(node: dict, path: str) -> None:
        if not isinstance(node, dict):
            return
        items = node.get("items")
        if isinstance(items, dict) and items:
            for key, sub in items.items():
                walk(sub, f"{path}.{key}" if path else key)
            # 分组本身也可能有 description/type
        if "type" in node:
            if node["type"] not in VALID_SCHEMA_TYPES:
                problems.append(f"{path}: 非法 type={node['type']}")
            if not str(node.get("description") or "").strip():
                problems.append(f"{path}: 缺少 description")
            if "slider" in node:
                slider = node.get("slider") or {}
                if node["type"] not in ("int", "float"):
                    problems.append(f"{path}: slider 只能用于 int/float")
                if not all(k in slider for k in ("min", "max", "step")):
                    problems.append(f"{path}: slider 缺少 min/max/step")
                elif slider["min"] > slider["max"]:
                    problems.append(f"{path}: slider min > max")
            if node.get("secret") and node["type"] not in ("string", "list"):
                problems.append(f"{path}: secret 只能用于 string/list")
            # 敏感字段必须 secret
            if re.search(r"password|token|secret|api_key|apikey", path, re.I):
                if not node.get("secret"):
                    problems.append(f"{path}: 敏感字段建议设置 secret: true")
                else:
                    secrets_ok.append(path)

    walk(schema, "")
    check("所有配置项类型合法", not [p for p in problems if "非法 type" in p], str(problems))
    check(
        "所有配置项有 description", not [p for p in problems if "description" in p], str(problems)
    )
    check("slider 用法合法", not [p for p in problems if "slider" in p], str(problems))
    check("secret 用法合法", not [p for p in problems if "secret" in p], str(problems))
    check("敏感字段已加 secret", not [p for p in problems if "敏感字段" in p], str(problems))
    if secrets_ok:
        print(f"        已遮罩字段: {', '.join(secrets_ok)}")

    # 关键配置项存在（文档/README 中承诺的）
    flat = json.dumps(schema, ensure_ascii=False)
    for key in ("proxy", "timeout", "bangumi_api_base", "moegirl_api_base", "render_mode"):
        check(f"包含配置项 {key}", f'"{key}"' in flat)


def test_i18n() -> None:
    print("\n[4b] 国际化 .astrbot-plugin/i18n（官方插件国际化）")
    i18n_dir = PLUGIN_ROOT / ".astrbot-plugin" / "i18n"
    check("存在 .astrbot-plugin/i18n 目录", i18n_dir.is_dir())
    en = i18n_dir / "en-US.json"
    check("存在 en-US.json", en.is_file())
    if not en.is_file():
        return
    try:
        data = json.loads(en.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        check("en-US.json 可解析", False, str(exc))
        return
    meta = data.get("metadata") or {}
    for key in ("display_name", "short_desc", "desc"):
        check(f"en-US metadata.{key} 非空", bool(str(meta.get(key) or "").strip()))
    en_short = str(meta.get("short_desc") or "")
    en_desc = str(meta.get("desc") or "")
    check(
        "en-US metadata.short_desc 简洁（<= 100 字符）",
        0 < len(en_short) <= 100,
        f"{len(en_short)} 字符",
    )
    check(
        "en-US metadata.desc 简洁（<= 300 字符）", 30 <= len(en_desc) <= 300, f"{len(en_desc)} 字符"
    )
    check(
        "en-US metadata 不同步版本历史",
        not re.search(r"v\d+\.\d+", en_desc) and "v1.4" not in en_short,
        en_desc[:80],
    )
    cfg = data.get("config") or {}
    schema = json.loads((PLUGIN_ROOT / "config.schema.json").read_text(encoding="utf-8"))
    missing: list[str] = []
    for group, gv in schema.items():
        if isinstance(gv, dict) and isinstance(gv.get("items"), dict):
            if group not in cfg:
                missing.append(group)
            for key in gv["items"]:
                if key not in (cfg.get(group) or {}):
                    missing.append(f"{group}.{key}")
        elif group not in cfg:
            missing.append(group)
    check("en-US 配置文案覆盖 schema 全部配置项", not missing, str(missing))


def test_dev_principles() -> None:
    print("\n[4] 开发原则（官方文档）")
    offenders: list[str] = []
    for path in PLUGIN_ROOT.rglob("*.py"):
        if "__pycache__" in path.parts or "_preview" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"^\s*(import|from)\s+requests\b", text, re.M):
            offenders.append(str(path.relative_to(PLUGIN_ROOT)))
    check("未使用 requests（应使用 aiohttp/httpx）", not offenders, str(offenders))

    check("LICENSE 为 MIT", "MIT" in (PLUGIN_ROOT / "LICENSE").read_text(encoding="utf-8"))
    changelog = PLUGIN_ROOT / "CHANGELOG.md"
    check("存在 CHANGELOG.md", changelog.is_file())
    if changelog.is_file():
        meta_version = str(load_metadata().get("version") or "")
        check(
            "CHANGELOG 顶部版本与 metadata 一致",
            f"[{meta_version}]" in changelog.read_text(encoding="utf-8"),
            meta_version,
        )

    req = (PLUGIN_ROOT / "requirements.txt").read_text(encoding="utf-8").strip()
    check("requirements.txt 仅列出必要依赖", "requests" not in req, req)


def test_changelog_style() -> None:
    print("\n[4c] CHANGELOG 书写规范（仅功能/修复、精简）")
    path = PLUGIN_ROOT / "CHANGELOG.md"
    check("存在 CHANGELOG.md", path.is_file())
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    check("CHANGELOG 整体精简（<= 10000 字符）", 1000 <= len(text) <= 10000, f"{len(text)} 字符")
    banned = [
        "用户反馈",
        "按作者要求",
        "按反馈",
        "对照",
        "参考",
        "核对",
        "审计",
        "考察",
        "本次",
        "验证",
        "测试",
        "离线",
        "E2E",
        "ruff",
        "严格合规",
        "CI",
        "README",
        "GitHub",
        "topics",
        "代码块",
        "文档",
        "徽标",
    ]
    hits = [word for word in banned if word in text]
    check("CHANGELOG 不含过程/调研/验证类元信息", not hits, str(hits))
    check(
        "CHANGELOG 无验证/测试/文档/调研小节",
        not re.search(r"(?m)^###\s*(验证|测试|文档|对比|参考|审计|调研)", text),
    )
    parts = re.split(r"(?m)^(?=## \[)", text)[1:]
    check(
        "CHANGELOG 最新条目精简（<= 800 字符）",
        bool(parts) and len(parts[0]) <= 800,
        str(len(parts[0]) if parts else 0),
    )
    check(
        "CHANGELOG 各版本条目长度合理（<= 1200 字符）",
        bool(parts) and all(len(part) <= 1200 for part in parts),
        str(max((len(part) for part in parts), default=0)),
    )


def test_dashboard_assets() -> None:
    print("\n[4d] 控制台装饰素材与体积")
    dashboard = PLUGIN_ROOT / "views" / "dashboard"
    assets = dashboard / "assets"
    check("控制台素材目录存在", assets.is_dir())
    if not assets.is_dir():
        return
    files = sorted(path for path in assets.iterdir() if path.is_file())
    names = [path.name for path in files]
    expected = [
        "brand-logo.png",
        "console-hero.jpg",
        "mascot-accounts.png",
        "mascot-config.png",
        "mascot-overview.png",
        "mascot-subscriptions.png",
        "mascot-tip.png",
    ]
    check("素材仅含品牌 Logo、主视觉与 5 张 Q 版", names == expected, str(names))
    total = sum(path.stat().st_size for path in files)
    check("素材总量 <= 200 KiB", total <= 200 * 1024, f"{total} bytes")
    check(
        "主视觉 JPEG <= 120 KiB",
        (assets / "console-hero.jpg").is_file()
        and (assets / "console-hero.jpg").stat().st_size <= 120 * 1024,
    )
    check(
        "Q 版 PNG 单张 <= 32 KiB",
        all(
            (assets / name).is_file() and (assets / name).stat().st_size <= 32 * 1024
            for name in expected
            if name.startswith("mascot-")
        ),
    )
    check(
        "品牌 Logo 缩略图 <= 32 KiB",
        (assets / "brand-logo.png").is_file()
        and (assets / "brand-logo.png").stat().st_size <= 32 * 1024,
    )
    referenced = set(
        re.findall(
            r"assets/([\w.-]+)",
            (dashboard / "index.html").read_text(encoding="utf-8")
            + (dashboard / "style.css").read_text(encoding="utf-8"),
        )
    )
    check(
        "页面引用的装饰素材均存在",
        referenced and referenced <= set(names),
        str(sorted(referenced)),
    )


def test_zip() -> None:
    print("\n[5] 发布压缩包")
    zips = sorted(PLUGIN_ROOT.parent.glob(f"{PLUGIN_NAME}*.zip"))
    if not zips:
        warn("未找到压缩包（发布前用发布脚本生成）", str(PLUGIN_ROOT.parent))
        return
    target = zips[0]
    size = target.stat().st_size
    check("压缩包 < 16MB", size < 16 * 1024 * 1024, f"{size / 1024 / 1024:.2f} MB")

    with zipfile.ZipFile(target) as zf:
        check("压缩包完整", zf.testzip() is None)
        names = zf.namelist()
    bad = [
        n
        for n in names
        if "__pycache__" in n
        or "/.git/" in n
        or "/.venv/" in n
        or "/tests/_preview/" in n
        or n.endswith(".pyc")
        or n.endswith(".DS_Store")
    ]
    check("不含缓存/开发产物", not bad, str(bad[:5]))
    check(
        "发布包不携带预览截图（截图仅保留在仓库）",
        not any("/docs/screenshots/" in name for name in names),
    )
    check("包含 metadata.yaml", any(n.endswith("/metadata.yaml") for n in names))
    check(
        "包含 4 套模板",
        sum(1 for n in names if re.search(r"/templates/card_\w+\.html$", n)) >= 4,
        str([n for n in names if "templates/" in n]),
    )
    check("包含 logo.png", any(n.endswith("/logo.png") for n in names))
    check("包含 LICENSE", any(n.endswith("/LICENSE") for n in names))
    check("包含 config.schema.json", any(n.endswith("/config.schema.json") for n in names))
    check(
        "包含 i18n en-US.json",
        any(n.endswith("/.astrbot-plugin/i18n/en-US.json") for n in names),
        str([n for n in names if "i18n" in n]),
    )


def main() -> int:
    global FAIL
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true", help="占位符视为失败（发布前使用）")
    args = parser.parse_args()

    print("=" * 60)
    print("astrbot_plugin_acgn_query :: 插件市场上架规范自检")
    print(f"插件目录: {PLUGIN_ROOT}")
    print("=" * 60)

    test_required_files()
    test_metadata(strict=args.strict)
    test_conf_schema()
    test_i18n()
    test_changelog_style()
    test_dev_principles()
    test_dashboard_assets()
    test_zip()

    print("\n" + "=" * 60)
    print(f"RESULT: {PASS} passed, {FAIL} failed, {WARN} warnings")
    print("=" * 60)
    if WARN and args.strict:
        FAIL += 1
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
