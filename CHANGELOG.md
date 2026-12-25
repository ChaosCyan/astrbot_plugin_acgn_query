# 更新日志

本项目遵循[语义化版本](https://semver.org/lang/zh-CN/)。

## [1.4.14] - 2026-12-25

### 修正：不再检查/记录插件市场上架状态，恢复 README 三种安装方式

- 按作者要求：插件是否已在 AstrBot 官方市场上架由作者自行发布；仓库文档**不检查、不记录、不假定**上架状态。
- 中英文 README 恢复 **插件市场 / 压缩包 / Git 克隆** 三种安装方式，不再包含市场状态说明。
- `PUBLISH.md` 移除市场状态断言等条目；保留发布/上架步骤、元数据核对与自检清单。
- `CONTRIBUTING.md` 同步：不在文档中记录或校验市场上架状态。
- v1.4.13 的成果保留：`desc` 1312 → 86 字、`short_desc` 48 字、英文 i18n 精简、tags 7 个、README Logo、合规测试 84 项、GitHub 仓库描述与 topics 更新。
- **验证**：离线 **1296** 项（市场合规 **84**、v14 **379**）；E2E **168**；真实 AstrBot 4.30.5 宿主 **71**；ruff 干净。本次仅改文档/版本，不改运行时代码。

## [1.4.13] - 2026-12-25

### 优化：插件简介过长；对照市场高下载/高星插件做展示规范审计

**用户反馈**：插件详情第一屏的介绍是一整屏长文（1312 字），还包含 v1.4.7–v1.4.12 的全部更新日志；对比市场上的「天使之心」仅 51 字。经 AstrBot Cloud 插件市场 API 当前快照（2026-12-25，3938 个插件）核对：Top 150 下载插件 `desc` 中位数 **55.5 字**、Top 120 星标 **56 字**、utility 分类 Top 90 **49.5 字**（P90 约 145–191 字）；头部 `tags` 多为 0–4 个；`short_desc` 用于市场卡片一句话；`category` 遵循新版 plugin-new 推荐 ID；`support_platforms` 多数省略或仅列已测试平台。

- **精简简介**：
  - 中文 `desc` **1312 → 86 字**：只保留用户价值（自然语言/指令查询、萌百/Bangumi/AniList、个人书架、每日新番、以图搜番、猜番、多站评分对比），单段纯文本、无 Markdown 反引号、无版本历史与实现细节；
  - `short_desc` **57 → 48 字**：`ACGN 综合助手：查番剧、角色与声优，管 Bangumi 书架、每日新番，支持以图搜番与猜番。`；
  - `en-US` 元数据同步：`desc` 3050 → 268 字符、`short_desc` 115 → 86 字符；更新日志只保留在 `CHANGELOG.md`。
- **标签精简**：10 → 7 个，去除中英重复与易碎写法（`trace.moe` 等）：`ACGN`、`二次元`、`番剧`、`Bangumi`、`萌娘百科`、`以图搜番`、`猜番`；无重复/首尾空白。
- **安装说明与发布文档**：README 保留插件市场 / 压缩包 / Git 克隆三种安装方式；`PUBLISH.md` 更新当前元数据核对、发布与上架步骤、自检清单及头部插件对比结论（是否已上架由维护者自行发布，文档不检查/不记录市场状态）。
- **README 视觉**：中英文 README 顶部加入 128×128 `logo.png` 展示（与头部插件一致的品牌展示方式；logo 已为官方推荐 256×256）。
- **合规测试加固**（`tests/test_market_compliance.py`，78 → 84 项）：`short_desc` ≤50 字；`desc` 30–120 字、无版本历史、无 Markdown 反引号/多段；`tags` ≤8 且无空项/重复；`en-US` 元数据的 `short_desc` ≤100 字符、`desc` ≤300 字符、不含版本历史。
- **对比后保留的规范项**：`category: utility`（新版 plugin-new 推荐 ID，同类查询插件如梗百科亦为 utility）；`astrbot_version: ">=4.16,<5"` 与兼容层一致；`support_platforms` 11 个均为官方 key（文档已注明主动推送的平台限制）；`logo.png` 256×256；`version` 引号包裹；i18n 覆盖全部配置项。
- **GitHub 仓库展示同步**：仓库简介更新为当前能力范围，topics 补 `anilist`、`trace-moe`、`moegirlpedia`。
- **验证**：离线 **1296** 项（市场合规 **84**、v14 **379**）；E2E **168**；真实 AstrBot 4.30.5 宿主 **71**；ruff 干净。本次仅改元数据/README/文档/合规测试，不改运行时代码。

## [1.4.12] - 2026-12-25

### 调整：直接按名称查询人物/角色改走萌娘百科，不再搜索 Bangumi 角色/人物库

**用户反馈**：“直接用指令查询人物角色时就不要在 bangumi 上搜索了，在萌娘百科上搜索”。

- **`/人物`、`/人物 角色` 按名称**：仅调用 `MoegirlClient.search`（`/萌娘` 同一匿名 opensearch）；不再调用 `search_persons` / `search_characters`。
  - 萌百返回标题与关键词归一化后完全相等（如「牧濑红莉栖」「花泽香菜」）→ 直接展示萌娘百科条目正文；
  - 无精确标题 → 萌百候选卡，`/选择 N` 查看条目（选择状态 `moegirl_page`，与 `/萌娘` 共用选择流程）；
  - 萌百无结果 → 提示匿名搜索只支持标题开头匹配，建议完整条目名或 `/萌百 <条目名>`；**不再偷偷回退 Bangumi**；
  - 萌百关闭 → 明确提示启用萌百，数字 ID 仍可查 Bangumi；
  - 数字 ID 不变：`/人物 4765`、`/人物 角色 12393` 仍为 Bangumi 人物/角色档案。
- **`/角色 <名称>`**：
  - 精确完整作品名（如 `/角色 命运石之门`）仍输出 Bangumi 作品角色与声优表（只查 Bangumi 条目库以识别作品名，不查角色/人物库）；
  - 其他名称（如 `/角色 牧濑红莉栖`、`/角色 花泽香菜`）改搜萌娘百科，精确标题直接出条目，否则萌百候选；
  - Bangumi 作品名识别失败或被关闭时仍继续尝试萌百（不再因 Bangumi 故障阻断人名查询）；萌百无结果时才回退模糊作品候选（如 `/角色 命运` → Bangumi 作品角色表）；
  - 纯数字 `/角色 <ID>` 仍按作品 ID。
- **保留 Bangumi 的部分**：`/作品 <人物名称>`、`/作品 角色 <角色名称>` 及其候选/`/选择` 档案流程仍使用 Bangumi（萌百没有结构化作品表）；`/作品` 无参数使用当前 Bangumi 角色/人物选择。
- **修复说明**：v1.4.11 的 Bangumi 名称搜索代码仍保留给 `/作品` 与数字 ID 使用；`/人物`、`/角色` 主路径已切换为萌百。指南、README、`docs/COMMANDS.md`、`docs/FAQ.md`、i18n、CONTRIBUTING 同步更新。
- **验证**：离线 **1290** 项（v14 **379**，新增/调整 12 项：萌百精确正文、多候选→`/选择`、无 Bangumi 角色/人物调用断言、`/角色 <完整作品名>` 保留、Bangumi 故障/关闭回退、数字 ID、`/作品` 仍用 Bangumi）；E2E **168**；真实 AstrBot 4.30.5 宿主 **71**；严格合规 **78**；ruff 干净；真实萌百 API 实测 `search("牧濑红莉栖")` 返回「牧濑红莉栖」「牧濑红莉栖(永远的7日之都)」，精确标题可直接取正文。

## [1.4.11] - 2026-12-25

### 修复/增强：`/角色 牧濑红莉栖`、`/人物 牧濑红莉栖` 不能按名字搜索

**用户反馈**：`/冻鳗 角色 牧濑红莉栖` 没有回复，`/冻鳗 人物 牧濑红莉栖` 只返回 `用法：/冻鳗 人物 <人物ID> 或 /冻鳗 人物 角色 <角色ID>`。

- **根因**：
  1. `/人物`、`/人物 角色`、`/作品` 当时只接受数字 ID，名称被当作非法 ID 直接提示用法；
  2. `/角色` 原语义是“某部作品的角色与声优”，会把角色名当作品名搜索——`牧濑红莉栖` 在 Bangumi 条目搜索里命中 49 个「牧场物语」等模糊结果；
  3. `_resolve_subject_arg` 多候选分支 `async for _ in self._send_search_result(...): pass` 把候选卡结果**消费后丢弃**并返回 None，调用方 `/条目`、`/剧集`、`/角色`、`/相关` 直接 return，用户完全收不到回复（旧版即存在）。
- **新增 Bangumi 角色/人物名称搜索**：`BangumiClient.search_characters` / `search_persons` 调 `POST /v0/search/characters`、`POST /v0/search/persons`（官方实验性接口，匿名可用）；`normalize_entity_name` / `entity_name_score` 统一日文旧字体/简繁（如 `牧瀬紅莉栖` ↔ `牧濑红莉栖`）并区分完全相等/包含/无关。
- **`/人物`**：`/人物 <ID|名称>`、`/人物 角色 <ID|名称>`；如 `/冻鳗 人物 角色 牧濑红莉栖`、`/冻鳗 人物 牧濑红莉栖`、`/冻鳗 人物 花泽香菜`。主类型无强匹配时自动跨类型回退（人物↔角色）并在档案说明中提示；无匹配给明确提示。
- **`/角色`**：保留 `/冻鳗 角色 <作品名>` 的角色与声优表（精确/部分作品名匹配）；若没有作品匹配则自动按角色名/人物名搜索并直接出档案（`/角色 牧濑红莉栖`→角色 12393；`/角色 花泽香菜`→人物 4765 并说明切换）。纯数字 `/角色 <ID>` 仍按作品 ID。
- **`/作品`**：支持 `/作品 <人物ID|名称> [数量]`、`/作品 角色 <角色ID|名称> [数量]`（如 `/作品 角色 牧濑红莉栖 5`、`/作品 牧濑红莉栖`、`/作品 花泽香菜 3`）；无参数时若当前选择是角色/人物（`/选择` 或 `/人物`/`/角色` 档案自动设为当前选择）则输出其作品。
- **候选与选择**：多个强匹配输出角色/人物候选卡，`/选择 N` 按新 `KIND_BANGUMI_CHARACTER` / `KIND_BANGUMI_PERSON` 渲染角色/人物档案（随 SelectionStore 持久化/恢复）；选中后 `/作品` 直接用当前选择。`/人物`、`/角色` 直接出档案时也把该角色/人物设为当前选择，方便随后 `/作品`。
- **修复多候选静默**：`_resolve_subject_arg` 改为返回 `(id, hint, pending_results)`，`/条目`、`/剧集`、`/角色`、`/相关` 会 yield 候选卡；`/条目 魂环` 多候选不再无回复，`/选择 2` 后正常出详情。
- **文档/帮助**：`/指南`、README、`docs/COMMANDS.md`、`docs/FAQ.md`（含“为什么 /角色、/人物 搜不了”说明）、i18n、CONTRIBUTING 约定同步。
- **验证**：离线 **1278** 项（v14 **367**，新增 20 项实体搜索/跨类型/候选选择/`/作品`/保留作品角色表/多候选不静默）；E2E **168**；真实 AstrBot 4.30.5 宿主 **71**；严格合规 **78**；ruff 干净；另用真实 Bangumi API 实测 `search_characters("牧濑红莉栖")`→12393、`search_persons("花泽香菜")`→4765 及详情字段。

## [1.4.10] - 2026-12-25

### 修复：`/选择 2` 仍只输出详情图、不写 Bangumi（真实 AstrBot 调度器截断生成器）

**用户反馈场景**：v1.4.9 中 `/冻鳗 想看 魂环` → `/冻鳗 选择 2` 的详情卡顶部已显示「将自动继续『想看』」，但没有任何写入回执、Bangumi 账号未变；同一候选清单下 `/冻鳗 想看 2` 可以写入成功。

- **根因**：AstrBot 4.30.5 `PipelineScheduler._process_stages` 在 handler `yield` 后检查 `event.is_stopped()`；一旦为真立即 break/return 并关闭生成器，后续 yield 与 yield 之后的代码都不执行。本插件命令普遍在开头 `event.stop_event()`，`/选择` 先 `yield` 详情图后，自动续写 `_continue_pending_collection_action` 根本没有机会运行。离线 `_collect` 直接 `async for` 耗尽生成器，未模拟调度器语义，掩盖了该问题。
- **修复**：从以下“多 yield / yield 后有写入”的命令实现中移除提前 `event.stop_event()`：`/选择`、`/想看/在看/看过/搁置/抛弃`、`/评分`、`/短评`、`/进度`、`/对比`、`/推荐`、`/今日新番`、`/猜番`。AstrBot 洋葱模型会发送每个 yield；结果发送后 `_has_send_oper=True`，ProcessStage 不会回落到 LLM。单 yield 命令（`/指南`、`/状态`、`/放送` 等）保持提前 stop。
- **同时恢复的真实行为**：
  - `/选择 2`：详情图发送后自动继续写入并回执（用户反馈问题）；
  - `/今日新番`：发送图卡**之后**的 `last_date` 更新现在真正执行（旧版实际被截断，手动触发后仍可能当天定时重复）；
  - `/猜番` 答对：答案文字之后的条目详情图现在会送达；
  - 多候选写指令：候选卡 + 引导文案两条都送达；`/对比`、`/推荐` 多候选后的提示文案也会送达。
- **测试**：`VEvent` 记录 `stopped` / 实现 `is_stopped()`；新增 `_collect_pipeline` 模拟调度器在 stop 后停止消费；v14 新增 7 项真实管道语义回归（候选图+文案、`/选择` 续写、`/今日新番` last_date、猜番答对文字+详情图、单 yield 仍 stop），v14 **347**、离线合计 **1258**。

## [1.4.9] - 2026-12-25

### 修复：候选卡后 `/想看 2` 被当成 Bangumi 条目 ID 2 → 404

**用户反馈场景**：v1.4.8 后已支持 `/想看 魂环` → `/冻鳗 选择 2` 自动续写；但用户自然输入 `/冻鳗 想看 2` 时，旧逻辑把 `2` 当作 Bangumi 条目 ID，导致 `POST /v0/users/-/collections/2` 返回 404（消息还直接显示原始 JSON），收藏未写入。

- 新增 `_select_candidate_by_index_for_write`：当前会话有有效候选清单且数字在清单范围内时，收藏写指令的数字目标按**候选序号**解释——`/冻鳗 想看 2`、`/在看 2`、`/评分 2 9`、`/进度 2 2`、`/短评 2 文本` 会选中第 2 条并直接写入（含原校验/远端为准/保留字段/private/per-user lock）；候选为空或数字超出清单范围时仍按 Bangumi ID 处理；候选清单后重新搜索/写指令/直接 ID 的旧意图清理逻辑不变。
- `/冻鳗 选择 2` 自动续写保留；群聊他人 `/选择` 仍只展示详情、不把发起人意图写入选择者账号。候选卡 hint 增加「或直接 /冻鳗 想看 <序号>」等快捷写法（评分/进度带分值/集数）。
- 错误提示：`_friendly` 对 **404/401/403** 给可操作中文提示（404 不再抛出 `{"title":"Not Found",...}` 原始 JSON，并提示可用候选序号；401 提示重新私聊登录；403 提示检查令牌权限）。

### 修复：候选卡后几项没有封面（默认只取 4 张）

- **根因**：`reply.search_cover_limit` 默认 4、上限 10；候选卡默认展示 10 条，后 6 条只显示渐变占位，看起来像图片加载失败。
- **默认值 4 → 10、上限 → 20**：`config.schema.json` / `_conf_schema.json` / i18n hint / `_apply_config` 同步；设为 0 可关闭；`search_cover_limit < search_option_limit` 时超出部分仍会占位，hint 会提示。
- **旧配置一次性迁移**：`initialize()` 调用 `_migrate_legacy_cover_limit`：若配置仍为旧默认 `4`，自动改为 `10` 并保存/热应用；KV 标记 `migration:v1.4.9:cover_limit_10` 保证只迁移一次，之后用户手动设回 4 会被尊重；配置缺失时默认 10。
- 候选卡现在为所有展示候选（10 条内）下载封面；测试用 8 条候选验证 8 次封面下载（旧版仅 4 次）。

### 验证

- 离线测试 **1251 项**（v14 **340**，新增 13 项：`/想看 2`、`/评分 2 8`、`/进度 2 2`、普通搜索后 `/想看 2`、不请求 collection/2、404 文案、8 条候选全封面、4→10 迁移/标记/手动值尊重）；Dashboard E2E **168** 项；真实 AstrBot 4.30.5 宿主 **71** 项；严格合规 78 项；ruff 通过。

## [1.4.8] - 2026-12-24

### 修复：多候选收藏写指令在选择后没有写入 Bangumi

**用户反馈场景**：`/冻鳗 想看 魂环` 命中多个候选 → 输出候选卡 → `/冻鳗 选择 2` 只输出条目详情卡，Bangumi 账号收藏未改变。

- **根因**：`_resolve_bangumi_target` 多候选时只保存候选并提示「再发送本指令」，`_impl_cmd_select` 只做 `selection.select` + 详情查询，没有保存/继续原收藏写操作；用户自然认为选择即完成。
- **修复**：`SessionState` 增加 `pending_action`（随候选 `export_state` / `restore_state` 持久化，共享 SelectionStore 的 TTL 与 512 会话上限）；`/想看/在看/看过/搁置/抛弃`、`/评分`、`/进度` 多候选时挂起待续操作（action/值/中文 label/candidate_ids/owner/created_at）；`/选择 N` 先发送详情（卡片 note 标注「将自动继续『想看』」），再调用 `_continue_pending_collection_action` 执行原写入并回执（评分/进度沿用原校验；写入仍走 per-user lock、远端为准、保留原字段与 private；失败当次报错，不写假数据）。
- **只执行一次 & 不误写**：`/选择` 取出即消费并清除，重复 `/选择` 不再写入；待续操作绑定候选 ID 集合，换候选列表不匹配不执行；**绑定发起人**——群聊中 A 发 `/想看`、B `/选择` 只展示详情，不会把 A 的意图写到 B 的 Bangumi 账号；新搜索（任何 `_send_search_result`）、新写指令、直接 ID/当前选择、`/条目` 等其他详情目标解析都会清除旧意图；待续操作随候选 TTL 过期；普通搜索/对比/推荐仍只出详情，不挂起写操作。
- **提示与帮助**：候选卡/文本 hint 改为「回复 /冻鳗 选择 <序号> 后自动继续『想看』」，自动续写回执标注「已自动继续选择前的操作」；`texts.py` 中英文 `/指南` 同步；README/COMMANDS/FAQ 增加说明与排错。
- **回归测试**（v14 新增 19 项）：截图同款 `/想看 魂环` → `/选择 2`；待续状态导出/恢复；评分与进度续写；重复选择不重复写；新搜索/直接 ID 清除旧意图；进度超集数校验；群聊他人选择不写其账号。

### 验证

- 离线测试 **1238 项**（v14 **327**、core 83、cards 158、routing 75、selection 42、tools 76、smoke 204、console 155、storage 40、compliance 78）；Dashboard E2E **168** 项；真实 AstrBot 4.30.5 宿主 **71** 项；严格合规 78 项；ruff 通过。

## [1.4.7] - 2026-12-24

> 全量自检与工程化修复（不新增功能）。围绕 AstrBot 4.30.5 运行机制、真实 Bangumi v0 数据形态、并发/失败语义、WebUI（iframe 沙箱）交互与文档做一轮审计；详细行为见 `docs/COMMANDS.md` / `CONFIGURATION.md` / `WEBUI.md` / `FAQ.md`。

### 修复：真实数据形态与协议

- **真实 `/v0/subjects/{id}` 字段归一化**：真实响应 `type` 是整数、`rating` 是对象、`tags` 是对象数组、集数字段是 `eps`（旧 Fake 测试返回已格式化字段掩盖了问题）。新增 `parse_subject_type` / `brief_subject`，`_resolve_bangumi_target` 合并 raw+brief；修复真实账号 `/进度` 全部被误判「不支持」、书籍不写 `ep_status`、`/对比` 显示 `type=2`/「暂无排名」/标签原始 dict 等问题；`_parse_score` 支持 rating dict；简介 HTML 正确转纯文本。
- **`/对比`**：不再把 AniList 条目 ID 当排名显示（改为「AniList 不提供排名」）；真实评分/排名/集数/类型/标签归一化。
- **HTTP 热更新**：`update_runtime` 增加 `user_agent`；每次请求显式携带当前 timeout/User-Agent，已建 aiohttp 会话也立即生效。
- **429 重试放大**：HTTP 层按 `Retry-After` 重试后，Bangumi 层不再重复重试 429/切备用地址（旧版最多 18 次请求、可等待数分钟）；5xx 保留指数退避与 fallback。
- **真实分页/3000 边界**：`fetch_all_user_collections_with_total` 返回远端真实 `total`；恰好 3000 条不误报截断，>3000 才标记；`page_size` clamp 到 50（修 `page_size=100` 只拿 50 条）；`/我的`、`/书架` 的 `remote_total` 正确。
- **萌百网络故障**：不再吞掉 `HttpError` 遍历全部标题变体/建议后误报「条目不存在」；网络错误立即向上抛出（从最多 10 次串行请求降到 1 次）。
- **安全数字解析**：`²`/`①`/全角数字等 `str.isdigit()==True` 但 `int()` 抛异常的输入统一走 `parse_ascii_int`，修 `/评分` `/进度` `/选择` `/猜` `/书架` `/随机` `/番组 --数量` 等崩溃路径。

### 修复：并发、失败语义与隐私

- **登出/换号 vs 在途刷新竞态**：新增按用户 `asyncio.Lock` + `_account_is_current` 复核；WebUI bind/logout/sync/clear 共用同一把锁，防止已登出账号/令牌/书架被写回。并发 `/评分` + `/短评` 串行读改写，不再丢字段。
- **存储失败不再假成功**：登录保存失败、登出/清缓存删除失败、绑定/同步保存失败均返回可读错误；登出失败时账号仍保留；`_update_remote_entry` 远端成功但缓存保存失败会明确提示。
- **KV 索引自愈**：`PluginKVStorage` 索引读失败不再缓存空集覆盖旧索引；索引写失败向上抛并在后续 set/delete 补写完整索引；保留旧账号/书架/订阅/偏好键。
- **日报发送失败**：仅发送成功才写 `last_date`；失败不写并每 30s 重试、最多 3 次/天（`retry_suppressed_date`），次日恢复；内容生成失败不发送也不写已推送；成功但 `last_date` 写盘失败在当前进程内去重，避免刷屏。`send_message` 返回 `False` 不再当成功。
- **订阅 scope 统一**：命令侧改用 `event.get_platform_id()`（UMO 第一段，默认常为 `default`）而非平台类型名；`canonical_scope_for_session` 统一群 scope 并剥离 unique_session 后缀（`_`/`%`）；旧版按类型/隔离后缀生成的重复记录自动迁移合并（最新 `updated_at` 为准、保留较新 `last_date`）；WebUI 新增按 session 推导、忽略任意客户端 scope；非法 UMO 被拒。
- **日报调度竞态**：新增插件级 `_subscription_lock`，调度器发送前在锁内重读记录，构建期间关闭/改时间/移除不会被旧记录覆盖；手动 `/今日新番` 与调度互斥，已订阅会话手动触发仍记 `last_date`。
- **群聊隐私**：`normalize_remote_collection` 保留 `private`，写入 payload 保留 `private`；群聊 `/书架`、`/我的` 自动隐藏私密收藏并提示隐藏数；群聊 `/账号` 不展示书架数量；`/代理` 回复脱敏。
- **生命周期**：`terminate()` 清理 `registered_web_apis` 中本插件路由并设置 `_terminated` 守卫，旧 handler 返回 503；`/重载` 会重新启动订阅调度；工具改为 `tools/acgn.py` 内定义的 `ContextFunctionTool(FunctionTool)` 子类（`call()`），修复归属被识别为 astrbot 自带工具（WebUI origin/权限/按插件过滤）；`_quiz_states` 增加 6h TTL 与 512 会话上限。
- **配置健壮性**：`validate_config_updates` 拒绝缺少/畸形 `values`/`clear`；总开关提示与实际行为对齐（关闭数据源/工具/推送，本地指南/状态/偏好仍可用）。

### WebUI 控制台（针对真实 iframe 沙箱）

- 外链全部改为「URL 文本 + 复制按钮」（iframe 无 `allow-popups`；`navigator.clipboard` 不可用时 `execCommand` 兜底）；确认操作继续使用页内 modal。
- **未保存配置不再被刷新/保存中编辑静默丢弃**：刷新前确认；保存期间禁用配置控件；保存只等待 config/status，不再被账号/订阅远端刷新拖住。
- **竞态与失败提示**：账号/订阅加载加请求序号 + in-flight 复用；账号/订阅刷新失败不报成功；账号 live 按实际成功数显示「实时 / 部分失败 / 缓存」。
- **订阅草稿**：未保存的开关/时间按 scope 保留，保存其它卡不覆盖；显示「● 未保存」；显式刷新丢弃前确认。
- **交互/无障碍**：确认弹窗 focus trap + `.shell` inert；关闭绑定表单清空令牌；busy 时按钮禁用与「保存中…」反馈；`aria-current`/数字与下拉 `aria-label`/reduce-motion/`.badge[hidden]`/timer 清理/清除旧连通性结果等。
- **账号页性能**：每次加载只对每账号发 1 次轻量请求读取远端收藏总数（不翻页、不覆盖缓存；1593 条×2 账号从约 22s 降到 <1s）；全量拉取留给「刷新收藏」/绑定/`/书架`/`/我的`；文案改为「上次完整拉取 / 收藏总数」。
- 文档与 scope 字段提示同步：`scope` 仅用于定位已有订阅，新增按 session 推导。

### 文档

- **README 大幅精简**：中文 693 → **176 行**（70.8KB → 13.7KB），English 311 → **175 行**（约 14KB）；参考市场高下载/高星插件（LivingMemory、表情包管理器、astrbot_plugin_bilibili 等）的首屏/任务表/外置文档结构，去掉与 CHANGELOG 重复的版本叙事，仅保留 6 张关键截图。
- 新增外置详细文档：`docs/COMMANDS.md`（全部 50 子指令 + 9 个 LLM 工具 + 卡片/回退/网关）、`docs/CONFIGURATION.md`（29 项逐项说明）、`docs/WEBUI.md`（四页签/API/生命周期/限制）、`docs/FAQ.md`（当前行为排错与升级迁移）；`docs/README.md` 索引；`CONTRIBUTING.md` 同步新约定，`PUBLISH.md` 更新版本。
- 同步 `README_EN.md`；`metadata.yaml` 描述与 i18n 去掉「双向同步/five templates」等过时表述。

### 验证

- 离线测试 **1219 项**全过：core 83、cards 158、routing 75、selection 42、tools 76、smoke 204、v14 308、console 155、storage 40、compliance 78。
- Dashboard E2E **168 项**（真实 Chromium；含 iframe 链接复制、配置 dirty、保存竞态、请求乱序、focus trap、订阅草稿、失败提示、scope 等回归）。
- 真实 AstrBot 4.30.5 宿主 **71 项**（真实 CommandFilter 50 指令、7 路由、真实 KV、真实 Reply、工具归属/`call()` 路径）；ruff check/format 通过；严格合规 78 项通过。
- 说明：本次未重跑联网 `verify_live.py`；升级后**旧群聊的 `/偏好` 与候选选择键**因 scope 改为平台实例 id 未迁移（TTL 短暂，重新设置即可）；订阅记录已自动迁移。

## [1.4.6] - 2026-12-24

### 优化

- **收藏上限 500 → 3000，个人主页内容加量**：
  - `core/bangumi.py` 新增 `MAX_USER_COLLECTIONS = 3000`（约 60 页 × 50 条）；`fetch_all_user_collections` / `core/shelf.py::fetch_remote_shelf` 默认上限改为 3000，覆盖 1000~2000+ 收藏的账号；`shelf` / meta 带 `limit`，超上限时提示动态显示「超过 3000 条，仅统计前 3000 条」；
  - `core/profile.py`：高分作品 **4 → 12 条**（4 列 × 3 行）、最近更新 **5 → 10 条**；文本降级同步展示 12 条最高分与 10 条最近更新；`truncated_note` 动态化并传入 `cards.profile_card` / 模板；
  - 用真实公开用户（1593 条收藏，全量拉取）重生成 `docs/screenshots/profile-card.jpg`（1593 总数/658 已评分/均分 7.70/4998 集；12 高分 + 10 最近）；个人主页图卡高度约 1713px；
  - 测试：16 条样本验证 12 高分 / 10 最近 / 动态 3000 提示；`fetch_remote_shelf` 默认 3000、可调上限、`truncated` 标记。

### 修复

- **引用图片消息以图搜番失败**：
  - 根因：QQ 引用消息在 AstrBot 中是 `Reply` 组件，被引用图片位于 `Reply.chain`；旧版只遍历当前消息顶层组件，因此仅同条消息原生图片可用；
  - `features.py` 新增 `_collect_image_segments` / `_reply_child_segments` / `_image_bytes_from_segment`：递归读取 `Reply.chain`（兼容 `message`/`content` 等字段与 dict 形式、支持嵌套引用，限深并去重）；**当前消息原生图片优先于引用图**；保持插件 HTTP 代理下载优先、AstrBot base64 回退；
  - 无图提示改为「同条消息附截图，或引用一条含图片的消息再发 /冻鳗 以图搜番」；帮助文本同步；
  - 测试：v14 新增普通引用 / 空引用混合 / 当前图优先 / 嵌套引用 / dict 引用 / 无图提示；真实宿主新增真实 `Reply`+`Image` 组件解析与优先级检查（并验证真实 `CommandFilter` 别名）。
- **无空格 `/冻鳗 猜A-D` 误触发 LLM 回复**：
  - 根因：AstrBot 按空格分词，`/冻鳗 猜A` 的子指令 token 为「猜A」，未注册时落到 LLM；
  - `main.py` 新增 4 个独立子指令 `猜A` / `猜B` / `猜C` / `猜D`（别名 `猜a-d`、`猜番A-D`/`猜番a-d`），直接委托 `_impl_cmd_quiz(event, "A"…"D")`；`/冻鳗 猜 A`、`/冻鳗 猜番 A` 与提示/跳过/结束保持兼容；
  - 指令数 **46 → 50**；帮助、猜番卡 note、README 更新为「猜 A-D 或 猜A-D（无需空格）」；v14 覆盖无空格答对/答错/无进行中状态，smoke/real-host 命令表与真实控件注册同步。

### 验证

- 离线测试 **1125 项**全过（v14 235、console 142、cards 158、smoke 204、storage 40 等）；Dashboard E2E **112 项**；真实 AstrBot 4.30.5 宿主 **69 项**（50 指令、7 路由、真实 KV、真实 Reply 组件）；ruff / 严格合规 78 项通过。

## [1.4.5] - 2026-12-24

### 修复

- **WebUI 订阅「移除」按钮点不动**：
  - 根因：AstrBot 插件页面在 Dashboard iframe 中运行，部分环境会禁用原生 `window.confirm`；旧版「移除」、账号「退出登录」、账号「清除缓存」先调用 `window.confirm`，被拦截时直接 `return`；
  - 新增页面内自定义确认弹窗（`#confirm-modal`：标题/说明/取消/确认，支持 ESC、点遮罩取消、焦点还原、防重复）；订阅「移除」与账号敏感操作全部改用它，不再调用原生 confirm；「移除」确认后才提交 `delete`；
  - 修复后点「移除」→ 弹窗 → 确认 → 列表即时减少并显示「已移除该会话的订阅记录」；E2E 新增取消/确认、5→4、无原生 dialog 断言。

### 变更：取消双向同步，改为 Bangumi 远端为准（remote-first）

- `core/shelf.py`：**删除 `sync_shelf` / `push_shelf_entry` / dirty / 冲突合并 / 待推送队列**；新增 `fetch_remote_shelf`（每次全新拉取全部收藏，最多 500 条，覆盖缓存快照）与 `update_remote_collection`（先读 Bangumi 当前条目收藏 → 保留已有评分/短评/标签/进度 → 合并本次修改 → `POST` 直写；动画/三次元进度继续走剧集收藏 API，书籍走 `ep_status`）；收藏条目不再带 `dirty` / `progress_dirty`；
- `core/bangumi.py`：新增 `get_user_collection(username, subject_id, token)`（单条远端收藏；404 返回 None）；`get_me` 增加 `avatar_large` / `sign` / `reg_time` / `user_group`；
- `features.py`：所有书架相关指令改远端为准——`/想看|在看|看过|搁置|抛弃`、`/评分`、`/短评`、`/进度` 直写 Bangumi（失败当次报错，不写本地假数据）；`/书架`、`/我的`、`/统计`、`/账号` 每次先自动拉取；`/登录` 自动拉取收藏；`/登出` 清账号+缓存；`/同步`（新增别名 `刷新`/`refresh`）改为单向重新拉取；`/书架` 拉取失败直接报错，不展示过期缓存；
- `core/console.py` + `webui.py`：WebUI 账号页每次加载 `list_accounts(refresh=True)` 先逐个从 Bangumi 拉取最新收藏（失败保留缓存并标 `sync_error`）；绑定/刷新只拉取不推送；退出登录清除账号+本地缓存；「清空书架」改为「清除缓存」；去掉「待同步」/dirty 展示，新增「刷新收藏」「清除缓存」「上次拉取」；
- 旧 `dirty` 本地数据不再迁移或推送（升级后第一次读取即以 Bangumi 远端覆盖缓存）。

### 新增：Bangumi 个人主页图卡

- 新指令 `/冻鳗 我的`（别名 `资料` / `个人` / `名片` / `profile` / `me`）；`/冻鳗 统计` 也渲染同款图卡，纯文本偏好/渲染不可用时降级完整文本；
- 每次调用实时拉取 `/v0/me` + 全部收藏（最多 500 条），展示头像、昵称、`@username`、UID、签名、注册时间；收藏总数 / 已评分 / 平均分 / 追番集数；在看/想看/看过/搁置/抛弃与类型分布条；常用标签 Top 10；高分作品 Top 4（真实封面 + ★ 评分）；最近更新 5 条；短评数与超 500 条提示；
- 新增 `core/profile.py`（统计/文本）、`core/cards.py::profile_card`、`templates/card_profile.html`（渐变资料头图 + 776px 卡片）、`render.py` 映射；`digest-card` 之外的**第 7 套模板**；
- 真实公开用户数据（500 条收藏）渲染验证：头像/资料/统计/分布/标签/4 张高分封面/最近更新完整；新截图 `docs/screenshots/profile-card.jpg`。

### 文档 / 测试

- README / README_EN 新增 v1.4.5 说明、FAQ（移除按钮失效、远端为准、主页卡、登出清缓存）、命令表、账号页说明；CONTRIBUTING 增加远端为准 / 确认弹窗 / 个人主页约定；metadata、i18n、帮助文本更新；
- 离线测试 **1105 项**全过（v14 219、console 142、cards 158、smoke 200、storage 40 等）；Dashboard E2E **112 项**；真实 AstrBot 4.30.5 宿主 **62 项**（46 个指令、7 条路由、真实 KV）；ruff / 严格合规 78 项通过。

## [1.4.4] - 2026-12-24

### 修复

- **AstrBot 4.30.5 存储兼容（修复 WebUI 新增订阅 `Internal server error`）**：
  - 根因：AstrBot 4.30.5 的 `Context` 没有 `storage` 属性（`context.storage` 是更新版接口），插件应使用 Star 的 `get_kv_data / put_kv_data / delete_kv_data`；旧代码在 4.30.5 上存储恒为 None，且 `webui.py` 把 keyword-only 的 `error_response(..., *, status_code=...)` 的位置参数写错，异常处理再次 `TypeError` → 宿主返回通用 `Internal server error`；
  - 新增 `core/storage.py`：`resolve_storage()` 优先 `context.storage`，否则 `PluginKVStorage` 适配 Star KV（自带持久化 key 索引以支持 `keys()` 枚举）；`main.py` 统一 `self.storage`，预选/偏好/账号/书架/逐会话订阅全部改走 `self.storage`；
  - `webui.py` 所有 `_error_response(...)` 改为关键字 `status_code=...`，校验错误显示具体中文消息并正确返回 400；
  - 真实宿主测试改为**无 `context.storage`** 的真实 4.30.5 形态，使用真实 Star KV 保存/读回订阅；新增 `tests/test_storage_compat.py` 40 项（KV 适配器/索引/重载、偏好/账号/书架/订阅持久化、用户输入 `default:GroupMessage:523528830` 复现、无存储可读错误、keyword-only 回归）；
  - 实测真实 4.30.5 无 storage 下保存 `default:GroupMessage:523528830` 成功（`group:default:523528830`），重载后可读回。

### 验证

- 离线测试 **1054 项**全过（新增 storage 兼容 40 项；v14 184、cards 155、smoke 199、console 130 等）；Dashboard E2E **103 项**；真实 AstrBot 4.30.5 宿主测试 **61 项**（含真实 KV）；ruff / 严格合规 78 项通过。

## [1.4.3] - 2026-12-24

### 新增 / 优化

- **新番日报仅保留日漫**：
  - `core/digest.py` 新增 `classify_anime_origin` / `is_japanese_anime` / `filter_japanese_items`：按 Bangumi 详情 `meta_tags`（最可靠）→ `tags` → infobox 国家/地区 → 日文假名 / 日本电视台 / `.jp` 官网证据判定日漫；
  - 国产/国漫/中国、欧美/美漫/美国、韩国、法国等非日漫排除；带外国国家标签的中外合拍条目按「仅日漫」排除；无证据条目保守排除（仅标题假名作为详情缺失回退）；
  - `get_calendar` 条目新增 `name_original`；`build_digest_payload` 在挑选当日条目后、下载封面前完成日漫筛选；同一轮多个到期会话只筛选/渲染一次；
  - 卡片标题改为「今日更新的日漫」+「仅日漫」标签；文本降级、定时推送、`/冻鳗 今日新番` 均只含日漫；`/冻鳗 放送` 等其他命令保持完整放送表；
  - 真实数据实测（2026-12-24 周四）：当日 12 部 → **仅保留 7 部日漫**（国产 4 部 + 美国 1 部被过滤）。
- **WebUI 新增「订阅」标签页：逐会话配置开关与推送时间**：
  - 列出全部订阅（含已关闭记录）：群聊/私聊标签、原始 `unified_msg_origin`、关联用户、上次推送、更新时间、状态开关、推送时间；
  - 每行可切换开关、修改 `HH:MM` 后「保存」；只影响该会话并立即刷新订阅计数；「添加会话订阅」支持填写 `unified_msg_origin` + 时间 + 初始开关 + 可选 `scope`（自动推导 `group:平台:群号`）；「移除」带确认（仅暂停请用开关）；
  - 顶部统计：已开启 / 已关闭 / 全部记录 / 默认时间；全局 `subscriptions.enable` 关闭时显示警告；与 `/冻鳗 订阅` 指令双向一致；
  - `core/console.py` 新增 `derive_scope_from_session` / `subscription_summary` / `list_subscriptions` / `save_subscription` / `delete_subscription`；`webui.py` 新增 `GET /{插件名}/subscriptions` 与 `POST /{插件名}/subscriptions/action`（`save` / `delete`）；WebUI 由三标签页升级为四标签页（总览 / 配置 / 订阅 / 用户账号）。
- 帮助文本、README/README_EN、CONTRIBUTING、metadata、i18n 更新；重拍 WebUI 截图并新增 `console-subscriptions.jpg` / `console-subscription-add.jpg`；`digest-card.jpg` 换为仅日漫 7 部真实预览；新增 `test_webui_console.py` 37 项订阅测试、E2E +20 项、v14 +17 项。

### 验证

- 离线测试 **1014 项**全过（v14 184、cards 155、smoke 199、console 130 等）；Dashboard E2E **103 项**；真实 AstrBot 4.30.5 宿主测试 **56 项**（45 个指令、7 条 Web API 路由）；ruff / 严格合规 78 项通过。

## [1.4.2] - 2026-12-24

### 新增 / 优化

- **控制台入口名称修复**：`metadata.yaml` 的 `views[0].title` 由「控制台」改为插件名「我是冻鳗糕手」，与 AstrBot 插件控制台选择列表里其他插件保持一致。
- **逐会话每日新番推送**（`/冻鳗 订阅`）：
  - 每个会话独立保存是否开启与推送时间：`/订阅 开启 [HH:MM]`、`/订阅 HH:MM`、`/订阅 时间 HH:MM`、`/订阅 关闭`；
  - 关闭时**保留记录与时间**（`enabled: false`），再次 `开启` 沿用原时间；调度与订阅计数只统计开启的会话；各会话互不影响；
  - `SubscriptionStore.list_all(include_disabled=...)` / `count_all()` 支持查看全部记录；关闭记录不再被误删。
- **推送内容改为仅当日新番**：取 Bangumi 当日放送表，移除个人「在看/追番」与昵称；名称 + 封面渲染为**一张图片**（新增第 6 套模板 `card_digest.html`：4 列封面网格、评分/开播日、最多 24 部、超出提示、空态/错误态）。
  - 同一轮多个到期会话共用一次放送表抓取、封面下载与图片渲染，避免重复请求；
  - 图片发送改为 `MessageChain().file_image(path)`；渲染不可用/当日无新番时自动降级文本；
  - `get_calendar` 条目新增 `image`（封面 URL），供 digest 与后续日历卡使用。
- **手动立即触发**：新增 `/冻鳗 今日新番`（别名 `today` / `今日` / `今日番剧`）——任何会话都可立即获取今日新番图（默认图片卡片；`纯文本` 偏好或渲染失败时降级文本），不要求订阅；已开启订阅的会话手动触发后会把今天记为已推送（避免当天定时重复），未订阅会话仅即时查看、不产生记录（不改变 enabled / 时间）。
- 帮助文本、README/README_EN、CONTRIBUTING、metadata、i18n 同步更新；新增 42 项 digest/订阅/手动触发测试与 digest 模板渲染断言。

### 验证

- 离线测试 **960 项**全过（v14 167、cards 155、smoke 199、console 93 等）；Dashboard E2E 83 项；真实 AstrBot 4.30.5 宿主 56 项（45 个指令）；ruff / 严格合规 78 项通过。

## [1.4.1] - 2026-12-24

### 新增：WebUI 完整控制台

- **全部 29 个配置项在线编辑**（`/config` GET/POST）：配置表单直接由 `config.schema.json` 动态生成，
  覆盖总开关、网络、Bangumi、萌娘百科、AniList、trace.moe、订阅简报、回复/渲染；
  布尔开关 / 滑块+数字 / 下拉+副标题 / 密钥字段自动渲染；有未保存修改提示、重置、保存并立即可热生效；
  服务端校验类型/选项/范围并自动 clamp，`subscriptions.default_time` 规范为 `HH:MM`；保存失败回滚配置与运行状态。
- **secret 字段安全**：`bangumi.access_token` 只返回 `has_value`，绝不回传明文；留空保持原值，填新值才更新，
  支持「清除已保存值」走独立 `clear` 列表。
- **多用户 Bangumi 登录信息管理**（`/accounts` GET、`/accounts/action` POST）：
  - 列表展示每个已登录用户的昵称 / @username / UID / 用户标识 / 登录时间 / 上次同步 / 书架条目 / 待同步数，
    **永不返回 access_token**；
  - 管理员可在面板中代为绑定/更新个人令牌（`/v0/me` 校验 + 立即拉取同步）、立即同步、退出登录（保留书架）、
    清空本地书架（不影响 Bangumi 网站收藏）；退出/清空带确认；绑定后立即清空前端令牌输入；
  - 聊天登录/同步也会记录 `last_sync_at`，与面板一致。
- **Dashboard 视觉重做**：侧栏 + 三标签页（总览 / 配置 / 用户账号）、玻璃拟态卡片、渐变主按钮、开关/滑块/密钥组件、
  6 个统计卡、数据源能力标签、Toast 提示、暗色主题（`data-theme` + `prefers-color-scheme`）与移动端响应式布局；
  保留四数据源状态、扩展功能统计与四源连通性检测。
- **新增模块/路由/测试**：`core/console.py`；`/{插件名}/config`、`/accounts`、`/accounts/action`；
  `tests/test_webui_console.py` 92 项；Dashboard E2E 扩至 83 项（总览/配置保存/secret/重置/账号绑定/同步/退出/清空/错误路径）。

### 验证

- 离线测试 **911 项**全过（新增 console 92 项）；Dashboard E2E **83 项**；真实 AstrBot 4.30.5 宿主 **55 项**；ruff / 严格合规 78 项通过。

## [1.4.0] - 2026-12-24

### 新增（ACGN 综合体验）

- **个人 ACGN 书架 + Bangumi 账号双向同步**：
  - `/冻鳗 登录`（说明）/ 私聊 `/冻鳗 登录 <个人令牌>`（官方 [access-token](https://next.bgm.tv/demo/access-token) 生成）；
    `/冻鳗 账号` 查看状态（不显示令牌）、`/冻鳗 登出`；
  - 以「平台 + 发送者 ID」隔离的**多用户**账号存储（`bangumi:account:v1:*`）与书架（`shelf:v1:*`）；
  - `/冻鳗 想看|在看|看过|搁置|抛弃`、`评分`、`短评`、`进度`、`书架`、`统计`、`同步`；
  - 登录自动拉取 Bangumi 收藏；本地修改立即推送；`/同步` 先拉远端（非 dirty 远端为准，远端删除本地移除）再推送 dirty 条目（冲突本地优先）；
  - 动画/三次元进度通过 Bangumi 剧集收藏接口同步，书籍 `ep_status`；远端 >500 条时跳过删除判断避免误删；
  - 个人令牌只在私聊接收，仅存 `context.storage`，不进日志/回复/Dashboard。
- **AniList 扩展**（公开 GraphQL，无需 Key）：`/冻鳗 对比`（Bangumi × AniList 多站评分/排名/集数/标签）、`/冻鳗 本季`（当季热度）、`/冻鳗 推荐`（相似作品）；按原名/中文名 + 年份匹配，过滤成人内容。
- **trace.moe 以图搜番**：`/冻鳗 以图搜番` 同条消息附截图；插件代理下载并以 multipart 上传，展示作品/集数/时间段/相似度并尽量附 Bangumi 链接；匿名配额约 100 次/24h/IP，自动跳过成人结果。
- **随机盲盒 & 猜番互动**：`/冻鳗 随机 [分类] [--年份 YYYY]` 从 Bangumi 高分池随机抽作品；`/冻鳗 猜番` 封面 4 选 1，`猜 A-D`/提示/跳过/结束，会话计分，答对展示详情；新增第 5 套模板 `card_quiz.html`。
- **每日 ACGN 简报**：`/冻鳗 订阅 [HH:MM]`、`/冻鳗 订阅 关闭`；后台循环仅在真实 AstrBot 宿主（有 `cron_manager`）启动，通过 `context.send_message` 推送 Bangumi 今日放送 + 订阅者个人追番今日更新；到点后重启可补发（`qq_official` 不支持主动消息）。
- **Provider 注册表 & WebUI 升级**：`core/providers.py` 统一登记 4 个数据源能力/启停/详情；Dashboard 展示四数据源、书架/订阅/猜番统计；`web_api_check` 同时探测 4 源。
- **新配置组**：`anilist.enable`、`trace_moe.enable`、`subscriptions.enable`、`subscriptions.default_time`；同步 `config.schema.json` / `_conf_schema.json` / `en-US.json`。

### 优化 / 架构

- 新指令实现集中于 `features.py`（`FeatureCommandsMixin`，21 个新指令），`main.py` 继续只做注册壳；新增 `core/anilist.py`、`trace.moe`、`shelf.py`、`digest.py`、`quiz.py`、`providers.py`；
- `BangumiClient` 支持每用户 token 覆盖、`/v0/me`、收藏分页/写入、剧集收藏批量更新、`/v0/subjects` 浏览；`HttpClient.post_multipart` 支持文件上传；
- `sync_shelf` 增加 dirty/非 dirty 合并策略与 500 条截断保护；用户数据键带 schema 版本前缀；
- 帮助文本 / README / README_EN / CONTRIBUTING 更新；CI 离线测试加入 `test_v14_features.py`。

### 验证

- 离线测试 819 项全部通过：core 75、cards 152、routing 75、selection 42、tools 76、smoke 196、v14_features 125、compliance 78；
- Dashboard Playwright E2E 25 项；真实 AstrBot 4.30.5 宿主测试 53 项（44 个指令、9 个 FunctionTool、真实 Web API 路由）；
- ruff check/format 通过；严格合规自检 78 项通过。
## [1.3.0] - 2026-12-23

### 新增

- **Bangumi 分类直达指令**：新增 5 个中文子指令（含英文别名），直接在对应 Bangumi 分类内搜索：
  - `/冻鳗 动画 <关键词>`（alias `anime`）→ 动画（type 2）
  - `/冻鳗 书籍 <关键词>`（alias `book` / `books`）→ 书籍（type 1）
  - `/冻鳗 游戏 <关键词>`（alias `game` / `games`）→ 游戏（type 4）
  - `/冻鳗 音乐 <关键词>`（alias `music`）→ 音乐（type 3）
  - `/冻鳗 三次元 <关键词>`（alias `real` / `真人`）→ 三次元/真人剧（type 5）
- 分类指令固定搜索类型（即使带 `--类型` 也不会被覆盖），仍支持 `--排序`（`heat`/`rank`/`score`/`match`）与 `--数量`（1–20）；
  候选清单来源标签显示为 `Bangumi · 动画` 等；选择候选、查看条目/剧集/角色等后续流程完全复用现有逻辑。
- `/冻鳗 番组` 保持原行为（可自由用 `--类型 动画/书籍/游戏/音乐/三次元` 指定类型）；帮助文本、README/README_EN 同步更新。
- 测试：`test_plugin_smoke.py` 新增 22 项分类指令断言（含固定类型不被 `--类型` 覆盖、排序/数量透传、来源标签、空关键词用法），
  `test_real_host.py` 校验 23 个指令与 5 个新子指令注册；离线合计 645 项，真实 AstrBot 宿主测试 32 项。
## [1.2.0] - 2026-12-23

### 新增

- **人物/角色作品**：新增 `/冻鳗 作品 <人物ID> [数量]` 与 `/冻鳗 作品 角色 <角色ID> [数量]`
  （别名 参与作品 / 登场作品 / works / appearances），基于 `/v0/persons/{id}/subjects` 与
  `/v0/characters/{id}/subjects`，显示 staff 关系（主角/配角/补间动画/OP・ED 分镜…），默认 20 部、最多 50 部；
  LLM `bangumi_person` 自动附带前 12 部作品。
- **作品详情卡「制作人员」**：`subject_card` 新增 `staff` 区块（最多 8 位，数据来自已有的 `/subjects/{id}/persons`，
  不增加请求），模板展示监督/脚本/音乐等。
- **信息框字段进入文本与 LLM**：新增 `format_facts()` / `format_page(facts=...)`；`/冻鳗 萌百` 文本模式与
  `moegirl_article` 工具都会输出 `【基本信息】` 与资料表字段（本名/声优/萌点/能力/就读学校…），补足 extracts 丢表格的问题。
- **候选/已选状态持久化**：`SelectionStore.export_state()/restore_state()` 序列化候选清单、keyword、
  current 及 current_index（保留剩余 TTL）；每次搜索/选择/显式设定后写入 `context.storage`，`initialize()` 恢复；
  插件重载/重启后仍可继续 `/冻鳗 列表`、`/冻鳗 选择`、`/冻鳗 剧集`。

### 优化

- **HTTP 按 host 限速 + 429 退避**：默认同 host 最小间隔 0.35s（含图片下载）；HTTP 429 优先遵循 `Retry-After`，
  无该头时指数退避（最多 2 次重试）并写 `warning` 日志；`get_wiki_facts` 缓存跟随 `cache_ttl`（默认 1800s）过期刷新。
- **代码结构整理**：`main.py` 只保留插件生命周期、配置与 `@acgn.command` 注册壳；指令实现移到
  `commands.py`（CommandsMixin），偏好持久化移到 `prefs.py`，Web API 移到 `webui.py`，常量/帮助文本/日志辅助
  移到 `constants.py` / `texts.py` / `core/logging_utils.py`。说明：AstrBot 按 handler 的 `__module__` 精确匹配
  插件模块来绑定指令，故指令注册函数必须保留在 `main.py`。
- **测试与 CI**：新增 Dashboard Playwright 浏览器 E2E（`tests/test_dashboard_e2e.py`，21 项）与真实 AstrBot 4.30.5
  宿主 CI job（`tests/test_real_host.py`，校验真实 star_handlers_registry / 指令组子指令 / 真实 FunctionTool schema）；
  新增 `CONTRIBUTING.md` 与 `.github/ISSUE_TEMPLATE/`（Bug / 功能建议）。
- 离线测试 619 项全部通过（test_core 71、test_cards 149、test_routing 75、test_selection 42、
  test_tools_contract 76、test_plugin_smoke 128、test_market_compliance 78）。
## [1.1.1] - 2026-12-23

### 修复

- **旧版信息框兼容**：部分条目（如「鹿目圆」，实测 20 条字段）仍使用 `table.moe-infobox` 的表格布局，
  只有 `div.moe-infobox` 解析会漏掉；`core/wikiinfo.py` 新增 `table.moe-infobox` 的 `tr → td` 解析。
- 中英混排空格只对拉丁**字母**补空格：`超能力者Level 5` → `超能力者 Level 5`，
  不再把 `14岁`/`10月3日` 这类数字+中文错误加空格。
## [1.1.0] - 2026-12-23

### 新增 / 优化

- **萌百人物卡片改用结构化信息框**：`prop=extracts` 会丢掉表格，导致人物页最精华的
  「基本资料」（本名 / 别号 / 发色 / 瞳色 / 身高 / 年龄 / 声优 / 萌点 / 活动范围 / 所属团体…）
  以及「学园都市：书库 的资料」（能力 / 素养判定 / 具体表现 / 就读学校 / 住所 / 暗部…）在正文里缺失。
  现在会抓取条目匿名页面 HTML，用零依赖的 `core/wikiinfo.py`（标准库 `HTMLParser`）解析
  `.moe-infobox` 与 `.acml-dataPanel` 的「标签→值」，在卡片中以两列字段网格展示；
  不再只依赖对长正文的截断。
- 字段处理：最多展示 12 + 12 条、单值限长（52/64 字符）、过长字段整行显示；
  重复的「资料分类」合并，`具体表现1..6` 归并为「具体表现」；忽略 `<sup>` 脚注与 `<style>`；
  中英混排自动补空格（`一方通行Accelerator` → `一方通行 Accelerator`）。
- `MoegirlClient.get_wiki_facts(title)`：只在渲染卡片时抓取页面 HTML（失败静默、不影响正文），
  解析结果做小型缓存（最多 64 条）。
- 更新 `docs/screenshots/moegirl-card.jpg` 为一方通行新版卡片实拍。
## [1.0.1] - 2026-12-23

### 修复

- **指令错误现在会写入 AstrBot 日志**：新增 `_log_failure` 统一记录，
  预期内的网络/接口失败（`HttpError`）用 `logger.warning`（黄色），
  未预期异常用 `logger.error(..., exc_info=True)`（红色 + 完整堆栈）。
  覆盖 Bangumi / 萌娘百科 的搜索、条目、剧集、角色、相关、放送、人物等 12 处错误分支，
  日志前缀为 `[冻鳗]`，内容与用户看到的失败提示一致。
- 辅助性失败（候选缩略图、萌百配图回退、偏好读取等）仍为 `debug` 级别，避免刷屏；
  卡片渲染失败保持 `warning` 并自动降级文本。
## [1.0.0] - 2026-12-23


首个公开版本。

### 功能

- **双数据源**：萌娘百科（匿名只读公开接口：`opensearch` 搜索、`extracts` 正文、`pageimages` 配图）
  与 Bangumi（v0 API：搜索、条目详情、剧集、角色与声优、关联作品、每日放送、人物/角色档案）。
- **自然语言**：向 LLM 注册 9 个 function tools，工具描述内建站点分工与「先查证、勿凭记忆」约束。
- **全中文指令组** `/冻鳗`（别名 `/acgn`）：搜索、候选选择、条目、剧集、角色、相关、放送、人物、萌百正文等。
- **图片卡片**：4 套 HTML 模板（作品详情卡 / 萌百条目卡 / 候选卡 / 列表卡），配图由插件经代理下载并
  base64 内嵌；渲染失败自动降级为文本。
- **多候选选择**：命中多条时列出编号清单，`/冻鳗 选择 N` 选定后复用；同一群共享（不随隔离对话分裂）。
- **标题自动回退**：全角/半角括号、去括号主标题、「·」主名、opensearch 候选建议。
- **网络容错**：HTTP/SOCKS 代理、TTL 缓存、并发限制、Bangumi 429/5xx 指数退避重试、备用 API 地址。
- **WebUI 状态面板**（`views/dashboard`）：数据源状态、配置摘要、已注册工具、会话数与连通性测试。
- **每会话输出偏好**：`/冻鳗 偏好 [图片卡片|自动|纯文本|默认]`，通过 `context.storage` 持久化。
- **国际化**：中文为主；WebUI 英文元数据/配置文案（`.astrbot-plugin/i18n/en-US.json`）、
  en-US 会话下的英文帮助与状态回复、`README_EN.md`。
- **上架合规**：`metadata.yaml`（分类 `utility`、语义化版本、平台声明）、`LICENSE`（MIT）、
  `config.schema.json`（与旧版 `_conf_schema.json` 同步）、CHANGELOG、README 截图、CI 与规范自检。
- 兼容性：修复 Python 3.10 下裸 `host:port` 代理地址解析差异（不再依赖 urllib 的 scheme 判断）。
