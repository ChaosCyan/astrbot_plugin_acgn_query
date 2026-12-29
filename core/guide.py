"""图文使用指南内容（`/冻鳗`、`/冻鳗 指南`）。

内容按主题分组，供 ``cards.guide_card`` 与 ``templates/card_guide.html`` 渲染。
只依赖标准库，方便离线测试直接校验命令覆盖。
"""

from __future__ import annotations

from typing import Any

from .utils import to_text

_ZH_STEPS = [
    {"icon": "🔍", "title": "搜索作品", "cmd": "/冻鳗 番组 <作品名>"},
    {"icon": "🧾", "title": "选择候选", "cmd": "/冻鳗 选择 <序号>"},
    {"icon": "📖", "title": "查看详情", "cmd": "/冻鳗 条目 / 剧集 / 角色"},
    {"icon": "✨", "title": "发现更多", "cmd": "/冻鳗 对比 / 推荐 / 以图搜番"},
]

_ZH_SECTIONS = [
    {
        "icon": "🔍",
        "title": "搜索与选择",
        "tone": "pink",
        "items": [
            {"cmd": "/冻鳗 搜索 <关键词>", "desc": "同时搜索萌娘百科与 Bangumi"},
            {"cmd": "/冻鳗 番组 <关键词>", "desc": "只搜 Bangumi；可加 --类型 / --排序 / --数量"},
            {
                "cmd": "/冻鳗 动画|书籍|游戏|音乐|三次元 <关键词>",
                "desc": "按分类直达；同样支持排序与数量",
            },
            {"cmd": "/冻鳗 萌娘 <关键词>", "desc": "只搜萌娘百科（标题前缀匹配）"},
            {"cmd": "/冻鳗 选择 <序号>  ·  /冻鳗 列表", "desc": "选择候选条目 / 重看候选清单"},
        ],
    },
    {
        "icon": "📚",
        "title": "详情与人物",
        "tone": "blue",
        "items": [
            {"cmd": "/冻鳗 条目 [ID|名称]", "desc": "作品详情：评分、简介、剧集、角色、制作"},
            {"cmd": "/冻鳗 剧集 [ID|名称] [集数]", "desc": "完整分集列表"},
            {"cmd": "/冻鳗 角色 <作品名>", "desc": "作品角色与声优表；输入角色名则搜萌娘百科"},
            {"cmd": "/冻鳗 相关 [ID|名称]", "desc": "关联作品（前作 / 续作 / 同系列）"},
            {"cmd": "/冻鳗 放送 [星期]", "desc": "每日放送表（如 星期三 / 3）"},
            {
                "cmd": "/冻鳗 人物 [角色] <名称|ID>",
                "desc": "人物 / 角色资料；按名称查询走萌娘百科",
            },
            {
                "cmd": "/冻鳗 作品 [角色] <名称|ID> [数量]",
                "desc": "人物参与作品 / 角色登场作品",
            },
            {"cmd": "/冻鳗 萌百 [条目名]", "desc": "萌娘百科正文；可加 --章节 / --简介"},
        ],
    },
    {
        "icon": "✨",
        "title": "发现与互动",
        "tone": "violet",
        "items": [
            {
                "cmd": "/冻鳗 对比 [ID|名称]",
                "desc": "Bangumi × AniList 评分对比；多候选选择后自动继续",
            },
            {"cmd": "/冻鳗 本季 [数量]", "desc": "AniList 本季新番（按热度）"},
            {
                "cmd": "/冻鳗 推荐 [ID|名称]",
                "desc": "AniList 相似作品推荐；多候选选择后自动继续",
            },
            {"cmd": "/冻鳗 随机 [分类]", "desc": "从 Bangumi 高分池抽一部作品"},
            {"cmd": "/冻鳗 以图搜番", "desc": "同条消息附截图，或引用含图片的消息"},
            {
                "cmd": "/冻鳗 猜番  ·  /冻鳗 猜A-D",
                "desc": "像素封面渐进猜番（无需空格）；全群 3 次机会，个人积分上榜",
            },
        ],
    },
    {
        "icon": "💗",
        "title": "个人收藏",
        "tone": "rose",
        "items": [
            {"cmd": "/冻鳗 登录 <个人令牌>", "desc": "私聊绑定 Bangumi（令牌不回显）"},
            {"cmd": "/冻鳗 账号  ·  登出  ·  同步", "desc": "查看状态 / 退出登录 / 强制刷新收藏"},
            {
                "cmd": "/冻鳗 想看|在看|看过|搁置|抛弃 [ID|名称]",
                "desc": "直接写入 Bangumi 收藏状态",
            },
            {"cmd": "/冻鳗 评分 [ID|名称] <0-10>", "desc": "直接评分，保留原状态与短评"},
            {"cmd": "/冻鳗 短评 / 进度 [ID|名称] <值>", "desc": "写入短评 / 观看进度"},
            {"cmd": "/冻鳗 书架 [状态]", "desc": "实时拉取并查看个人书架（最多 3000 条）"},
            {"cmd": "/冻鳗 我的  ·  /冻鳗 统计", "desc": "生成 Bangumi 个人主页图卡"},
            {
                "cmd": "候选后 /冻鳗 想看 2  ·  /冻鳗 选择 2",
                "desc": "收藏写指令支持候选序号；选择后自动继续原操作",
            },
        ],
    },
    {
        "icon": "🛎",
        "title": "订阅与系统",
        "tone": "mint",
        "items": [
            {
                "cmd": "/冻鳗 订阅 开启|关闭|HH:MM",
                "desc": "逐会话每日日漫新番推送；关闭保留时间",
            },
            {"cmd": "/冻鳗 今日新番", "desc": "立即查看今日日漫新番图"},
            {"cmd": "/冻鳗 偏好 [图片卡片|自动|纯文本|默认]", "desc": "设置当前会话输出形式"},
            {"cmd": "/冻鳗 状态", "desc": "查看运行状态、数据源与工具注册"},
            {"cmd": "/冻鳗 代理 [URL]", "desc": "管理员切换并保存代理（留空=直连）"},
            {"cmd": "/冻鳗 重载", "desc": "管理员重新加载配置"},
            {"cmd": "/冻鳗 指南", "desc": "查看这份图文使用指南（裸 /冻鳗 同效）"},
        ],
    },
]

_ZH_TIPS = [
    "自然语言也可以：直接提问（如「命运石之门评分多少」），LLM 会调用插件工具查询。",
    "多候选 /选择 N 后会自动继续收藏写入、对比与推荐；候选卡也支持 /想看 2 等序号快捷写法。",
    "/条目、/剧集、/相关、/作品 不带参数时复用当前选择；/冻鳗 可简写为 /acgn。",
    "发送 /冻鳗 或 /冻鳗 指南 随时查看本图；完整细节见仓库 docs/ 文档。",
]

_EN_STEPS = [
    {"icon": "🔍", "title": "Search", "cmd": "/acgn bgm <title>"},
    {"icon": "🧾", "title": "Pick", "cmd": "/acgn select <N>"},
    {"icon": "📖", "title": "Open details", "cmd": "/acgn subject / episodes"},
    {"icon": "✨", "title": "Discover", "cmd": "/acgn compare / recommend"},
]

_EN_SECTIONS = [
    {
        "icon": "🔍",
        "title": "Search & select",
        "tone": "pink",
        "items": [
            {"cmd": "/acgn search <keyword>", "desc": "Search Moegirlpedia + Bangumi"},
            {"cmd": "/acgn bgm <keyword>", "desc": "Bangumi only; --type / --sort / --limit"},
            {"cmd": "/acgn anime|book|game|music|real <keyword>", "desc": "Category search"},
            {"cmd": "/acgn moegirl <keyword>", "desc": "Moegirlpedia only (prefix match)"},
            {
                "cmd": "/acgn select <N>  ·  /acgn list",
                "desc": "Pick a candidate / show the list again",
            },
        ],
    },
    {
        "icon": "📚",
        "title": "Details & people",
        "tone": "blue",
        "items": [
            {"cmd": "/acgn subject [ID|name]", "desc": "Rating, synopsis, episodes, cast & staff"},
            {"cmd": "/acgn episodes [ID|name] [N]", "desc": "Full episode list"},
            {
                "cmd": "/acgn characters <work>",
                "desc": "Bangumi cast; a character name searches Moegirlpedia",
            },
            {"cmd": "/acgn related [ID|name]", "desc": "Related works (prequels, sequels, series)"},
            {"cmd": "/acgn calendar [weekday]", "desc": "Daily air schedule"},
            {
                "cmd": "/acgn person [character] <name|ID>",
                "desc": "Person / character profile; names use Moegirlpedia",
            },
            {
                "cmd": "/acgn works [character] <name|ID> [N]",
                "desc": "Works of a person / appearances of a character",
            },
            {"cmd": "/acgn article [title]", "desc": "Moegirlpedia article; --section / --intro"},
        ],
    },
    {
        "icon": "✨",
        "title": "Discover & play",
        "tone": "violet",
        "items": [
            {
                "cmd": "/acgn compare [ID|name]",
                "desc": "Bangumi × AniList comparison; candidates auto-continue",
            },
            {"cmd": "/acgn season [N]", "desc": "AniList current-season ranking"},
            {
                "cmd": "/acgn recommend [ID|name]",
                "desc": "AniList similar works; candidates auto-continue",
            },
            {"cmd": "/acgn random [type]", "desc": "Random pick from Bangumi's top pool"},
            {"cmd": "/acgn image", "desc": "Attach a screenshot or quote an image (trace.moe)"},
            {
                "cmd": "/acgn quiz  ·  /acgn 猜A-D",
                "desc": "Pixel-cover quiz: 3 shared tries, clue hints and per-player scores",
            },
        ],
    },
    {
        "icon": "💗",
        "title": "Collection & account",
        "tone": "rose",
        "items": [
            {"cmd": "/acgn login <token>", "desc": "Bind Bangumi in DM (token never echoed)"},
            {"cmd": "/acgn account  ·  logout  ·  sync", "desc": "Status / logout / force refresh"},
            {
                "cmd": "/acgn 想看|在看|看过|搁置|抛弃 [ID|name]",
                "desc": "Set a Bangumi collection status",
            },
            {
                "cmd": "/acgn rate [ID|name] <0-10>",
                "desc": "Write a rating, keeping comment & status",
            },
            {"cmd": "/acgn comment / progress ...", "desc": "Write a comment / viewing progress"},
            {"cmd": "/acgn shelf [status]", "desc": "Fresh Bangumi shelf (up to 3000 entries)"},
            {"cmd": "/acgn stats  ·  /acgn 我的", "desc": "Bangumi profile card with live stats"},
            {
                "cmd": "/acgn 想看 2  ·  /acgn select 2",
                "desc": "Candidate index shortcut; selection auto-continues writes",
            },
        ],
    },
    {
        "icon": "🛎",
        "title": "Digest & system",
        "tone": "mint",
        "items": [
            {"cmd": "/acgn subscribe 开启|关闭|HH:MM", "desc": "Per-session daily anime digest"},
            {"cmd": "/acgn today  ·  今日新番", "desc": "View today's Japanese anime immediately"},
            {
                "cmd": "/acgn pref [mode]",
                "desc": "Per-session output: 图片卡片 / 自动 / 纯文本 / 默认",
            },
            {"cmd": "/acgn status", "desc": "Runtime status, sources and tools"},
            {"cmd": "/acgn reload", "desc": "Reload configuration (admin)"},
            {"cmd": "/acgn guide", "desc": "Show this visual guide (bare /acgn works too)"},
        ],
    },
]

_EN_TIPS = [
    "Natural language works too: just ask (e.g. “Steins;Gate rating?”); the LLM calls plugin tools.",
    "/选择 N auto-continues writes, comparisons and recommendations; candidate index shortcuts like /想看 2 also work.",
    "Omit arguments in subject / episodes / related / works to reuse the current selection; /acgn is an alias of /冻鳗.",
    "Send /acgn or /acgn guide any time to reopen this image; full details live in docs/.",
]


def build_guide_payload(locale: str = "zh-CN", version: str = "") -> dict[str, Any]:
    """返回图文指南卡的数据（中英文）。"""
    en = to_text(locale).lower().startswith("en")
    if en:
        return {
            "locale": "en-US",
            "title": "ACGN Master",
            "subtitle": "Quick command guide",
            "tagline": "Moegirlpedia × Bangumi × AniList × trace.moe",
            "badge": "AstrBot · ACGN companion",
            "version": to_text(version),
            "steps": _EN_STEPS,
            "sections": _EN_SECTIONS,
            "tips": _EN_TIPS,
            "tip_title": "Tips & shortcuts",
            "footer": "Natural language · 9 LLM tools · image cards · /acgn is an alias of /冻鳗",
            "promo": {
                "left": "Zero setup: slash commands need no LLM or API key — just send /acgn",
                "right": "Search “我是冻鳗糕手” in the AstrBot plugin market",
            },
            "watermark": "我是冻鳗糕手",
        }
    return {
        "locale": "zh-CN",
        "title": "我是冻鳗糕手",
        "subtitle": "ACGN 综合使用指南",
        "tagline": "萌娘百科 × Bangumi × AniList × trace.moe",
        "badge": "AstrBot · ACGN 综合助手",
        "version": to_text(version),
        "steps": _ZH_STEPS,
        "sections": _ZH_SECTIONS,
        "tips": _ZH_TIPS,
        "tip_title": "小技巧",
        "footer": "自然语言 · 9 个 LLM 工具 · 多套图文卡片 · /acgn 是 /冻鳗 的别名",
        "promo": {
            "left": "零门槛：指令无需 LLM / API Key，装完直接发 /冻鳗",
            "right": "插件市场搜「我是冻鳗糕手」",
        },
        "watermark": "我是冻鳗糕手",
    }
