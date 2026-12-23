"""帮助文本（中文 / 英文），由主入口与指令共用。"""

from __future__ import annotations

from .constants import PLUGIN_VERSION

HELP_TEXT = f"""🎀 我是冻鳗糕手 {PLUGIN_VERSION}
（ACGN 百科查询：萌娘百科 × Bangumi）

【指令前缀】/冻鳗（也可用 /acgn）
各子指令都有中文与英文两种写法，任选其一。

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
/冻鳗 角色 [ID|名称]         角色与声优（CV）
/冻鳗 相关 [ID|名称]         关联作品（前作/续作/同系列）
/冻鳗 放送 [星期]            每日放送（如：星期三 / 3）
/冻鳗 人物 <人物ID>          Bangumi 人物资料
/冻鳗 人物 角色 <角色ID>     Bangumi 角色资料
/冻鳗 作品 <人物ID> [数量]   人物参与作品（默认 20 部，最多 50）
/冻鳗 作品 角色 <角色ID>    角色登场作品

萌娘百科（叙述内容）
/冻鳗 萌百 [条目名]          条目正文；可加 --章节 <名称> / --简介
                             自动附带人物信息框/资料表字段（本名/声优/萌点等）

────── 其他 ──────
/冻鳗 状态                   运行状态、数据源与工具注册情况
/冻鳗 偏好 [图片卡片|自动|纯文本|默认]  设置当前会话的输出形式（持久化）
/冻鳗 重载                   重新读取配置（仅管理员）
/冻鳗 指南                   显示本说明（别名 用法 / 说明书 / guide）

【输出形式】
指令查询默认渲染成**图片卡片**：详情卡（封面+评分+标签+简介+剧集+角色）、
候选卡（带缩略图）、列表卡（剧集/角色/相关/放送）。渲染服务不可用时自动改为文本。

【小技巧】
· 条目 / 剧集 / 角色 / 相关 / 萌百 不带参数时，默认使用你上次搜索或"选择"的条目；
· 同名角色很多，搜索时建议把作品名一起写上（如「贝阿朵莉切 海猫」）；
· 标题写错时插件会自动尝试全角/半角括号等变体，并返回可用候选供再次查询。

【自然语言】
直接提问即可，例如「御坂美琴是谁」「命运石之门评分多少、谁配音」「这位声优配过哪些动画」，
模型会自动调用本插件的工具查询后再回答（不会凭空作答）。"""

HELP_TEXT_EN = f"""🎀 ACGN Master {PLUGIN_VERSION}
(ACGN encyclopedia: Moegirlpedia × Bangumi)

【Prefix】/冻鳗 (alias /acgn)
Subcommands accept Chinese or English aliases.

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
/acgn characters [ID|name]    Characters and voice actors (CV)
/acgn related [ID|name]       Related works (prequels, sequels, same series)
/acgn calendar [weekday]      On-air schedule (e.g. 星期三 or 3)
/acgn person <personID>       Bangumi person profile (incl. works)
/acgn person character <id>   Bangumi character profile (incl. works)
/acgn works <personID> [N]    Works the person participated in (default 20, max 50)
/acgn works character <id>    Works the character appeared in

Moegirlpedia (narrative content)
/acgn article [title]         Article body + infobox/data-panel facts; --section <name> / --intro

────── Other ──────
/acgn status                  Runtime status, data sources, registered tools
/acgn pref [mode]             Per-session output format: 图片卡片 / 自动 / 纯文本 / 默认
/acgn reload                  Reload config (admin only)
/acgn guide                   Show this guide

【Output】
Command results render as illustrated cards by default (detail / Moegirl / candidates / list).
Falls back to text automatically if rendering is unavailable.
Use `/acgn pref 纯文本` to force text for this session (persisted across reloads).

【Tips】
· Omit the argument in subject / episodes / characters / related / article to reuse the last selection.
· Include the work title when a character name is ambiguous, e.g. 「贝阿朵莉切 海猫」.
· Wrong titles fall back to bracket variants / root titles and return suggestions.

【Natural language】
Just ask, e.g. "Who is Misaka Mikoto?" or "Steins;Gate rating and cast" —
the LLM calls this plugin's tools and answers from real data."""
