<div align="center">

<img src="logo.png" width="128" height="128" alt="我是冻鳗糕手 Logo">

# 我是冻鳗糕手

**AstrBot 的 ACGN 追番助手：萌娘百科 × Bangumi × AniList × trace.moe，支持自然语言与 `/冻鳗` 指令。**

[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.16-00A4FF)](https://astrbot.app)
[![Version](https://img.shields.io/badge/version-1.5.1-FF6FB5)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-4%20guides-6C5CE7)](docs/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)

[中文](README.md) · [English](README_EN.md) · [详细文档](docs/) · [更新日志](CHANGELOG.md)

</div>

> **零门槛上手**：不配 LLM、不填 API Key、不用登录，装好 AstrBot 后直接发 `/冻鳗`、`/冻鳗 以图搜番`、`/冻鳗 猜番` 就能用；自然语言问答与 Bangumi 个人书架是可选增强。（图片卡片需 AstrBot 的 T2I 使用 remote 策略，渲染失败会自动回退文字。）

为 AstrBot 提供动漫/番剧查询、Bangumi 个人书架、每日日漫新番、以图搜番与猜番；查询结果可渲染为图片卡片。

<p align="center">
  <img src="docs/screenshots/cards-showcase.gif" alt="我是冻鳗糕手卡片效果轮播" width="600">
</p>
<p align="center"><sub>真实卡片效果轮播：以图搜番 / 像素猜番 / 多站评分对比 / 图文指南 / 放送表 / 本季新番 / 作品详情 / 今日新番</sub></p>

**三步上手**：

1. **装**：AstrBot 面板 → 插件 → 插件市场，搜索「我是冻鳗糕手」安装并重载；
2. **试**：群里发 `/冻鳗` 看图文指南；发 `/冻鳗 以图搜番` + 截图，或 `/冻鳗 猜番` 开局；
3. **可选**：需要自然语言问答再接 LLM；要管理个人书架再私聊 `/冻鳗 登录`。

**快速导航**：[效果预览](#效果预览) · [能做什么](#能做什么) · [安装](#安装) · [快速上手](#快速上手) · [核心指令](#核心指令) · [配置](#配置) · [WebUI 控制台](#webui-控制台) · [常见问题](#常见问题) · [文档与更新](#开发测试与贡献)

## 效果预览

| 以图搜番 | 像素猜番 |
| :---: | :---: |
| ![以图搜番卡片](docs/screenshots/image-search-card.jpg) | ![像素猜番卡片](docs/screenshots/quiz-card.jpg) |
| **多站评分对比** | **图文使用指南** |
| ![多站评分对比卡](docs/screenshots/compare-card.jpg) | ![图文使用指南](docs/screenshots/guide-card.jpg) |
| **作品详情卡** | **萌百条目卡** |
| ![作品详情卡](docs/screenshots/subject-card.jpg) | ![萌百条目卡](docs/screenshots/moegirl-card.jpg) |
| **今日日漫新番** | **Bangumi 个人主页卡** |
| ![今日日漫新番图](docs/screenshots/digest-card.jpg) | ![Bangumi 个人主页卡](docs/screenshots/profile-card.jpg) |
| **放送表（周视图）** | **本季新番** |
| ![放送表图卡](docs/screenshots/schedule-card.jpg) | ![本季新番图卡](docs/screenshots/season-card.jpg) |
| **相似推荐** | **人物作品一览** |
| ![相似推荐图卡](docs/screenshots/recommend-card.jpg) | ![人物作品图卡](docs/screenshots/works-card.jpg) |
| **剧集表** | **角色与声优** |
| ![剧集表图卡](docs/screenshots/episodes-card.jpg) | ![角色声优图卡](docs/screenshots/characters-card.jpg) |
| **关联作品** | **人物 / 角色档案** |
| ![关联作品图卡](docs/screenshots/related-card.jpg) | ![人物档案图卡](docs/screenshots/entity-card.jpg) |
| **WebUI 总览** | **逐会话订阅管理** |
| ![WebUI 总览](docs/screenshots/console-overview.jpg) | ![逐会话订阅管理](docs/screenshots/console-subscriptions.jpg) |

> 更多截图：[docs/screenshots/](docs/screenshots/)。

## 能做什么

| 你想做什么 | 怎么用 |
| --- | --- |
| 查作品、角色、声优、设定与放送表 | 自然语言直接问，或 `/冻鳗 搜索`、`条目`、`剧集`、`角色`、`放送`、`萌百`；四源：萌娘百科 / Bangumi / AniList / trace.moe |
| 管理 Bangumi 个人收藏 | 私聊 `/登录` 绑定个人令牌；`想看/在看/看过/搁置/抛弃`、`评分`、`短评`、`进度` 直接写 Bangumi；`书架`、`我的` 每次实时拉取，群聊自动隐藏私密收藏 |
| 以图搜番 | `/冻鳗 以图搜番` + 同条消息截图，或引用一条含图消息；输出「用户截图 × 命中帧 + 作品档案」图卡 |
| 每天看日漫新番 | 每个会话独立 `/订阅` 开关与时间；到点推送当日日漫新番图；`/今日新番` 可立刻查看 |
| 发现与互动 | `/对比`、`/本季`、`/推荐`、`/随机`；`/猜番` 像素封面渐进猜番（答错揭像素、提示扣分、个人积分榜）；`/对比`、`/推荐` 多候选选择后自动继续 |
| 在面板里管理 | WebUI 控制台：总览 / 配置 / 订阅 / 用户账号；29 项配置在线编辑热生效 |

另外：9 个 LLM function tools、18 套专属图片卡片、代理/限速/自动降级。

## 安装

需要 **AstrBot ≥4.16**（WebUI 控制台与插件 Web API 需 **4.30+**）。支持 aiocqhttp、qq_official、telegram、discord、lark、wecom、slack、kook、satori、misskey、webchat。

1. **插件市场（推荐）**：AstrBot 面板 → 插件 → 插件市场，搜索「我是冻鳗糕手」或 `acgn`，安装后重载。
2. **压缩包**：下载 Release 的 `astrbot_plugin_acgn_query.zip` → 插件 → 安装插件 → 上传压缩包。
3. **手动**：`git clone https://github.com/ChaosCyan/astrbot_plugin_acgn_query.git` 到 `data/plugins/`，重启或重载插件。

依赖：`aiohttp`、`Pillow` 由 AstrBot 自带（Pillow 缺失时原图内嵌）；仅 SOCKS 代理需 `pip install aiohttp-socks`。
**图片卡片需要 AstrBot T2I 使用 remote 策略**；`local`/Pillow 或渲染失败会自动降级为文本（可用 `render_mode` 控制）。

## 快速上手

```text
/冻鳗 番组 命运石之门     # 多候选 → 候选卡
/冻鳗 选择 1               # 选定 → 作品详情卡
/冻鳗 剧集                 # 复用已选条目 → 剧集表图卡
/冻鳗 角色
/冻鳗 人物 角色 牧濑红莉栖  # 按角色名搜萌娘百科
/冻鳗 人物 花泽香菜        # 按人物名搜萌娘百科
/冻鳗 状态                 # 数据源/工具/运行状态
/冻鳗 指南                 # 图文使用指南（裸 /冻鳗 同效）
```

自然语言示例（模型需支持 function calling）：「命运石之门评分多少？」「御坂美琴是谁？」「今天有什么新番？」
`/冻鳗` 也可写作 `/acgn`；常用子指令有英文别名（如 `/acgn search`、`/acgn guide`）。单独发送 `/冻鳗` 或 `/冻鳗 指南` 会输出一份图文指令速查图。WebUI：AstrBot 插件页 →「我是冻鳗糕手」。

## 核心指令

> `/冻鳗` 可写为 `/acgn`；省略 `[ID|名称]` 时复用当前选中条目。**完整 50 条子指令表（参数、别名、权限；另有裸 `/冻鳗` 图文指南入口）见 [docs/COMMANDS.md](docs/COMMANDS.md)。**

| 场景 | 常用指令 | 说明 |
| --- | --- | --- |
| 搜索与选择 | `/冻鳗 搜索 <关键词>`、`/冻鳗 萌娘`、`/冻鳗 番组`、`/冻鳗 动画\|书籍\|游戏\|音乐\|三次元`、`/冻鳗 选择 N`、`/冻鳗 列表` | 多候选先给编号；`--排序/--数量` 可选 |
| 条目详情 | `/冻鳗 条目`、`/冻鳗 剧集`、`/冻鳗 角色`、`/冻鳗 相关`、`/冻鳗 放送` | 剧集/角色/相关可带 ID 或名称；`/角色 <完整作品名>` 查 Bangumi 作品角色表，`/角色 <角色名>` 搜萌娘百科；放送支持星期 |
| 萌百与人物 | `/冻鳗 萌百`、`/冻鳗 人物`、`/冻鳗 人物 角色`、`/冻鳗 作品`、`/冻鳗 作品 角色` | 人物/角色**按名称搜萌娘百科**（如 `/人物 角色 牧濑红莉栖`、`/人物 花泽香菜`；精确标题直接出条目，多候选 `/选择 N`）；数字 ID 与 `/作品` 名称查询仍用 Bangumi；萌百附带信息框/资料表字段；作品默认 20 部、最多 50 |
| 发现 | `/冻鳗 对比`、`/冻鳗 本季`、`/冻鳗 推荐`、`/冻鳗 随机` | 对比/本季/推荐来自 AniList；`/对比`、`/推荐` 多候选时 `/选择 N` 自动继续；对比图卡含双站封面、评分条、档案表、标签与简介；随机从 Bangumi 高分池抽 |
| 以图搜番 | `/冻鳗 以图搜番` | 同条消息附图，或引用含图消息；命中后补全 Bangumi / AniList 作品档案，图卡展示截图与命中帧对比、评分条、标签、简介和候选片段；trace.moe 匿名配额约 100 次/24h/IP |
| 猜番 | `/冻鳗 猜番`、`/冻鳗 猜 A-D` 或 `/冻鳗 猜A-D`、`/冻鳗 猜 提示\|跳过\|排行\|规则\|结束` | 像素封面渐进猜番：4 选 1、全群 3 次机会；答错揭开更多像素并排除选项；提示逐条解锁但扣分；按玩家累计积分与连对 |
| 登录与账号 | `/冻鳗 登录 <token>`、`/冻鳗 账号`、`/冻鳗 登出` | 登录必须**私聊**；账号/登出不显示令牌 |
| 收藏写入 | `/冻鳗 想看\|在看\|看过\|搁置\|抛弃`、`/冻鳗 评分`、`/冻鳗 短评`、`/冻鳗 进度` | 直接写 Bangumi；多候选先 `/选择 N`，展示详情后自动继续写入 |
| 书架与主页 | `/冻鳗 书架`、`/冻鳗 我的`（`统计`）、`/冻鳗 同步` | 每次实时拉取；`/书架` 图卡展示状态统计、封面、评分与进度；`/我的` 生成个人主页图卡；`/同步` 仅单向刷新 |
| 订阅与新番 | `/冻鳗 订阅`、`/冻鳗 订阅 开启 [HH:MM]`、`/冻鳗 订阅 HH:MM`、`/冻鳗 订阅 关闭`、`/冻鳗 订阅 时间 HH:MM`、`/冻鳗 今日新番` | 逐会话独立；关闭保留时间；时间用服务器本地时区 |
| 系统 | `/冻鳗 状态`、`/冻鳗 偏好`、`/冻鳗 重载`、`/冻鳗 指南` | `/重载` 仅管理员；`/偏好` 设当前会话输出形式；裸 `/冻鳗` 或 `/指南` 输出图文指南 |

## 配置

面板 → 插件 → **我是冻鳗糕手** → 配置，或 WebUI「配置」页；共 **29 项**，表单由 schema 自动生成，**保存即热生效**。

| 配置组 | 项数 | 关键项 / 说明 |
| --- | ---: | --- |
| `network` | 7 | 代理、超时、UA、Bangumi/萌百主备 API 地址 |
| `bangumi` | 5 | 启用、可选 `access_token`、搜索条数、简介长度、重试次数 |
| `moegirl` | 3 | 启用、搜索条数、正文长度（匿名只读，无需账号） |
| `anilist` | 1 | 启用（公开 GraphQL，无密钥） |
| `trace_moe` | 1 | 启用（匿名配额约 100 次/24h/IP） |
| `subscriptions` | 2 | 全局开关、默认推送时间（HH:MM，服务器本地时间） |
| `reply` | 9 | 输出形式（图片卡片/自动/纯文本）、卡片质量、封面开关、候选数、TTL、来源链接、缓存、并发 |
| 总开关 | 1 | 启用 / 停用插件 |

- 敏感字段（如 `bangumi.access_token`）**不回显**；留空保存 = 保持原值，勾选「清除已保存值」才清除。
- 走代理较慢时把 `timeout` 调到 20–30；主地址 5xx 可配 `bangumi_fallback_api_base`。
- 全部 29 项默认值、范围与示例 → **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)**。

## WebUI 控制台

AstrBot 插件页 →「我是冻鳗糕手」进入四页签控制台：

- **总览**：数据源状态与连通性测试、扩展功能、已注册工具与运行摘要。
- **配置**：全部 29 项在线编辑，保存热生效；secret 字段只显示「已配置 / 未设置」。
- **订阅**：逐会话开关/时间/新增/移除；移除与敏感操作使用页面内确认弹窗。
- **用户账号**：绑定/更新 Bangumi 登录、刷新收藏、退出登录、清除缓存；每账号仅 1 次轻量请求展示远端总数，全量拉取留给「刷新收藏」/书架/我的；令牌永不显示。

配置页支持按名称、路径或说明搜索配置项（按 `/` 聚焦，`Esc` 清空），并可用分组按钮快速跳转；桌面端搜索栏吸顶。页面滚动后右下角提供回到顶部按钮。控制台使用插件 Logo、本地压缩装饰插画，并随 AstrBot 的明暗主题切换外观。

需要 AstrBot **4.30+** 的插件 Web API/View；旧版可用聊天指令 + AstrBot 原生插件配置页。页签细节与 7 条 API 路由 → **[docs/WEBUI.md](docs/WEBUI.md)**。

## Bangumi 个人书架与隐私

- 在 [bgm.tv](https://bgm.tv) 生成[个人令牌](https://next.bgm.tv/demo/access-token)，**私聊**发送 `/冻鳗 登录 <token>`；群聊令牌会被拒绝，切勿粘贴到群里。
- **远端为准**：`想看/在看/看过/搁置/抛弃`、`评分`、`短评`、`进度` 先读 Bangumi 当前收藏、保留原字段，再直接写入；失败当次报错，不写本地假数据。
- `/书架`、`/我的`、`/统计` 每次先实时拉取（最多 **3000 条**，超出会注明仅统计前 3000 条）；`/同步` 仅强制重新拉取；Bangumi v0 无取消收藏接口，请到网页端操作后刷新。
- **群聊隐私**：群聊中 `/书架`、`/我的` 自动隐藏 Bangumi 私密收藏并提示条数；`/账号` 在群聊不展示书架数量；写评分/进度时仍保留条目的私密标记。
- 账号与缓存按「平台 + 发送者 ID」隔离；令牌只存插件 KV，不写日志、不回显；多用户互不可见。
- 写操作按用户串行化；登出与在途刷新并发不会让账号「复活」；存储失败会明确报错，不假装登出成功。
- **多候选自动续执行**：`/冻鳗 想看 魂环`、`/冻鳗 对比 命运石之门`、`/冻鳗 推荐 魂环` 等命中多个候选时，`/冻鳗 选择 N` 会先展示详情，再自动继续原操作（收藏写入、评分/进度、对比、推荐等）；收藏写指令也可在候选卡后直接发 `/冻鳗 想看 2`、`/冻鳗 评分 2 9`、`/冻鳗 进度 2 2` 按候选序号写入，避免把序号 2 当成条目 ID。只执行一次，新搜索/新写指令会清除旧意图。群聊中仅发起人选择时才续写其账号或执行对比/推荐。
- **图文使用指南**：单独发送 `/冻鳗`、`/acgn` 或 `/冻鳗 指南`，输出分主题的命令速查图（四步流程、命令释义、小技巧；en-US 会话为英文版）。`纯文本` 偏好或渲染失败时自动降级为原帮助文本。

更多边界（写入失败、令牌过期、换绑等）→ **[docs/FAQ.md](docs/FAQ.md)**。

## 每日日漫新番

- 每个会话可独立 `/订阅 开启 [HH:MM]`（默认 `08:30`，服务器本地时间）；`/订阅 关闭` 只关本会话并保留时间。
- 到点推送**当日更新的日漫**：作品名 + 封面渲染成一张图（最多 24 部）；不混入个人追番。
- 发送失败不写「已推送」，每个 tick 重试、最多 3 次/天；内容生成失败不发送也不写已推送；成功后落盘失败会在进程内去重，避免刷屏。
- `/冻鳗 今日新番` 可随时手动立即查看，不要求已订阅。
- 需真实宿主上的 `cron_manager`；部分平台（如 `qq_official`）主动推送受限；重启后到点补发；渲染失败自动降级文本。

## 自然语言与 LLM 工具

9 个工具：`moegirl_search`、`moegirl_article`、`bangumi_search`、`bangumi_subject`、`bangumi_episodes`、`bangumi_characters`、`bangumi_related`、`bangumi_calendar`、`bangumi_person`。

- 需要模型支持 **function calling**；工具描述要求「涉及 ACGN 事实先查证、不得编造」。
- 分工：萌百答设定/剧情/梗，Bangumi 答评分/放送/剧集/CV/Staff/关联，AniList 用于对比/本季/推荐，trace.moe 用于截图搜番。

工具参数、站点分工表与示例 → **[docs/COMMANDS.md](docs/COMMANDS.md)**。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| Bangumi 超时 / 500 / 502 | 配置 `proxy`（Docker 用宿主机网关）、`timeout` 20–30、`bangumi_fallback_api_base`；429 按 `Retry-After` 单层重试，5xx 才重试/切备用地址 |
| 萌百只能前缀匹配 / 查不到 | 匿名接口限制；用更完整的条目名（可带 `(作品名)`）；网络故障会直接报错，不会误报为条目不存在 |
| 图片卡片只发文字 / 不出现 | T2I 需 remote 策略；`render_mode=自动/纯文本`；检查 `card_show_cover` 与日志 |
| 每日新番没收到 | 在该会话 `/订阅` 或 WebUI 确认开关/时间；部分平台（如 `qq_official`）主动推送受限；先用 `/今日新番` 验证 |
| 登录 / 令牌无效或过期 | 到官方令牌页重新生成，**私聊** `/登录`；不要贴群；令牌不回显 |
| 收藏没更新 / 上限 | 远端为准，每次实时拉取；上限 3000 并提示；`/同步` 强制刷新；无取消收藏接口；群聊只显示公开收藏 |
| WebUI 打不开 / 保存报错 | 需 AstrBot 4.30+；旧版用聊天指令 + 原生配置页；确认已升级并重载，仍失败看 `[冻鳗]` 日志 |
| 按角色/人物名查萌娘百科 | 按名称查角色/人物搜索萌娘百科：精确标题直接出条目，否则给候选并用 `/选择 N`；数字 ID、`/角色 <完整作品名>` 与 `/作品` 名称查询仍用 Bangumi |
| 候选卡封面 / 用序号写收藏 | 候选封面默认 10 张（可调 0–20）；候选卡后可用 `/选择 2`，或直接用 `/想看 2`、`/评分 2 9`、`/进度 2 2` 按候选序号操作 |
| 以图搜番无结果 / 配额 | 同条消息附图或引用含图消息；截图清晰；约 100 次/24h/IP；真人/非动画截图可能无结果 |

完整 FAQ（账号/收藏/订阅/WebUI/卡片排错/网关重试/升级迁移）→ **[docs/FAQ.md](docs/FAQ.md)**；版本历史见 [CHANGELOG.md](CHANGELOG.md)。

## 开发、测试与贡献

- 开发环境、测试命令、架构与完整目录树 → **[CONTRIBUTING.md](CONTRIBUTING.md)**；当前行为与排错 → **[docs/](docs/README.md)**；版本记录 → [CHANGELOG.md](CHANGELOG.md)。

## 致谢与数据来源

- 卡片渲染思路参考 [astrbot_plugin_bilibili](https://github.com/Soulter/astrbot_plugin_bilibili)（仅思路，未复制代码）。
- 结构/配置/元数据遵循 [AstrBot 插件开发文档](https://docs.astrbot.app/dev/star/plugin-new.html) 与[插件市场规范](https://docs.astrbot.app/dev/plugin-market/2026-11-25.html)。
- 数据：萌娘百科（CC BY-NC-SA 等，见站点声明）、Bangumi（版权归 Bangumi 及贡献者）、AniList（公开 GraphQL）、trace.moe（匿名配额）；请遵守各站条款与限流。
- 本项目与上述站点无隶属关系。

## 许可证

[MIT](LICENSE) · [更新日志](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md) · [完整文档](docs/)
