# 我是冻鳗糕手 · astrbot_plugin_acgn_query

[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.16-00A4FF)](https://astrbot.app)
[![Version](https://img.shields.io/badge/version-1.3.0-FF6FB5)](CHANGELOG.md)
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

## 功能特性

| 能力 | 说明 |
| --- | --- |
| 双数据源 | 萌娘百科（MediaWiki API）+ Bangumi（v0 API） |
| **Bangumi 分类直达** | `/冻鳗 动画 <关键词>`、`/冻鳗 书籍 <关键词>`、`/冻鳗 游戏 <关键词>`、`/冻鳗 音乐 <关键词>`、`/冻鳗 三次元 <关键词>` 分别在 Bangumi 对应分类内搜索（固定类型，仍支持 `--排序` / `--数量`）；`/冻鳗 番组` 仍可用 `--类型` 自由指定 |
| **图片卡片输出** | 4 套专用模板：作品详情卡（封面 + 评分 + 标签 + 简介 + 剧集 + 角色 CV + **制作人员**）、萌百条目卡（配图 + 正文节选 + 章节 + **信息框/资料表字段**）、候选卡（缩略图 + 编号）、列表卡（剧集/角色/相关/放送/人物/作品） |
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
| **WebUI 状态面板** | 插件页独立视图 `views/dashboard`：数据源状态、配置摘要、已注册工具、会话数；一键「测试连通性」调用后端 Web API |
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
| **列表卡** `card_list.html` | 剧集 / 角色 / 相关 / 放送 / 人物 | 左标签 + 主内容 + 右侧日期或 CV，最多 18 行并提示剩余条数 |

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
| `/冻鳗 状态` | 查看运行状态、代理、数据源状态、已注册工具（en-US 会话返回英文） |
| `/冻鳗 偏好 [图片卡片\|自动\|纯文本\|默认]` | 查看/设置**当前会话**的输出形式；通过 `context.storage` 持久化，`默认` 清除偏好 |
| `/冻鳗 重载` | 重新读取配置（仅管理员） |
| `/冻鳗 指南`（别名 `用法`/`说明书`/`guide`） | 显示使用说明（en-US 会话返回英文帮助） |

> **为什么不叫「帮助」**：`帮助` / `help` 是最容易被其他插件重复注册的通用名。
> 本插件不使用 `帮助`、也不提供 `help` 别名，避免指令冲突。

### WebUI 状态面板

新版 AstrBot 的插件详情页提供一个「**状态面板**」视图（`views/dashboard/`）：

- 数据源开关与详情（Bangumi 重试次数 / 备用 API / Token 配置情况；萌娘百科匿名只读）；
- 网络与渲染配置摘要（代理会把账号密码隐藏为只保留主机端口）；已注册的 LLM 工具；
- 当前活跃会话数、候选上限等；
- 「**测试连通性**」按钮：后端分别用两个数据源做一次轻量搜索并返回耗时与结果。

后端通过 `context.register_web_api` 注册 `/{插件名}/status`（GET）与 `/{插件名}/check`（POST）；
旧版 AstrBot 没有该 API 时会静默跳过注册，不影响其他功能。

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
python tests/test_market_compliance.py     # 上架规范自检（metadata/包体/依赖）
python tests/verify_live.py --proxy http://127.0.0.1:7890   # 联网端到端

# 真实 AstrBot 宿主 & Dashboard 浏览器测试（CI 独立 job）
python -m pip install playwright && python -m playwright install chromium
python tests/test_dashboard_e2e.py         # 面板 UI（mock AstrBotPluginView 桥接）
python -m pip install astrbot==4.30.5
python tests/test_real_host.py             # 真实注册表 / 23 个指令 / 9 个 FunctionTool
```

当前全部用例：**离线 645 项 + 联网 35 项，共 680 项全部通过**；另有 Dashboard 浏览器 E2E 21 项、真实 AstrBot 4.30.5 宿主测试 32 项（CI `host-compat` job）。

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
├── commands.py             # CommandsMixin：23 个指令实现体（_impl_cmd_*）+ 搜索/卡片/发送辅助
├── prefs.py                # PrefsMixin：每会话渲染偏好（context.storage 持久化）
├── webui.py                # WebUIMixin：Dashboard 状态/连通性 API（无密钥）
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
├── views/dashboard/        # WebUI 状态面板（index.html / app.js / style.css）
├── README_EN.md            # 英文简明说明
├── templates/              # 图片卡片模板（内联 CSS，无外部依赖）
│   ├── card_subject.html   # 作品详情卡：封面+评分+标签+简介+剧集+角色CV
│   ├── card_moegirl.html   # 萌百条目卡：配图+正文节选+章节
│   ├── card_options.html   # 候选卡：缩略图+编号+提示
│   └── card_list.html      # 列表卡：剧集/角色/相关/放送/人物
├── core/
│   ├── http.py             # HTTP 客户端：代理/超时/并发/缓存/按 host 限速/429 退避/图片分块下载
│   ├── utils.py            # 文本处理与格式化工具
│   ├── cards.py            # 卡片数据整形（关键信息裁剪 + HTML 转义 + wiki 噪声清洗）
│   ├── render.py           # 卡片渲染器：模板缓存 + 图片 base64 内嵌 + 失败降级
│   ├── selection.py        # 候选清单与「选择后再看详情」的会话状态（可导出/恢复）
│   ├── moegirl.py          # 萌娘百科客户端 + 标题回退解析 + 配图 + 格式化器 + 信息框文本化
│   ├── wikiinfo.py         # 零依赖 HTMLParser：解析信息框/资料表（含旧版 table.moe-infobox）
│   ├── logging_utils.py    # 失败日志分级（HttpError→warning，未知异常→error+堆栈）
│   └── bangumi.py          # Bangumi 客户端 + 格式化器 + 封面下载
├── tools/
│   └── acgn.py             # 9 个 FunctionTool（信息框注入、人物/角色作品、handler 依赖绑定）
└── tests/
    ├── test_core.py            # 解析器/格式化器/代理 离线测试 + 联网联调
    ├── test_cards.py           # 卡片整形/模板渲染/图片编码测试
    ├── test_routing.py         # 站点分工指引 + 标题回退四级流程测试
    ├── test_selection.py       # 候选选择流程测试
    ├── test_tools_contract.py  # 复刻 AstrBot FunctionTool 契约测试
    ├── test_plugin_smoke.py    # 插件实例化/注册/中文指令/图卡降级/热更新测试
    ├── test_market_compliance.py # 上架规范自检
    ├── test_dashboard_e2e.py   # Dashboard 面板 Playwright 浏览器 E2E
    ├── test_real_host.py       # 真实 AstrBot 注册表 + FunctionTool 冒烟
    ├── verify_live.py          # 两数据源端到端联网验证（支持 --proxy）
    └── render_preview.py       # 卡片视觉预览（真实数据 + Playwright 截图）
```

## 灵感与致谢

- 卡片渲染思路参考了 [astrbot_plugin_bilibili](https://github.com/Soulter/astrbot_plugin_bilibili) 的 `html_render` 用法与模板组织方式（仅参考实现思路，未复制其代码）；
- 2026-12 的官方文档 + 头部市场插件对照审计见 [docs/OPTIMIZATION_AUDIT.md](docs/OPTIMIZATION_AUDIT.md)；
- 插件结构、配置 schema 与元数据格式遵循 [AstrBot 插件开发文档](https://docs.astrbot.app/dev/star/plugin-new.html) 与 [插件市场规范](https://docs.astrbot.app/dev/plugin-market/)；
- 数据来源：[萌娘百科](https://zh.moegirl.org.cn/)（CC BY-NC-SA 等，详见站点声明）、[Bangumi 番组计划](https://bgm.tv/)（数据版权归 Bangumi 及贡献者所有）；
- 本项目与上述站点无隶属关系，请遵守各站点的使用条款与速率限制。

## 许可证

[MIT](LICENSE)

更新记录见 [CHANGELOG.md](CHANGELOG.md)。
