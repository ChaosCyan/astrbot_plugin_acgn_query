"""帮助文本（中文 / 英文），由主入口与指令共用。"""

from __future__ import annotations

from .constants import PLUGIN_VERSION

HELP_TEXT = f"""🎀 我是冻鳗糕手 {PLUGIN_VERSION}
（ACGN 综合助手：萌娘百科 × Bangumi × AniList × trace.moe）

【指令前缀】/冻鳗（也可用 /acgn）
各子指令都有中文与英文两种写法，任选其一。
发送 /冻鳗 或 /冻鳗 指南，可查看一份图文使用指南。
💡 零门槛：以下指令无需 LLM / API Key、无需登录即可使用；自然语言问答与 Bangumi 个人书架为可选增强。

────── 第一步：搜索（可能有多个候选）──────
/冻鳗 搜索 <关键词>          同时搜萌娘百科 + Bangumi
/冻鳗 萌娘 <关键词>          只搜萌娘百科（角色设定/剧情/梗）
/冻鳗 番组 <关键词> [--类型 动画] [--排序 热度]   只搜 Bangumi（评分/集数/放送）
/冻鳗 动画 <关键词>          只搜 Bangumi 动画分类
/冻鳗 书籍 <关键词>          只搜 Bangumi 书籍分类
/冻鳗 游戏 <关键词>          只搜 Bangumi 游戏分类
/冻鳗 音乐 <关键词>          只搜 Bangumi 音乐分类
/冻鳗 三次元 <关键词>        只搜 Bangumi 三次元（真人剧）分类
（以上分类指令固定分类，仍可加 --排序 热度 / --数量 N）
命中多个条目时会列出编号清单，Bangumi 候选附带封面图。

────── 第二步：选择（多候选时）──────
/冻鳗 选择 <序号>            选定清单中的第 N 个并查看详情
/冻鳗 列表                   重新显示上一次的候选清单

────── 第三步：查看详情 ──────
Bangumi（结构化数据）
/冻鳗 条目 [ID|名称]         作品详情：简介/评分/集数/角色/制作人员
/冻鳗 剧集 [ID|名称] [集数]  完整分集列表
/冻鳗 角色 [ID|名称]         完整作品名→Bangumi 作品角色/声优表；角色/人物名→萌娘百科搜索
/冻鳗 相关 [ID|名称]         关联作品（前作/续作/同系列）
/冻鳗 放送 [星期]            每日放送（如：星期三 / 3）
/冻鳗 人物 <人物ID|名称>      数字ID→Bangumi人物资料；名称→萌娘百科搜索（如 /冻鳗 人物 花泽香菜）
/冻鳗 人物 角色 <角色ID|名称> 数字ID→Bangumi角色资料；名称→萌娘百科搜索（如 /冻鳗 人物 角色 牧濑红莉栖）
/冻鳗 作品 <人物ID|名称> [数量] 人物参与作品（默认 20 部，最多 50）
/冻鳗 作品 角色 <角色ID|名称> [数量] 角色登场作品

萌娘百科（叙述内容）
/冻鳗 萌百 [条目名]          条目正文；可加 --章节 <名称> / --简介
                             自动附带人物信息框/资料表字段（本名/声优/萌点等）

────── 发现与互动 ──────
发现 / 多站：
/冻鳗 对比 [ID|名称]          Bangumi × AniList 多站评分对比（不带参数用当前选择；多候选选择后自动继续）
/冻鳗 本季 [数量]             AniList 本季新番（按热度，默认 10 条）
/冻鳗 推荐 [ID|名称]          AniList 相似作品推荐（多候选选择后自动继续）
/冻鳗 随机 [动画|书籍|游戏|音乐|三次元] [--年份 2020]   随机盲盒
/冻鳗 以图搜番               同条消息附截图，或引用含图片的消息，识别动画/集数/时间点
/冻鳗 猜番                   像素猜番：/冻鳗 猜 A-D 或 猜A-D 作答；猜 提示 / 跳过 / 排行 / 规则 / 结束

Bangumi 个人账号 / 收藏（远端为准；指令直接管理 Bangumi，每次查看自动实时拉取）：
/冻鳗 登录                   查看登录方法（私聊发送 /冻鳗 登录 <个人令牌>）
/冻鳗 账号 / 登出            查看登录状态 / 退出登录
/冻鳗 想看|在看|看过|搁置|抛弃 [ID|名称]   直接在 Bangumi 上设置收藏状态（不带参数用当前选择）
/冻鳗 评分 [ID|名称] <0-10>  直接写入 Bangumi 评分（保留原短评/状态）
  /冻鳗 短评 <文本>            直接写入 Bangumi 短评（或 /冻鳗 短评 <ID> <文本>）
  /冻鳗 进度 [ID|名称] <集数>  直接写入 Bangumi 进度（动画/三次元按集，书籍按话）
  多候选操作（收藏写指令、对比、推荐）：发 /冻鳗 选择 <序号> 会先展示详情并自动继续；写指令也可直接 /冻鳗 想看 <序号>（评分/进度带分值/集数）
  /冻鳗 书架 [状态]            先从 Bangumi 实时拉取，再查看书架（想看/在看/看过/搁置/抛弃）
/冻鳗 我的 / 统计            实时拉取个人资料 + 收藏统计，生成 Bangumi 个人主页图卡
/冻鳗 同步（别名 刷新）      强制重新从 Bangumi 拉取收藏（单向刷新）
/冻鳗 订阅 开启|关闭|HH:MM   本会话每日日漫推送（逐会话独立开关与时间）
/冻鳗 今日新番                 手动立即查看今日日漫新番（仅日漫，名称+封面一张图）

────── 其他 ──────
/冻鳗 状态                   运行状态、数据源与工具注册情况
（WebUI 控制台：AstrBot 插件页 →「控制台」可编辑全部配置、管理用户登录信息与逐会话订阅）
/冻鳗 偏好 [图片卡片|自动|纯文本|默认]  设置当前会话的输出形式（持久化）
/冻鳗 重载                   重新读取配置（仅管理员）
/冻鳗 指南                   查看图文使用指南（别名 用法 / 说明书 / guide；裸 /冻鳗 同效）

【输出形式】
指令查询默认渲染成**图片卡片**：详情、候选、放送表、本季、推荐、剧集表、角色声优、
关联作品、人物档案、书架、对比与图文使用指南等。渲染服务不可用时自动改为文本。

【小技巧】
· 条目 / 剧集 / 角色 / 相关 / 萌百 不带参数时，默认使用你上次搜索或"选择"的条目；
· 同名角色很多，搜索时建议把作品名一起写上（如「贝阿朵莉切 海猫」）；
· /角色 后接完整作品名查 Bangumi 作品角色表（如 /冻鳗 角色 命运石之门）；角色/人物名则到萌娘百科搜索（精确标题直接出条目，多候选 /选择 N）；/人物 按名称同样走萌娘百科；数字 ID 与 /作品 名称查询仍用 Bangumi。
· 标题写错时插件会自动尝试全角/半角括号等变体，并返回可用候选供再次查询。

【自然语言】
直接提问即可，例如「御坂美琴是谁」「命运石之门评分多少、谁配音」「这位声优配过哪些动画」，
模型会自动调用本插件的工具查询后再回答（不会凭空作答）。"""

HELP_TEXT_EN = f"""🎀 ACGN Master {PLUGIN_VERSION}
(ACGN companion: Moegirlpedia × Bangumi × AniList × trace.moe)

【Prefix】/冻鳗 (alias /acgn)
Subcommands accept Chinese or English aliases.
Send /acgn or /acgn guide to open the visual command guide.
💡 Zero setup: slash commands need no LLM, API key or login; natural-language Q&A and the Bangumi shelf are optional extras.

────── Step 1: Search (multiple candidates possible) ──────
/acgn search <keyword>        Search Moegirlpedia + Bangumi
/acgn moegirl <keyword>       Moegirlpedia only (character lore, plot, memes)
/acgn bgm <keyword> [--type 动画] [--sort heat]   Bangumi only (ratings, episodes, air dates)
/acgn anime <keyword>         Bangumi anime category only
/acgn book <keyword>          Bangumi book category only
/acgn game <keyword>          Bangumi game category only
/acgn music <keyword>         Bangumi music category only
/acgn real <keyword>          Bangumi live-action (三次元) category only
(Category commands fix the type; --sort heat / --limit N are still supported.)
Multiple matches show a numbered list; Bangumi candidates include cover thumbnails.

────── Step 2: Choose (when multiple) ──────
/acgn select <N>              Pick candidate N and show details
/acgn list                    Show the last candidate list again

────── Step 3: Details ──────
Bangumi (structured data)
/acgn subject [ID|name]       Subject overview: synopsis, rating, episodes, characters, staff
/acgn episodes [ID|name] [N]  Full episode list
/acgn characters [ID|name]    Full work name → Bangumi cast/CV; character/person name → Moegirlpedia search
/acgn related [ID|name]       Related works (prequels, sequels, same series)
/acgn calendar [weekday]      On-air schedule (e.g. 星期三 or 3)
/acgn person <personID|name>   Numeric ID → Bangumi; a name searches Moegirlpedia (e.g. /acgn person 花泽香菜)
/acgn person character <ID|name> Numeric ID → Bangumi; a name searches Moegirlpedia (e.g. /acgn person character 牧濑红莉栖)
/acgn works <personID|name> [N] Works the person participated in (default 20, max 50)
/acgn works character <ID|name> [N] Works the character appeared in

Moegirlpedia (narrative content)
/acgn article [title]         Article body + infobox/data-panel facts; --section <name> / --intro

────── Discovery / Personal ──────
/acgn compare [ID|name]      Bangumi × AniList score comparison (current selection if omitted; candidates auto-continue)
/acgn season [N]             AniList current-season chart (by popularity)
/acgn recommend [ID|name]    AniList similar-work recommendations (candidates auto-continue)
/acgn random [type] [--year YYYY]   Random pick (动画/书籍/游戏/音乐/三次元)
/acgn image                  Attach a screenshot in the same message or quote an image message (trace.moe)
/acgn quiz                   Pixel guess-the-anime: /acgn 猜 A-D or 猜A-D; 提示 / 跳过 / 排行 / 规则 / 结束
/acgn login                  Bangumi personal-token login help (send token in DM only)
/acgn account / logout       Login status / logout
/acgn 想看|在看|看过|搁置|抛弃 [ID|name]   Set collection status directly on Bangumi (current selection if omitted)
/acgn rate [ID|name] <0-10>  Write a rating directly to Bangumi (keeps comment/status)
/acgn comment <text>         Write a short comment to Bangumi (or /acgn comment <ID> <text>)
  /acgn progress [ID|name] <N> Write progress directly to Bangumi (episodes for anime/live-action; books use ep_status)
  Multi-match actions (writes, compare, recommend): /acgn 选择 <N> shows the detail and continues automatically; write shortcuts include /acgn 想看 <N>, /acgn rate <N> <score>, /acgn progress <N> <ep>
  /acgn shelf [status]         Fetch fresh from Bangumi, then view your shelf
/acgn stats / 我的             Live profile + collection stats rendered as a Bangumi profile card
/acgn sync (alias 刷新)      Force-refresh your shelf from Bangumi (one-way pull)
/acgn subscribe 开启|关闭|HH:MM  Per-session daily Japanese-anime push (own on/off & time)
/acgn 今日新番                Manually get today's Japanese anime (covers + titles, one image)

────── Other ──────
/acgn status                  Runtime status, data sources, registered tools
(WebUI console: AstrBot plugin page → Console edits all config, manages user logins and per-session subscriptions)
/acgn pref [mode]             Per-session output format: 图片卡片 / 自动 / 纯文本 / 默认
/acgn reload                  Reload config (admin only)
/acgn guide                   Show the visual command guide (bare /acgn works too)

【Output】
Command results render as illustrated cards by default (details, Moegirl articles, candidates, schedules, seasons, recommendations, episodes, characters, related works, shelves, compare, guide).
Falls back to text automatically if rendering is unavailable.
Use `/acgn pref 纯文本` to force text for this session (persisted across reloads).

【Tips】
· Omit the argument in subject / episodes / characters / related / article to reuse the last selection.
· Include the work title when a character name is ambiguous, e.g. 「贝阿朵莉切 海猫」.
· /acgn characters <full work name> lists the Bangumi cast; a character/person name searches Moegirlpedia (exact title opens the page; multiple matches use /acgn 选择 N). /acgn person also searches Moegirlpedia by name. Numeric IDs and /acgn works name queries still use Bangumi.
· Wrong titles fall back to bracket variants / root titles and return suggestions.

【Natural language】
Just ask, e.g. "Who is Misaka Mikoto?" or "Steins;Gate rating and cast" —
the LLM calls this plugin's tools and answers from real data."""
