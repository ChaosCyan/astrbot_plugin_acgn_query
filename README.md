# 我是冻鳗糕手 · astrbot_plugin_acgn_query

[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.16-00A4FF)](https://astrbot.app)
[![Version](https://img.shields.io/badge/version-1.4.4-FF6FB5)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/platforms-aiocqhttp%20%7C%20qq__official%20%7C%20more-9147FF)](#支持的平台)

为 [AstrBot](https://astrbot.app) 提供 **萌娘百科** 与 **Bangumi** 的 ACGN 信息查询能力：

- **自然语言**：注册 9 个 LLM function tools，随口提问即可触发（「御坂美琴是谁」「命运石之门评分多少、谁配音的」「今天有什么新番」）；
- **全中文指令**：`/冻鳗` 指令组（`/acgn` 为兼容别名），查询结果渲染为**明亮 ACGN 风格的图文卡片**，覆盖搜索、候选选择、条目详情、剧集、角色、关联作品、每日放送、人物资料、人物/角色作品。

## 效果预览

| 作品详情卡 | 萌百条目卡 |
| :---: | :---: |
| ![作品详情卡](docs/screenshots/subject-card.jpg) | ![萌百条目卡](docs/screenshots/moegirl-card.jpg) |
| **候选卡（多结果时）** | **列表卡（剧集/角色/相关/放送）** |
| ![候选卡](docs/screenshots/options-card.jpg) | ![列表卡](docs/screenshots/list-card.jpg) |

> 卡片内容**只保留关键信息**，完整内容仍可通过文本模式查看（`render_mode = 纯文本`）。

### WebUI 控制台（v1.4.1 · 全新界面）

| 总览：数据源 / 扩展功能 / 运行状态 | 订阅：逐会话开关与推送时间 |
| :---: | :---: |
| ![控制台总览](docs/screenshots/console-overview.jpg) | ![逐会话订阅管理](docs/screenshots/console-subscriptions.jpg) |
| **配置：全部 29 个配置项在线编辑、保存即热生效** | **用户账号：登录信息管理（令牌不回显）** |
| ![控制台配置页](docs/screenshots/console-config.jpg) | ![用户账号管理](docs/screenshots/console-accounts.jpg) |
| **新增会话订阅：unified_msg_origin + 时间 + 初始开关** | **管理员为用户绑定 / 更新 Bangumi 登录** |
| ![新增会话订阅](docs/screenshots/console-subscription-add.jpg) | ![绑定登录表单](docs/screenshots/console-account-bind.jpg) |


## 功能特性

| 能力 | 说明 |
| --- | --- |
| 四数据源 | 萌娘百科（MediaWiki API）+ Bangumi（v0 API）+ **AniList**（公开 GraphQL）+ **trace.moe**（以图搜番） |
| **个人 ACGN 书架** | 用户私聊提交 Bangumi 个人令牌登录；`/冻鳗 想看/在看/看过/评分/短评/进度/书架/统计`；与 Bangumi 收藏**双向同步**；多用户账号/书架彼此隔离 |
| **AniList 拓展** | `/冻鳗 对比`（Bangumi × AniList 多站评分）、`/冻鳗 本季`（当季热度）、`/冻鳗 推荐`（相似作品） |
| **随机盲盒** | `/冻鳗 随机 [分类] [--年份 YYYY]` 从 Bangumi 高分池随机抽一部作品并直接出详情卡 |
| **以图搜番** | `/冻鳗 以图搜番` 同条消息附截图，trace.moe 识别作品/集数/时间点（匿名额度约 100 次/24h） |
| **群聊猜番** | `/冻鳗 猜番` 封面四选一；`/冻鳗 猜 A-D` 作答、`猜 提示/跳过/结束`；每会话计分 |
| **逐会话每日日漫新番推送** | 每个会话独立开关与时间（`/冻鳗 订阅` 指令或 **WebUI「订阅」页**）；到点推送**当日更新的日漫**（仅日漫），名称 + 封面渲染成**一张图**（最多 24 部）；`/冻鳗 今日新番` 可手动立即触发；已过滤国产 / 欧美等非日漫 |
| **Provider 架构** | 数据源统一注册表（能力/启停/Dashboard 状态）；`anilist` / `trace_moe` / `subscriptions` 均有独立配置开关 |
| **Bangumi 分类直达** | `/冻鳗 动画 <关键词>`、`/冻鳗 书籍 <关键词>`、`/冻鳗 游戏 <关键词>`、`/冻鳗 音乐 <关键词>`、`/冻鳗 三次元 <关键词>` 分别在 Bangumi 对应分类内搜索（固定类型，仍支持 `--排序` / `--数量`）；`/冻鳗 番组` 仍可用 `--类型` 自由指定 |
| **图片卡片输出** | 6 套专用模板：作品详情卡（封面 + 评分 + 标签 + 简介 + 剧集 + 角色 CV + **制作人员**）、萌百条目卡（配图 + 正文节选 + 章节 + **信息框/资料表字段**）、候选卡（缩略图 + 编号）、列表卡（剧集/角色/相关/放送/人物/作品/对比/推荐等）、**猜番卡**（封面 + 四选项）、**今日新番卡**（4 列封面网格 + 名称 + 评分/开播日，最多 24 部） |
| **人物/角色作品** | `/冻鳗 作品 <人物ID> [数量]` 查看人物参与作品（staff 关系如「补间动画」）、`/冻鳗 作品 角色 <角色ID>` 查看角色登场作品；LLM `bangumi_person` 自动附带前 12 部作品 |
| **信息框进 LLM / 文本** | 萌百正文、纯文本模式与 `moegirl_article` 工具都会附带 `【基本信息】` 与资料表字段（本名/声优/萌点/能力/就读学校…），不再只有图片卡片可见 |
| **状态持久化** | 每会话渲染偏好 + 最近候选清单/已选条目均写入 `context.storage`，插件重载/重启后仍可继续 `/冻鳗 列表`、`/冻鳗 选择`、`/冻鳗 剧集` |
| **请求限速/退避** | HTTP 层按 host 保证最小请求间隔（0.35s），遇到 HTTP 429 自动按 `Retry-After` / 指数退避重试（最多 2 次）并写 warning 日志；`get_wiki_facts` 缓存跟随 `cache_ttl` 过期刷新 |
| **多候选选择** | 搜索命中多个条目时先给编号清单，`/冻鳗 选择 2` 选定后再看详情；之后可直接用 `/冻鳗 剧集` 等指令复用该条目 |
| **萌百匿名查询** | 直接调用萌娘百科匿名公开只读接口（`opensearch` 搜索、`extracts` 正文、`pageimages` 配图），并抓取公开页面 HTML 用零依赖 `HTMLParser` 解析信息框/资料表；**无需登录、不保存任何账号凭证** |
| 代理支持 | `http://`、`https://`、`socks5h://`、`socks4a://`（SOCKS 需装 `aiohttp-socks`）；**卡片配图同样走插件代理下载**后内嵌，不依赖渲染服务联网 |
| **网关容错** | Bangumi 经代理偶发 nginx **500/502**：自动指数退避重试（默认 2 次）、可配**备用 API 地址**、失败时给可操作的中文提示（不再把整页 HTML 丢进聊天） |
| 缓存与限流 | 相同查询走内存 TTL 缓存；信号量限制并发 + 按 host 最小间隔 + HTTP 429 退避，避免触发站点限流 |
| 配置热更新 | 大部分配置改动即时生效；工具列表变更需重载插件 |
| 自动降级 | 渲染服务不可用时自动改发文本；也可配置为「纯文本」模式 |
| 健壮性 | 双 API 地址回退、超时/速率/404 分类错误提示、图片完整性校验、正文长度自适应截断 |
| 插件封面 | 插件目录下的 `logo.png` 即面板外显封面图（256×256，官方推荐尺寸） |
| 国际化 | WebUI 英文环境下显示英文插件名、描述与配置项文案（`.astrbot-plugin/i18n/en-US.json`）；en-US 会话提供英文帮助与状态回复；附 `README_EN.md` |
| **WebUI 控制台** | 插件页独立视图 `views/dashboard`：**全部 29 个配置项在线编辑并热生效**、**逐会话订阅管理**（开关 / 推送时间 / 添加 / 移除）、**多用户 Bangumi 登录信息管理**（绑定/退出/清空书架/立即同步，令牌永不回显）、四数据源状态、扩展统计、一键四源连通性检测；全新玻璃拟态视觉 + 暗色主题 + 响应式布局 |
| **失败日志** | 指令查询失败会写入 AstrBot 日志：预期内网络/接口失败为黄色 `warning`，未预期异常为红色 `error` + 堆栈；日志前缀 `[冻鳗]` |
| **每会话输出偏好** | `/冻鳗 偏好 [图片卡片|自动|纯文本|默认]`，通过 `context.storage` 持久化，重载/重启后仍生效 |

## 安装

### 方式一：插件市场（推荐）

1. AstrBot 面板 → **插件 → 插件市场**；
2. 搜索「**我是冻鳗糕手**」或 `acgn`，点击安装；
3. 安装完成后重载插件即可。

### 方式二：上传压缩包

下载 Release 中的 `astrbot_plugin_acgn_query.zip` → 面板 **插件 → 安装插件 → 上传压缩包**。

### 方式三：手动放入插件目录

```bash
cd /root/astrbot/data/plugins          # 换成你的 AstrBot data/plugins 实际路径
git clone https://github.com/ChaosCyan/astrbot_plugin_acgn_query.git
docker restart astrbot                 # 或在面板中重载插件
```

### 依赖说明

- 运行时依赖：**`aiohttp`**（AstrBot 本体已自带）；
- 卡片配图压缩会用到 **`Pillow`**（AstrBot 本体已自带；缺失时自动退化为原图内嵌）；
- 仅当使用 **SOCKS 代理**时需要额外安装：`pip install aiohttp-socks`。

## 快速上手

```
/冻鳗 番组 命运石之门
   ├─ 命中唯一 -> 直接发【作品详情卡】
   └─ 命中多个 -> 发【候选卡】（缩略图 + 编号）
                  1. 命运石之门           动画 ｜ 2011-04-06 ｜ 8.8 分
                  2. 命运石之门 0         动画 ｜ 2015-12-10
                  3. STEINS;GATE 比翼恋理  游戏

/冻鳗 选择 1        ← 选择第 1 个，发【作品详情卡】
/冻鳗 剧集          ← 不带参数即复用该条目，发【列表卡】
/冻鳗 角色
/冻鳗 相关
```

候选清单与已选条目按会话保存（默认 900 秒，可配置），同一群共享、不同群互不影响。

自然语言示例（需模型支持 function calling）：

> 「命运石之门评分多少？」「御坂美琴是谁？」「这部番一共几集，谁配音的？」「今天有什么新番？」

## 两个站点怎么分工（插件已内建路由指引）

工具描述里写明了各自的数据特性，模型据此选择站点，**并强制要求先查证再回答**：

| 问题类型 | 应该查 | 站点优势 |
| --- | --- | --- |
| 角色是谁 / 有什么设定 / 身世经历 | 萌娘百科 | 叙述性内容，含剧情与设定细节 |
| 剧情讲了什么 / 世界观 | 萌娘百科 | 条目正文最详细 |
| 某句台词 / 某个梗的出处 | 萌娘百科 | 梗文化与用语条目 |
| 声优、Staff 的经历与轶事 | 萌娘百科 | 人物条目叙述完整 |
| **评分、排名、收藏数** | **Bangumi** | 结构化评分数据 |
| **哪年哪季播出、放送时间表** | **Bangumi** | 首播日与当季放送表 |
| **一共几集、分集标题** | **Bangumi** | 完整剧集数据库 |
| **谁配音（CV 名单）** | **Bangumi** | 角色—声优对应关系 |
| **制作人员（监督/脚本/音乐）** | **Bangumi** | Staff 表 |
| **有没有续作 / 该按什么顺序看** | **Bangumi** | 关联作品关系图 |
| 声优/角色的生日等档案字段 | Bangumi | 人物/角色档案 |

> 每个工具的 `description` 都包含一条硬约束：**涉及 ACGN 事实性问题必须先查询，不要凭记忆作答**；
> 一次没查到要换关键词/换站点/换工具，**不得直接编造**。

## 图片卡片

指令查询默认**只给关键信息**并渲染成图片，而不是把整篇文本刷屏：

| 卡片 | 用于指令 | 内容 |
| --- | --- | --- |
| **作品详情卡** `card_subject.html` | 条目 / 选择 / 唯一命中 | 封面、标题与原名、类型/平台/日期/集数 chips、大号评分与排名、标签、简介（约 170 字）、前 6 集、前 6 位角色与 CV |
| **萌百条目卡** `card_moegirl.html` | 萌百 / 选择（萌百条目） | 条目配图（消歧义页会借用同名词条的图）、章节数/字数 chips、**人物信息框字段**（本名/别号/发色/瞳色/身高/年龄/声优/萌点/所属团体…）与资料表字段（能力/素养判定/具体表现/就读学校/暗部…）、正文节选（约 260 字，已去除 `== 标题 ==` 与界面噪声）、章节标签 |
| **候选卡** `card_options.html` | 搜索命中多条 | 双列缩略图 + 编号 + 标题 + 类型/日期/评分，底部提示 `/冻鳗 选择 N`；萌百候选也会批量取缩略图 |
| **列表卡** `card_list.html` | 剧集 / 角色 / 相关 / 放送 / 人物 / 对比 / 推荐 | 左标签 + 主内容 + 右侧日期或 CV，最多 18 行并提示剩余条数 |
| **猜番卡** `card_quiz.html` | 猜番 | 封面 + A–D 四选项 + 提示 / 轮次 / 作答说明 |
| **今日新番卡** `card_digest.html` | 今日新番 / 每日日漫推送 | **4 列封面网格**（仅日漫）：封面、作品名、评分、开播日；单图最多 24 部，超出提示剩余数量；含空态/数据获取失败态 |

**实现方式**

- 模板是独立 HTML 文件（内联 CSS、无外部依赖），进程内缓存，通过 `Star.html_render(tmpl=..., data={"card": ...}, return_url=False, options={...})` 渲染；
- **画布尺寸可控**：模板内 `<meta name="viewport" content="width=820">`，渲染选项同时传 `viewport_width=820`、`viewport_height=1` 与 `full_page`，
  使画布宽度贴合卡片、高度贴合内容；即使旧版渲染服务忽略这些选项，`body` 固定 820px + 居中也保证留白左右对称；
- 配图由插件**经代理下载 → 缩放（封面 460px / 缩略图 260px）→ 转 JPEG → base64 内嵌**，渲染服务无需访问外网；
- 萌百候选图走 `prop=pageimages` **一次请求批量取多个标题**，并处理 `redirects/normalized` 别名；
- 文本在数据层统一 HTML 转义，避免 wiki 正文里的 `<` `&` 破坏排版；
- 渲染失败（例如 AstrBot 使用 **local/Pillow** 渲染策略时无法渲染 HTML 模板）会**自动降级为文本**，不会报错。

> ⚠️ **前置条件**：图片卡片需要 AstrBot 的文转图（T2I）使用 **remote 策略**（指向可用的 HTML 渲染服务）。
> 若 `t2i_strategy` 为 `local`（Pillow），HTML 模板会被拒绝 → 插件自动发文本。
> 也可在配置里把「输出形式」设为 `纯文本` 直接跳过渲染。

## 配置

面板 → **插件 → 我是冻鳗糕手 → 配置**：

> 全部配置项（共 29 项，含总开关、`network` / `bangumi` / `moegirl` / `anilist` / `trace_moe` / `subscriptions` / `reply`）也可以直接在
> **WebUI 控制台 → 配置** 中在线编辑：滑块/开关/下拉/密钥字段按 schema 自动生成，保存即热生效；`bangumi.access_token` 等 secret 字段不会回显，留空保持原值，勾选「清除已保存值」才会清除。

### 网络

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `proxy` | 空 | 留空为直连。**Docker 部署时填宿主机网关**，例如 `http://172.18.0.1:7890`；支持 `socks5h://172.18.0.1:7891` |
| `timeout` | 15 | 单次请求超时（秒）。走代理较慢时调大到 20~30 |
| `user_agent` | 插件默认 UA | 部分站点要求可识别 UA，建议保留或改成你自己的联系方式 |
| `bangumi_api_base` | `https://api.bgm.tv` | 直连不通时可换成自建反代 |
| `bangumi_fallback_api_base` | 空 | **Bangumi 备用地址**：主地址返回 5xx 时自动改用该地址 |
| `moegirl_api_base` | `https://zh.moegirl.org.cn` | 萌百主地址 |
| `moegirl_fallback_api_base` | `https://mzh.moegirl.org.cn` | 主地址失败时自动回退 |

### Bangumi

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enable` | true | 是否启用 |
| `access_token` | 空 | 可选。公开接口无需鉴权，填写后可用于需要登录的接口 |
| `search_limit` | 5 | 搜索返回条数 |
| `summary_max_chars` | 300 | 简介截断长度 |
| `retry_times` | 2 | **网关错误重试次数**（429/500/502/503/504，指数退避） |

### 萌娘百科（匿名只读，无需配置账号）

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enable` | true | 是否启用 |
| `search_limit` | 5 | 搜索返回条数 |
| `extract_max_chars` | 1200 | 正文截断长度 |

> 萌娘百科使用匿名公开接口查询：**不需要登录，也没有账号/Bot Password 配置项**。
> 搜索为标题前缀匹配（输入「御坂」能命中「御坂美琴」，输入「超电磁炮」不会命中）；
> 正文与配图接口匿名完全可用，只要知道准确的条目名就能正常查阅。

### AniList（公开 GraphQL，无需密钥）

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enable` | true | 是否启用 AniList；关闭后 `对比`/`本季`/`推荐` 会提示已关闭，不影响 Bangumi/萌百 |

### trace.moe（以图搜番，匿名配额）

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enable` | true | 是否启用 `以图搜番`；匿名配额约 100 次/24 小时/IP，注意不要滥用 |

### 订阅与每日简报

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enable` | true | 是否启用每日新番推送与后台定时发送 |
| `default_time` | `08:30` | 新开启会话的默认推送时间 HH:MM（**服务器本地时间**）；各会话可用 `/冻鳗 订阅 HH:MM` 单独覆盖 |

> **每个会话独立**保存 `enabled`（是否开启）与 `time`（推送时间），互不影响：可在聊天用 `/冻鳗 订阅 开启 [HH:MM]`、`/冻鳗 订阅 HH:MM`、`/冻鳗 订阅 关闭`（保留时间，可再次 `开启` 沿用）、`/冻鳗 订阅 时间 HH:MM`，也可在 **WebUI 控制台 →「订阅」页** 可视化配置。
> 推送内容**只有当日 Bangumi 放送表的新番**：名称 + 封面由 `card_digest.html` 渲染成一张图片（4 列网格，最多 24 部；超出会注明）；不再混入个人「在看」或昵称。
> 每日推送由插件后台循环（仅真实 AstrBot 宿主、检测到 `cron_manager` 时启动）通过 `context.send_message` 主动发送；同一轮多个到期会话共用一次渲染。
> **`qq_official` 平台不支持主动消息**；其他平台以实际适配器为准。订阅记录按会话存储，重载/重启后保留；机器人需保持在线才能按时发送（重启后到点会补发；渲染不可用时自动降级为文本）。

### 回复

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `render_mode` | 图片卡片 | `图片卡片`（默认）/`自动`（先卡片，失败转文本）/`纯文本` |
| `card_quality` | 92 | 卡片 JPEG 质量（40-100） |
| `card_show_cover` | true | 卡片是否显示封面/配图（关闭可减小体积） |
| `search_option_limit` | 10 | 候选清单最多显示条数 |
| `search_cover_limit` | 4 | 候选卡缩略图张数，0 关闭（省流量） |
| `session_ttl` | 900 | 候选/已选条目保留时间（秒） |
| `show_source_link` | true | 附带来源链接 |
| `cache_ttl` | 600 | 相同查询缓存时间（秒），0 关闭 |
| `max_concurrent` | 4 | 最大并发请求数 |

## 指令

| 指令 | 说明 |
| --- | --- |
| `/冻鳗 搜索 <关键词>` | 同时搜索萌娘百科与 Bangumi |
| `/冻鳗 萌娘 <关键词>` | 搜索萌娘百科条目 |
| `/冻鳗 番组 <关键词> [--类型 动画] [--排序 热度] [--数量 N]` | 搜索 Bangumi 条目 |
| `/冻鳗 动画 <关键词>` | 只在 Bangumi **动画** 分类搜索（支持 `--排序`/`--数量`） |
| `/冻鳗 书籍 <关键词>` | 只在 Bangumi **书籍** 分类搜索（支持 `--排序`/`--数量`） |
| `/冻鳗 游戏 <关键词>` | 只在 Bangumi **游戏** 分类搜索（支持 `--排序`/`--数量`） |
| `/冻鳗 音乐 <关键词>` | 只在 Bangumi **音乐** 分类搜索（支持 `--排序`/`--数量`） |
| `/冻鳗 三次元 <关键词>` | 只在 Bangumi **三次元（真人剧）** 分类搜索（支持 `--排序`/`--数量`） |
| **`/冻鳗 选择 <序号>`** | **从候选清单中选择条目并查看详情** |
| **`/冻鳗 列表`** | **重新显示上一次的候选清单** |
| `/冻鳗 条目 [ID\|名称]` | Bangumi 条目详情（简介/剧集/角色/**制作人员**）；不带参数用已选条目 |
| `/冻鳗 剧集 [ID\|名称] [集数]` | 剧集列表；不带参数用已选条目 |
| `/冻鳗 角色 [ID\|名称]` | 角色与声优；不带参数用已选条目 |
| `/冻鳗 相关 [ID\|名称]` | 关联作品（前作/续作/同系列）；不带参数用已选条目 |
| `/冻鳗 萌百 [条目名] [--章节 名称] [--简介]` | 萌百条目正文，自动附带**基本信息与资料表字段**；不带参数用已选条目 |
| `/冻鳗 放送 [星期]` | 每日放送，如 `/冻鳗 放送 星期三` 或 `/冻鳗 放送 3` |
| `/冻鳗 人物 <人物ID>` | Bangumi 人物资料 |
| `/冻鳗 人物 角色 <角色ID>` | Bangumi 角色资料 |
| `/冻鳗 作品 <人物ID> [数量]` | 人物参与作品列表（默认 20 部，最多 50），显示 staff 关系 |
| `/冻鳗 作品 角色 <角色ID> [数量]` | 角色登场作品列表（默认 20 部，最多 50），显示主角/配角等关系 |
| `/冻鳗 对比 [ID\|名称]` | Bangumi × AniList 多站评分对比（不带参数用当前选择） |
| `/冻鳗 本季 [数量]` | AniList 本季新番（按热度，默认 10 条，最多 25） |
| `/冻鳗 推荐 [ID\|名称]` | 基于 AniList 的相似作品推荐 |
| `/冻鳗 随机 [动画\|书籍\|游戏\|音乐\|三次元] [--年份 2020]` | 随机盲盒，从 Bangumi 高分池抽一部并展示详情卡 |
| `/冻鳗 以图搜番` | 同条消息附截图，识别动画/集数/时间点（trace.moe） |
| `/冻鳗 猜番` / `/冻鳗 猜 A-D` / `猜 提示\|跳过\|结束` | 群聊猜番小游戏 |
| `/冻鳗 登录` / `/冻鳗 账号` / `/冻鳗 登出` | Bangumi 个人令牌登录（**私聊提交**）/ 查看状态 / 退出 |
| `/冻鳗 想看\|在看\|看过\|搁置\|抛弃 [ID\|名称]` | 加入书架并设置状态（不带参数用当前选择） |
| `/冻鳗 评分 [ID\|名称] <0-10>` | 评分（如 `/冻鳗 评分 9` 用当前选择） |
| `/冻鳗 短评 <文本>` / `/冻鳗 短评 <ID> <文本>` | 写短评 |
| `/冻鳗 进度 [ID\|名称] <集数>` | 观看进度（动画/三次元按集，书籍按话；自动推送剧集收藏） |
| `/冻鳗 书架 [想看\|在看\|看过\|搁置\|抛弃]` | 查看个人书架与统计（列表卡） |
| `/冻鳗 统计` | 个人收藏统计（总数/状态/类型/平均分/最高分） |
| `/冻鳗 同步` | 与 Bangumi 账号双向同步（拉取远端 + 推送本地未同步修改） |
| `/冻鳗 订阅` | 查看本会话每日日漫推送状态（也可在 WebUI「订阅」页配置） |
| `/冻鳗 订阅 开启 [HH:MM]` / `/冻鳗 订阅 HH:MM` / `/冻鳗 订阅 时间 HH:MM` | **本会话**开启 / 设置时间（逐会话独立，不影响其他会话） |
| `/冻鳗 订阅 关闭` | 关闭**本会话**每日新番推送（保留原时间，可再次 `开启` 沿用） |
| `/冻鳗 今日新番` | **手动立即触发今日日漫新番图**：名称+封面渲染成一张图（仅日漫；不要求订阅；已开启订阅的会话会记为今日已推送，未订阅仅即时查看） |
| `/冻鳗 状态` | 查看运行状态、代理、数据源状态、已注册工具（en-US 会话返回英文） |
| `/冻鳗 偏好 [图片卡片\|自动\|纯文本\|默认]` | 查看/设置**当前会话**的输出形式；通过 `context.storage` 持久化，`默认` 清除偏好 |
| `/冻鳗 重载` | 重新读取配置（仅管理员） |
| `/冻鳗 指南`（别名 `用法`/`说明书`/`guide`） | 显示使用说明（en-US 会话返回英文帮助） |

> **为什么不叫「帮助」**：`帮助` / `help` 是最容易被其他插件重复注册的通用名。
> 本插件不使用 `帮助`、也不提供 `help` 别名，避免指令冲突。

### v1.4：个人书架 / Bangumi 账号双向同步

**登录（必须私聊）**

1. 浏览器登录 [bgm.tv](https://bgm.tv)，打开官方 [个人令牌生成页](https://next.bgm.tv/demo/access-token) 创建 Access Token；
2. **私聊机器人**发送 `/冻鳗 登录 <个人令牌>`（令牌等同密码，插件会拒绝在群聊中接收，请勿粘贴到群里）；
3. 登录后插件用 `GET /v0/me` 校验身份，记录**该 AstrBot 用户专属**的 `access_token` / username / nickname / UID；
   不同用户可同时登录各自账号，账号与书架按「平台 + 发送者 ID」隔离，互不可见；
4. `/冻鳗 账号` 查看登录状态（**不显示令牌**）；`/冻鳗 登出` 仅退出当前用户。

**书架与同步规则**

- 登录时自动拉取你 Bangumi 账号的全部收藏（最多 500 条）合并到本地书架；本地修改会**立即推送**到 Bangumi；
- `/冻鳗 同步` 执行双向同步：
  1. 先拉远端：本地无未同步修改的条目以远端为准（远端删除则本地移除；远端超过 500 条时不做删除判断，避免误删）；
  2. 本地有未同步修改（`dirty`）的条目**本地优先**，随后推送到 Bangumi（冲突数会在结果中提示）；
  3. 推送失败会保留 `dirty`，下次 `/冻鳗 同步` 重试（`/冻鳗 书架` 会显示「待同步」）；
- 状态：想看(1) / 看过(2) / 在看(3) / 搁置(4) / 抛弃(5)，对应 Bangumi 收藏类型；
- 进度：动画/三次元「看到第 N 集」通过 Bangumi **剧集收藏接口**逐集同步；书籍通过 `ep_status` 同步；游戏/音乐暂不支持进度；
- 评分 `0` 表示清除评分；评分/短评作用于新条目时默认加入「看过」；
- Bangumi v0 API **没有取消收藏接口**，因此本插件不提供「删除收藏」（可在 Bangumi 网页端操作后 `/冻鳗 同步` 拉取删除）。

**数据源与扩展**

- `/冻鳗 对比 <作品>`：Bangumi × AniList 评分/排名/集数/类型/标签对比（按标题+年份匹配 AniList；未匹配时只显示 Bangumi 并提示）；
- `/冻鳗 本季`：AniList 当季新番按热度；`/冻鳗 推荐`：AniList 相似作品推荐（默认过滤成人内容）；
- `/冻鳗 随机 [分类] [--年份 YYYY]`：从 Bangumi 排行前 200 中随机抽取；
- `/冻鳗 以图搜番`：截图与指令必须在同一条消息中；插件优先走自己的代理下载图片并以 multipart 上传 trace.moe；返回 AniList 标题/集数/时间段/相似度，并尽量附上 Bangumi 条目链接（匿名额度约 100 次/24h/IP）；
- `/冻鳗 猜番`：从 Bangumi 高分池随机出 4 选 1 封面题；`/冻鳗 猜 A-D` 或 `1-4` 作答，`提示`/`跳过`/`结束` 控制；答对自动展示作品详情并累计本会话得分；题目池需要条目有封面；
- **隐私**：个人令牌仅保存在 `context.storage`，不写入日志、不显示在 `/账号` 或 Dashboard 中；Dashboard 只显示「已登录用户数 / 收藏总条数 / 订阅数」。

### v1.4.2：逐会话每日新番推送（v1.4.3 起仅日漫）

![今日日漫新番图（真实 Bangumi 放送表 · 仅日漫 7 部）](docs/screenshots/digest-card.jpg)

- **每个会话独立配置**：订阅记录按会话（群 / 私聊）保存，各自拥有 `enabled` 与 `time`，互不影响；
  - `/冻鳗 订阅`：查看本会话是否开启、时间、上次推送；
  - `/冻鳗 订阅 HH:MM`：设置时间并开启；`/冻鳗 订阅 开启 [HH:MM]`：开启（可顺带改时间）；
  - `/冻鳗 订阅 时间 HH:MM`：只改时间并开启；`/冻鳗 订阅 关闭`：只关闭本会话，**保留时间**；
  - 关闭后再 `/冻鳗 订阅 开启` 会沿用原时间；其他会话的开关与时间完全不受影响。
- **推送内容只有当日更新的日漫**（v1.4.3 加入筛选）：取 Bangumi 当日放送表并过滤非日漫，把作品名称与封面渲染成**一张图片**（`card_digest.html`，4 列网格，最多 24 部，按当日总数注明是否超出）；不再包含个人「在看」或昵称。
- **`/冻鳗 今日新番`**：任何会话都可**手动立即触发**今日日漫新番图（默认走图片卡片；`纯文本` 偏好或渲染失败时降级文本）；不要求已订阅；未订阅会话仅即时查看、不产生订阅记录；已开启订阅的会话手动触发后会把今天记为已推送，避免当天定时重复（不改变 enabled / 时间）。
- **后台推送**：真实 AstrBot 宿主（有 `cron_manager`）下每 30 秒检查到期订阅；同一轮所有到期会话**共用一次抓取与渲染**，通过 `context.send_message` 发送图片（失败时改发文本）；`qq_official` 不支持主动消息；重启后到点补发。
- **全局配置** `subscriptions.enable` / `subscriptions.default_time` 仍存在（WebUI 配置页可改）；`default_time` 只作为新开启会话的默认值，逐会话时间优先。

### v1.4.3：仅日漫筛选 + WebUI 逐会话订阅管理

**日报仅保留日漫**

- 对当日 Bangumi 放送表的每一条读取条目详情，按 `meta_tags` → `tags` → infobox 国家/地区 → 日文假名 / 日本电视台 / `.jp` 官网等证据判定；只有判定为**日漫**才进入日报；
- 国产 / 国漫 / 中国、欧美 / 美漫 / 美国、韩国、法国等他国条目排除；同时带日本与他国标签的合拍作品按「仅日漫」排除；无任何证据的条目保守排除（仅标题假名作为详情缺失时的回退）；
- 实测 2026-12-24（周四）当日放送 **12 部 → 仅保留 7 部日漫**（大理寺日志、狂王、仙逆、熊出没等国产 4 部 + 美国 1 部全部被过滤）；条目详情走 HTTP 缓存，同一轮多个到期会话只筛选 / 下载封面 / 渲染一次；
- `card_digest.html` 标题改为「今日更新的日漫」与「仅日漫」标签；文本降级与 `/冻鳗 今日新番` 同样只包含日漫；其他命令（如 `/冻鳗 放送`）仍展示完整放送表。

**WebUI 新增「订阅」标签页：逐会话配置开关与推送时间**

- 列出**全部**会话订阅（含已关闭记录）：群聊 / 私聊标签、原始 `unified_msg_origin`、关联用户、上次推送、更新时间；顶部统计「已开启 / 已关闭 / 全部记录 / 默认时间」；
- 每一行直接切换**开关**、修改**推送时间**（`HH:MM`）后点「保存」——只影响该会话，立即写入 `context.storage` 并刷新订阅计数；
- 「**添加会话订阅**」：填写 `unified_msg_origin`（如 `aiocqhttp:GroupMessage:123456789`）、推送时间、初始开关；`scope` 可留空自动推导（群聊 → `group:平台:群号`；私聊保持原文），AstrBot 开启会话隔离导致推导不符时可手动填；
- 「**移除**」删除整条订阅记录（带确认）；只想暂停请关闭开关后保存——保留原时间，随时可重新开启；
- 全局 `subscriptions.enable` 关闭时页面显示黄色警告：逐会话配置仍可保存，但不会推送，直到在「配置 → 订阅与每日简报」打开；
- 与聊天指令双向一致：WebUI 保存后 `/冻鳗 订阅` 立刻看到新的开关与时间；反之聊天里创建的订阅会出现在「订阅」页。

### v1.4.4：AstrBot 4.30.5 真实 KV 存储兼容修复

- **根因**：你截图里的 `新增订阅失败：Internal server error` 不是输入问题。AstrBot 4.30.5 的 `Context` **没有 `storage` 属性**（`context.storage` 是更新版文档/接口），插件持久化应使用 Star 继承的 `get_kv_data / put_kv_data / delete_kv_data`；旧代码 `getattr(context,"storage",None)` 在 4.30.5 上恒为 None，保存订阅时抛出「没有可用存储」；同时 `webui.py` 把真实 `error_response(message, *, status_code=...)` 的 `status_code` 当位置参数传，异常处理里再次 `TypeError`，被宿主兜底成通用 `Internal server error`。
- **修复**：
  - 新增 `core/storage.py`：`resolve_storage()` 自动选择新版 `context.storage` 或 AstrBot 4.30.5 的 Star KV 适配器 `PluginKVStorage`；Star KV 没有列出 key 的 API，适配器用持久化索引键记录业务键，支持 `keys()` 枚举且对调用方透明；
  - `main.py` 统一初始化 `self.storage = resolve_storage(self, context)`；预选/偏好（`commands.py` / `prefs.py`）、账号与书架（`userdata`）、逐会话订阅（`features.py` / `console.py`）全部改走 `self.storage`；在同一版本内升级后数据照常保留；
  - `webui.py` 所有 `_error_response(...)` 改为关键字 `status_code=...`；校验失败现在会显示具体中文错误（如时间格式、缺少会话标识）而不是 500；
  - `tests/test_real_host.py` 改为真实 4.30.5 形态：**移除 `context.storage`**，使用真实 Star KV 完成订阅保存/读回；新增 `tests/test_storage_compat.py`（40 项）覆盖 KV 适配器/索引/模拟重载、偏好/账号/书架/订阅持久化、用户输入 `default:GroupMessage:523528830` 复现、无存储宿主可读错误、关键字-only `error_response` 回归。
- 实测：在无 `context.storage` 的真实 AstrBot 4.30.5 中，`default:GroupMessage:523528830` 新增订阅成功（`group:default:523528830`），重载后可读回；真实宿主测试 **61 项**全过。
- ⚠️ 升级到 v1.4.4 并重载插件后，之前因 4.30.5 缺少存储而未成功保存的登录/书架/偏好/订阅需要重新操作一次（此前在 4.30.5 上实际未写入任何数据）。

### WebUI 控制台（v1.4.1 起）

新版 AstrBot 的插件详情页提供一个「**控制台**」视图（`views/dashboard/`），采用侧栏 + 分页布局、玻璃拟态卡片、渐变主按钮、暗色主题与响应式设计，包含四个标签页：

**① 总览**

- 6 个统计卡：数据源 / 已登录用户 / 书架收藏 / 新番订阅 / 活跃会话 / LLM 工具；
- 四数据源状态与能力标签（Bangumi / 萌娘百科 / AniList / trace.moe），异步检测结果内联显示耗时与消息；
- 扩展功能（书架、订阅、猜番/盲盒）、运行配置摘要、会话状态、已注册工具和四源页脚链接；
- 「**测试连通性**」按钮：同时探测四个数据源并给出成功数量横幅。

**② 配置（全部 29 个配置项，编辑后热生效）**

- 表单**直接由 `config.schema.json` 动态生成**，覆盖总开关、`network`（7）、`bangumi`（5）、`moegirl`（3）、`anilist`（1）、`trace_moe`（1）、`subscriptions`（2）、`reply`（9）；
- 按字段类型自动渲染：布尔 → 开关；整数 → 滑块 + 数字输入（带 min/max/step）；下拉 → 选项 + 副标题；字符串 → 输入框；secret → 密码框 + 已配置状态；
- **修改提示**：有未保存修改时显示 `● 有未保存修改`；「重置」恢复上次加载值；「保存并应用」提交后返回新状态并自动刷新页面数据；
- **安全**：`bangumi.access_token` 只显示「已配置 / 未设置」，API 永不回传明文；留空表示保持原值，输入新值才更新；「清除已保存值」单独提交 `clear` 列表；
- **服务端校验**：未知键拒绝、类型/整数/布尔校验、选项校验、滑块越界自动 clamp、`default_time` 规范为 `HH:MM`；保存失败会回滚内存配置并恢复运行状态；
- 保存后自动 `_apply_config()` 热应用（重建客户端/工具/摘要），并刷新书架/订阅计数。

**③ 订阅（逐会话每日日漫推送管理）**

- 逐会话列出全部订阅（含已关闭）：状态开关、推送时间、上次推送、关联用户、会话标签与 `unified_msg_origin`；
- 每行可切换开关 / 修改时间后「保存」；「添加会话订阅」支持填 `unified_msg_origin` + 时间 + 初始开关 + 可选 `scope`；「移除」带确认；
- 顶部统计已开启 / 已关闭 / 全部记录 / 默认时间；全局开关关闭时显示警告；
- 详见上文「v1.4.3：仅日漫筛选 + WebUI 逐会话订阅管理」。

**④ 用户账号（Bangumi 登录信息管理）**

- 列出所有已登录用户的**公开摘要**：昵称、`@username`、UID、用户标识（`平台:发送者ID`）、登录时间、上次同步时间、书架条数、待同步条数；**永不返回或显示 access_token**；
- 管理员可为任意 AstrBot 用户**绑定 / 更新** Bangumi 个人令牌：经 `GET /v0/me` 校验后保存，并立即拉取同步；
- 支持**立即同步**、**退出登录**（保留本地书架）、**清空本地书架**（不影响 Bangumi 网站收藏）——后两者带确认提示；
- 表单提交后会**立即清空令牌输入框**；错误提示也不回显令牌；令牌只保存在插件 `context.storage` 中。

**后端 API 路由**（`context.register_web_api`，旧版 AstrBot 无此 API 时静默跳过）：

| 路由 | 方法 | 说明 |
| --- | --- | --- |
| `/{插件名}/status` | GET | 总览状态（不含任何密钥） |
| `/{插件名}/check` | POST | 四数据源连通性探测 |
| `/{插件名}/config` | GET / POST | 读取动态配置表单（secret 仅 `has_value`）/ 校验并保存全部配置 |
| `/{插件名}/accounts` | GET | 已登录用户公开摘要列表 |
| `/{插件名}/accounts/action` | POST | `bind` / `logout` / `clear_shelf` / `sync` 账号管理动作 |
| `/{插件名}/subscriptions` | GET | 逐会话订阅列表（含已关闭记录、全局开关与默认时间） |
| `/{插件名}/subscriptions/action` | POST | `save`（更新开关/时间或按 session 新增）/ `delete`（移除整条记录） |

> 全部路由沿用 AstrBot Dashboard 的登录鉴权；响应均为业务 JSON（不含 token）。

前缀以你 AstrBot 的 `wake_prefix` 为准（`/`、`.`、`。` 等）。

> **关于自然语言路径**：LLM 工具调用不经过「候选清单 + select」流程（模型会自行挑选最匹配的条目），
> 候选选择是针对**指令查询**设计的交互。两种入口共用同一套客户端与代理配置。
> 自然语言路径返回文本（便于模型直接引用），指令路径返回图片卡片。

## LLM 工具

注册的工具名（自然语言触发，无需指令）：

`moegirl_search`、`moegirl_article`、`bangumi_search`、`bangumi_subject`、
`bangumi_episodes`、`bangumi_characters`、`bangumi_related`、`bangumi_calendar`、`bangumi_person`

## 条目名找不到时怎么办（自动标题回退）

萌百的**消歧义页会把并不存在的条目名也写成链接样式**。例如条目「贝阿朵莉切」的正文里有：

```
贝阿朵莉切(魔女)————《海猫鸣泣之时》系列的登场角色。
贝阿朵莉切(蔚蓝档案)————《蔚蓝档案》的登场角色。
```

其中 `贝阿朵莉切(魔女)` **并不是独立条目**，AI 若照抄这个名字去查就会失败。为此插件做了四级自动回退：

| 顺序 | 尝试的标题 | 示例 |
| --- | --- | --- |
| 1 | 原样 | `贝阿朵莉切` |
| 2 | 括号**成对**全角/半角互换 | `贝阿朵莉切（蔚蓝档案）` → `贝阿朵莉切(蔚蓝档案)` ✅ |
| 3 | 去掉末尾括号的主条目（会校验该页确实提到原名） | `贝阿朵莉切(魔女)` → `贝阿朵莉切` |
| 4 | 「·」分隔名的主名 | `贝阿朵莉切·卡丝缇莉奥妮` → `贝阿朵莉切` |

命中回退时返回内容会带一行来源说明。若四级都失败，会返回 opensearch 的相近条目清单，方便换名再查，而不是只回一句「查不到」。

## Bangumi 网关 500/502

经代理访问 `api.bgm.tv` 时，代理节点到 Bangumi 的链路偶发故障会返回 **nginx 500/502**（不是插件问题）。插件会：

1. 对 429/500/502/503/504 **指数退避重试**（`retry_times` 可调）；HTTP 层还会按 host 限制请求频率，遇到 429 优先遵循 `Retry-After`（无该头时按 1s/2s 退避，最多 2 次重试）；
2. 若配置了 `bangumi_fallback_api_base`，主地址失败后**自动换备用地址**再试；
3. 全部失败时给出可读提示（而不是整页 HTML）：

> Bangumi 网关暂时不可用（HTTP 502）。通常是代理节点到 Bangumi 的链路异常，可稍后重试、切换 Clash 节点，或在插件配置里设置「Bangumi 备用 API 地址」。

## 常见问题

| 现象 | 原因与处理 |
| --- | --- |
| Bangumi 请求超时 | 国内直连被 DNS 污染/阻断。在插件配置里填代理（Docker 用 `http://172.18.0.1:7890`），并把 `timeout` 调到 20~30 |
| **Bangumi 返回 500/502（nginx）** | 代理节点到 Bangumi 的链路故障，不是插件问题。插件已自动重试 + 可配备用地址；若持续 502，请**切换 Clash 节点**或稍后再试 |
| 萌百搜索只能前缀匹配 | 萌娘百科采用**匿名公开接口**，只提供标题前缀匹配（`opensearch`），属正常行为。输入「御坂」能命中「御坂美琴」；想搜某个作品的角色，可尝试用角色名/作品名开头再搜索 |
| 萌百返回 `action-notallowed` | 该接口对匿名访问不开放（如 `list=search`、`parse`），插件已改用匿名可用的 `opensearch` / `extracts` / `pageimages`，正常查询不会触发；若持续出现请反馈 |
| 萌百条目改了名 / 同名角色搜不到 | 插件自带四级标题回退与 opensearch 候选建议；同名角色请带作品名括号查询（如「某某(作品名)」） |
| 搜索后 `/冻鳗 选择` 说没有清单 | 候选状态默认保留 900 秒，超时需重新搜索；跨群不共享。候选/已选条目会写入 `context.storage`，重载/重启后仍可恢复（仍在 TTL 内） |
| 萌百信息框/资料表字段缺失 | 插件只解析 `.moe-infobox`（含旧版 `table.moe-infobox`）与 `.acml-dataPanel`；极少数特殊模板可能不识别，此时卡片/文本自动退化为旧版（正文节选），不影响查询 |
| WebUI 配置改错了 / 想恢复默认 | 控制台「配置」页点「重置」只会还原未保存修改；已保存的错误值可查 `config.schema.json` 默认值后手动改回，或到 AstrBot 插件配置页恢复；`network.timeout` 等滑块字段超出范围会被后端 clamp |
| WebUI 保存订阅 / 登录 / 偏好报 Internal server error | v1.4.3 及以前在 **AstrBot 4.30.5** 上会出现：4.30.5 的 `Context` 没有 `storage`，应使用 Star KV（`get_kv_data` 等）。v1.4.4 已自动适配（`core/storage.py`），无需配置/迁移；升级插件并重载后重新保存即可；若仍报错，请把 `[冻鳗]` 日志或浏览器 Network 的面板响应发给开发者 |
| 为什么之前登录/偏好/订阅好像没保存？ | AstrBot 4.30.5 上旧版把 `context.storage` 当持久化入口但该属性不存在，所以实际未写入；v1.4.4 起预选、偏好、Bangumi 账号/书架、逐会话订阅全部走真实插件 KV，v1.4.4 之后的操作会正常持久化，升级前未写入的数据需重新操作 |
| 数据存在哪里？升级 AstrBot 会丢吗？ | 存在 AstrBot 的插件 KV 数据（新版 `context.storage` 与 4.30.5 的 Star `get_kv_data` 共用同一份插件存储），键名带版本前缀 `bangumi:account:v1:*` / `shelf:v1:*` / `digest:v1:*` / `pref:render_mode:*` / `selection:state:*`；插件重载/AstrBot 升级默认保留，无需手动迁移 |
| WebUI 配置里的 Access Token 显示为空 | 这是安全设计：secret 字段不会回显已保存值，只显示「已配置」。留空保存 = 保持原值；要改就填新值，要清除就勾选「清除已保存值」后保存 |
| WebUI 用户账号页看不到用户标识 | 让用户在聊天中私聊机器人发送 `/冻鳗 账号` 查看；标识格式为 `平台:发送者ID`（如 `aiocqhttp:123456789`）。也可直接由管理员在控制台绑定 |
| 管理员在 WebUI 退出登录后书架还在 | 「退出登录」只清 Bangumi 令牌、保留本地书架；需要清空请再点「清空书架」（仅清本地，不动 Bangumi 网站收藏） |
| WebUI 面板打不开 / 配置页空白 | 需要支持插件 Web API/View 的 AstrBot（建议 4.30+）；老版本只能用聊天指令与 AstrBot 自带插件配置页。确认从 AstrBot Dashboard 的插件页打开 |
| 登录提示令牌无效/过期 | 到 https://next.bgm.tv/demo/access-token 重新生成个人令牌（约 1 年有效），**私聊**发送 `/冻鳗 登录 <新令牌>`；不要在群里粘贴令牌 |
| 群里发送 `/冻鳗 登录 <令牌>` | 插件会拒绝并提示私聊；请立刻撤回群消息，并到 Bangumi 令牌页吊销旧令牌后重新生成 |
| 书架修改没有出现在 Bangumi | 看 `/冻鳗 书架` 是否有「待同步」；有则发送 `/冻鳗 同步` 重试；`/冻鳗 账号` 可确认登录账号是否是你预期的账号 |
| 同步后本地少了一些收藏 | `/冻鳗 同步` 会拉取远端删除；若远端收藏超过 500 条会跳过删除判断。先确认 Bangumi 网页端收藏状态 |
| 每日新番推送没收到 | ① 先在对应会话发 `/冻鳗 订阅`（或在 **WebUI → 订阅** 页确认该会话已开启且时间已到，服务器本地时间）；② 每个会话独立，群里的订阅不会在私聊生效；③ 宿主 `send_message` 是否支持该平台（qq_official 不支持主动消息）；④ 看日志 `[冻鳗] 发送今日新番失败`；⑤ 重启后到点会补发；⑥ 可用 `/冻鳗 今日新番` 立即验证数据与图片渲染 |
| 不想收每日推送 / 只想关掉某个群 | 在对应会话发送 `/冻鳗 订阅 关闭`（只影响该会话并保留原时间）；其他会话照常推送；随时 `/冻鳗 订阅 开启` 可沿用原时间恢复 |
| 今日新番图和以前不一样 / 为什么没有我的追番 | v1.4.2 起推送只保留**当日 Bangumi 放送的日漫**（名称+封面一张图，最多 24 部），个人在看/追番不再混入；想按自己的书架看请用 `/冻鳗 书架` / `/冻鳗 放送` |
| 为什么日报里只有日漫？国产 / 欧美动画去哪了 | v1.4.3 起日报仅保留日漫：按 Bangumi 的 `meta_tags` / `tags` / 国家地区字段与日文假名、日本电视台/官网证据判定；国产/国漫/中国、欧美/美漫/美国、韩国、法国等以及带外国标签的合拍条目会被过滤；无证据条目保守排除。查看完整放送表请用 `/冻鳗 放送` |
| 怎样在 WebUI 给某个群 / 私聊单独开关订阅、改时间 | 打开控制台 →「订阅」页：每行切换开关、改时间后点「保存」；或点「添加会话订阅」填 `unified_msg_origin`（群聊 `平台:GroupMessage:群号`，私聊 `平台:FriendMessage:用户ID`）与时间，`scope` 留空自动推导；「移除」会删整条记录（带确认），只暂停请直接关开关保存 |
| 不知道某个会话的 unified_msg_origin | 让用户在对应会话发送 `/冻鳗 订阅 开启 08:30`，该会话会自动出现在 WebUI「订阅」页并显示原始标识；之后可在页面直接调整开关/时间，也可把标识复制给管理员用于新增 |
| 今日新番只有文本没有图片 | 检查 `render_mode` 是否为图片卡片、AstrBot T2I 是否为 remote 策略、模板 `templates/card_digest.html` 是否存在；渲染不可用时自动降级文本（名称/评分/日期仍完整） |
| 以图搜番没有结果 / 配额不足 | 同一消息附清晰截图、裁剪到画面主体；trace.moe 免费匿名配额约 100 次/24h/IP，用尽次日恢复；不要上传真人照片等无关图片 |
| 对比/推荐显示 AniList 未匹配 | AniList 对中文标题匹配较弱；可尝试用原名/罗马音（如 `Steins;Gate`）或直接在 Bangumi 用 ID 指定；推荐目前以动画为主 |
| 猜番没反应/题目太少 | 猜番池来自 Bangumi 高分动画（前 50 需有封面）；若图片下载失败会退化为纯文字选项；可在群里发送 `/冻鳗 猜番` 重新出题 |
| 订阅/书架/账号数据在哪 | 全部保存在 AstrBot 的 `context.storage`（按插件隔离的 JSON 键值），不会上传第三方；个人令牌等同密码，请妥善保管登录设备与备份 |
| 触发 HTTP 429 | 已按 host 限速并自动退避重试 2 次；若仍失败，日志会有黄色 warning，稍后重试即可。萌百匿名全文搜索页面本身可能返回 429，插件不依赖该接口 |
| 条目名明明存在却查不到 | 多为「消歧义页链接了并不存在的条目名」，插件已内置四级标题回退；若候选里确实没有，请用更完整的条目名（如 `某某(作品名)`）再查 |
| 模型的回答仍然不查资料 | 工具描述已强制要求「先查证」；请确认模型支持 function calling，并在人格设定里补充「回答 ACGN 问题必须先调用工具查询」 |
| 候选清单没有封面图 | Bangumi 候选用条目封面；萌百候选用 `prop=pageimages` 批量取图（部分条目确实没有配图）。`search_cover_limit=0` 会关闭缩略图 |
| **图片卡片没有出现 / 只发文字** | ① 配置「输出形式」是否为 `图片卡片`；② AstrBot 的 T2I 是否为 **remote** 策略（local/Pillow 不支持 HTML 模板）；③ 看日志「图片卡片渲染不可用」。可先用 `render_mode=自动` |
| 卡片里没有配图 | 检查 `card_show_cover`；或配图下载失败（代理不通、站点限制）。日志 `[冻鳗] 卡片配图下载失败` 会给出原因 |
| **卡片右侧/底部留白过大** | 已通过 `<meta viewport width=820>` + `viewport_width=820` + `full_page` 修复；旧服务忽略这些选项时卡片水平居中，留白左右对称 |
| **卡片底部被裁切** | 渲染服务 `full_page` 未生效时会按视口高度截图；可关闭 `card_show_cover` 减小高度，或改用 `纯文本` |
| 提示缺少 `aiohttp-socks` | 配置了 SOCKS 代理但未安装：`pip install aiohttp-socks`，或改用 `http://` 代理 |
| 指令无响应 | 检查总开关与对应数据源的 `enable`；`/冻鳗 状态` 可看到注册了哪些工具。说明指令是 `/冻鳗 指南` |
| 自然语言不触发工具 | 工具列表变更后需 **重载插件/重启 AstrBot**；另外确认所用模型支持 function calling |
| 插件卡片没有封面图 | 确认插件目录下存在 `logo.png`（AstrBot 只认这个文件名），然后重载插件/刷新面板 |
| 想改用反代 | 修改 `bangumi_api_base` / `moegirl_api_base` 指向自建反代即可 |

## 支持的平台

`aiocqhttp`、`qq_official`、`telegram`、`discord`、`lark`、`wecom`、`slack`、`kook`、`satori`、`misskey`

（插件只依赖 AstrBot 的消息事件与文本/图片回复能力，因此上述平台均可运行。）

## 开发与测试

本插件自带测试脚本，**无需安装 AstrBot** 即可运行（用桩替代 `astrbot` 包）：

```bash
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install aiohttp pydantic mcp jsonschema deprecated jinja2 Pillow ruff

python tests/test_core.py                  # 解析器/格式化器/代理
python tests/test_cards.py                 # 卡片整形/模板渲染/图片编码
python tests/test_routing.py               # 站点分工 + 标题回退
python tests/test_selection.py             # 候选选择流程
python tests/test_tools_contract.py        # FunctionTool 契约
python tests/test_plugin_smoke.py          # 插件实例化/注册/热更新
python tests/test_v14_features.py          # v1.4：AniList/trace/书架同步/逐会话订阅/今日日漫/猜番
python tests/test_webui_console.py         # WebUI：配置校验/保存回滚/账号管理/逐会话订阅/路由/前端静态
python tests/test_storage_compat.py        # AstrBot 4.30.5 KV 存储兼容 + error_response 关键字回归
python tests/test_market_compliance.py     # 上架规范自检（metadata/包体/依赖）
python tests/verify_live.py --proxy http://127.0.0.1:7890   # 联网端到端

# 真实 AstrBot 宿主 & Dashboard 浏览器测试（CI 独立 job）
python -m pip install playwright && python -m playwright install chromium
python tests/test_dashboard_e2e.py         # 控制台 UI（总览/配置/订阅/账号/错误路径，103 项 Playwright）
python -m pip install astrbot==4.30.5
python tests/test_real_host.py             # 真实注册表 / 45 个指令 / 9 个工具 / 真实 KV 存储
```

当前全部用例：**离线 1054 项 + 联网 35 项，共 1089 项全部通过**；另有 Dashboard 浏览器 E2E **103 项**、真实 AstrBot 4.30.5 宿主测试 **61 项**（CI `host-compat` job）。

卡片视觉预览（需要 `playwright` 与 chromium）：

```bash
python tests/render_preview.py --proxy http://127.0.0.1:7890
# 生成 tests/_preview/card_{subject,moegirl,options,list}.png
```

代码风格：遵循 AstrBot 开发原则，使用 `ruff` 检查与格式化。

```bash
ruff check .
ruff format --check .
```

## 目录结构

```
astrbot_plugin_acgn_query/
├── __init__.py             # 导出插件类
├── main.py                 # 插件入口：配置/生命周期 + 指令注册壳（AstrBot 按模块路径绑定 handler）
├── commands.py             # CommandsMixin：基础 23 个指令实现体 + 搜索/卡片/发送辅助
├── features.py             # FeatureCommandsMixin：AniList/书架/登录/订阅/猜番/以图搜番等 21 个新指令 + 调度
├── prefs.py                # PrefsMixin：每会话渲染偏好（context.storage 持久化）
├── webui.py                # WebUIMixin：Dashboard 状态/连通性/配置/用户账号 API（无密钥）
├── constants.py / texts.py # 元信息常量 / 中英文帮助文本
├── CONTRIBUTING.md         # 贡献指南（开发约定/结构/发布流程）
├── metadata.yaml           # 插件元信息（市场据此生成 plugin_id）
├── config.schema.json      # 新版配置 schema（AstrBot 新文档推荐文件名）
├── _conf_schema.json       # 旧版配置 schema（兼容旧版 AstrBot，内容与上面一致）
├── .astrbot-plugin/        # i18n：i18n/en-US.json（插件名/描述/配置项英文文案）
├── .github/workflows/ci.yml # CI：ruff + Python 3.10/3.12 离线测试 + 合规 + Dashboard E2E + 真实 AstrBot 宿主
├── .github/ISSUE_TEMPLATE/  # Bug 反馈 / 功能建议模板
├── requirements.txt        # 依赖（aiohttp）
├── logo.png                # 插件面板外显封面图（AstrBot 约定文件名）
├── LICENSE                 # MIT
├── CHANGELOG.md            # 更新日志
├── PUBLISH.md              # 上架市场发布清单（维护者用）
├── docs/screenshots/       # README 截图
├── views/dashboard/        # WebUI 控制台（index.html / app.js / style.css，四标签页 / 暗色 / 响应式）
├── README_EN.md            # 英文简明说明
├── templates/              # 图片卡片模板（内联 CSS，无外部依赖）
│   ├── card_subject.html   # 作品详情卡：封面+评分+标签+简介+剧集+角色CV
│   ├── card_moegirl.html   # 萌百条目卡：配图+正文节选+章节
│   ├── card_options.html   # 候选卡：缩略图+编号+提示
│   ├── card_list.html      # 列表卡：剧集/角色/相关/放送/人物/对比/推荐
│   ├── card_quiz.html      # 猜番卡：封面 + 四选项
│   └── card_digest.html    # 今日新番卡：4 列封面网格 + 名称 + 评分/开播日
├── core/
│   ├── http.py             # HTTP 客户端：代理/超时/并发/缓存/按 host 限速/429 退避/图片分块下载
│   ├── utils.py            # 文本处理与格式化工具
│   ├── cards.py            # 卡片数据整形（关键信息裁剪 + HTML 转义 + wiki 噪声清洗）
│   ├── render.py           # 卡片渲染器：模板缓存 + 图片 base64 内嵌 + 失败降级
│   ├── selection.py        # 候选清单与「选择后再看详情」的会话状态（可导出/恢复）
│   ├── moegirl.py          # 萌娘百科客户端 + 标题回退解析 + 配图 + 格式化器 + 信息框文本化
│   ├── wikiinfo.py         # 零依赖 HTMLParser：解析信息框/资料表（含旧版 table.moe-infobox）
│   ├── logging_utils.py    # 失败日志分级（HttpError→warning，未知异常→error+堆栈）
│   ├── bangumi.py          # Bangumi 客户端 + 登录/收藏/剧集进度/浏览 + 格式化器
│   ├── anilist.py          # AniList GraphQL 客户端（搜索/本季/推荐/标题匹配）
│   ├── tracemoe.py         # trace.moe 以图搜番客户端（multipart 上传/成人过滤）
│   ├── shelf.py            # 个人书架模型 / 多用户账号存储 / 双向同步
│   ├── digest.py           # 逐会话订阅存储 / 到期判断 / 仅日漫筛选与文本降级
│   ├── quiz.py             # 猜番出题 & 作答解析
│   ├── providers.py        # Provider 注册表 / 能力矩阵 / Dashboard 数据源
│   ├── storage.py          # 存储兼容层：context.storage ↔ AstrBot 4.30.5 Star KV（含 key 索引）
│   └── console.py          # WebUI 控制台后端：schema 动态表单 / 配置校验保存回滚 / 用户登录信息管理 / 逐会话订阅管理
├── tools/
│   └── acgn.py             # 9 个 FunctionTool（信息框注入、人物/角色作品、handler 依赖绑定）
└── tests/
    ├── test_core.py            # 解析器/格式化器/代理 离线测试 + 联网联调
    ├── test_cards.py           # 卡片整形/模板渲染/图片编码测试
    ├── test_routing.py         # 站点分工指引 + 标题回退四级流程测试
    ├── test_selection.py       # 候选选择流程测试
    ├── test_tools_contract.py  # 复刻 AstrBot FunctionTool 契约测试
    ├── test_plugin_smoke.py    # 插件实例化/注册/中文指令/图卡降级/热更新测试
    ├── test_v14_features.py    # v1.4 功能：AniList/trace/书架同步/逐会话订阅/仅日漫筛选/今日新番/猜番/模板
    ├── test_webui_console.py   # WebUI：配置覆盖/校验回滚/账号管理/逐会话订阅/路由/前端静态
    ├── test_storage_compat.py  # AstrBot 4.30.5 KV 适配器/索引/重载/无存储错误/error_response 关键字
    ├── test_market_compliance.py # 上架规范自检
    ├── test_dashboard_e2e.py   # 控制台 Playwright 浏览器 E2E（总览/配置/订阅/账号/错误路径）
    ├── test_real_host.py       # 真实 AstrBot 注册表 + FunctionTool + 真实 KV 冒烟
    ├── verify_live.py          # 两数据源端到端联网验证（支持 --proxy）
    └── render_preview.py       # 卡片视觉预览（真实数据 + Playwright 截图）
```

## 灵感与致谢

- 卡片渲染思路参考了 [astrbot_plugin_bilibili](https://github.com/Soulter/astrbot_plugin_bilibili) 的 `html_render` 用法与模板组织方式（仅参考实现思路，未复制其代码）；
- 2026-12 的官方文档 + 头部市场插件对照审计见 [docs/OPTIMIZATION_AUDIT.md](docs/OPTIMIZATION_AUDIT.md)；
- 插件结构、配置 schema 与元数据格式遵循 [AstrBot 插件开发文档](https://docs.astrbot.app/dev/star/plugin-new.html) 与 [插件市场规范](https://docs.astrbot.app/dev/plugin-market/)；
- 数据来源：[萌娘百科](https://zh.moegirl.org.cn/)（CC BY-NC-SA 等，详见站点声明）、[Bangumi 番组计划](https://bgm.tv/)（数据版权归 Bangumi 及贡献者所有）、[AniList](https://anilist.co/)（公开 GraphQL 数据）、[trace.moe](https://trace.moe/)（以图搜番，匿名配额）；
- 本项目与上述站点无隶属关系，请遵守各站点的使用条款与速率限制。

## 许可证

[MIT](LICENSE)

更新记录见 [CHANGELOG.md](CHANGELOG.md)。
