# 参与贡献

感谢你愿意改进「我是冻鳗糕手」（`astrbot_plugin_acgn_query`）！

## 快速开始

```bash
# 1. 克隆插件到 AstrBot 的 data/plugins 下
git clone https://github.com/ChaosCyan/astrbot_plugin_acgn_query.git
# 2. 在 AstrBot 的 Python 环境中运行离线测试（无需安装 AstrBot）
pip install aiohttp pydantic jsonschema jinja2 pyyaml Pillow
python tests/test_core.py
python tests/test_cards.py
python tests/test_routing.py
python tests/test_selection.py
python tests/test_tools_contract.py
python tests/test_plugin_smoke.py
python tests/test_v14_features.py
python tests/test_webui_console.py
python tests/test_storage_compat.py
python tests/test_market_compliance.py
# 3. 代码风格（CI 同样检查）
pip install ruff
ruff check . && ruff format --check .
```

测试全部为**离线**：用桩替代 AstrBot，不会访问网络。需要联网的端到端验证（手动执行）：

```bash
python tests/verify_live.py --proxy http://127.0.0.1:7890   # Bangumi + 萌百真实接口
python tests/render_preview.py --proxy http://127.0.0.1:7890 # 渲染 4 套卡片预览
```

浏览器 / 真实宿主测试（CI 有独立 job）：

```bash
pip install playwright && python -m playwright install chromium
python tests/test_dashboard_e2e.py        # Dashboard 面板 UI（mock 桥接）
pip install astrbot==4.30.5
python tests/test_real_host.py            # 真实 AstrBot 注册表 + FunctionTool 冒烟
```

## 代码结构

| 位置 | 说明 |
|---|---|
| `main.py` | 插件入口：配置、生命周期、`@acgn.command` **注册壳**与裸 `/冻鳗` 图文指南入口（AstrBot 按 handler 的 `__module__` 绑定插件，指令注册函数必须留在 main.py） |
| `commands.py` | `CommandsMixin`：基础指令实现体（`_impl_cmd_*`，与 features 合计 50 个子指令）与搜索/卡片/发送辅助 |
| `features.py` | `FeatureCommandsMixin`：AniList/书架/登录/订阅/猜番/以图搜番等指令、按用户/订阅锁与后台调度 |
| `prefs.py` | `PrefsMixin`：每会话渲染偏好（`context.storage` 持久化） |
| `webui.py` | `WebUIMixin`：Dashboard 状态/连通性/配置/用户账号/逐会话订阅 API；不包含任何密钥 |
| `core/console.py` | WebUI 控制台后端：schema 动态表单、配置校验/保存/回滚、用户登录信息列表/绑定/远端刷新/退出/清缓存、逐会话订阅 CRUD |
| `core/storage.py` | 存储兼容层：新版 `context.storage` ↔ AstrBot 4.30.5 Star KV（`PluginKVStorage` + 自愈 key 索引；读写失败不静默丢旧键） |
| `texts.py` / `constants.py` | 中英文帮助文本 / 插件元信息常量 |
| `core/http.py` | 统一 HTTP：代理、超时、并发限制、TTL 缓存、**按 host 限速、429 退避** |
| `core/bangumi.py` | Bangumi API 客户端、每用户 token、收藏/剧集进度/浏览接口与格式化 |
| `core/moegirl.py` | 萌百匿名 API 客户端、信息框字段文本化 |
| `core/wikiinfo.py` | 零依赖 HTMLParser：解析 `.moe-infobox`（含旧版 table）与 `.acml-dataPanel` |
| `core/guide.py` | 图文使用指南中/英文内容（四步流程、分组命令、小技巧），供指南卡渲染与测试 |
| `core/cards.py` / `core/render.py` / `templates/` | 卡片数据整形（含 `profile_card`、`guide_card`、`compare_card`、`image_search_card`）、HTML 渲染与回退（10 套模板，含 `card_profile.html`、`card_guide.html`、`card_compare.html`、`card_image_search.html`） |
| `core/selection.py` | 候选/已选状态（可序列化，支持 `context.storage` 恢复） |
| `core/anilist.py` / `core/tracemoe.py` | AniList GraphQL 客户端（搜索/本季/推荐/标题匹配）/ trace.moe 以图搜番 |
| `core/shelf.py` / `core/digest.py` / `core/quiz.py` | 收藏模型 + 多用户账号存储 / **远端为准**（`fetch_remote_shelf` / `update_remote_collection`） / 逐会话订阅、仅日漫筛选 / 猜番逻辑 |
| `core/profile.py` | Bangumi 个人主页：资料 + 收藏统计（状态/类型分布、标签、**12 条高分作品**、**10 条最近更新**）与文本降级 |
| `core/providers.py` | Provider 注册表：能力矩阵、启停状态、Dashboard 数据源与扩展功能统计 |
| `core/logging_utils.py` | 失败日志分级（HttpError→warning，未知异常→error+堆栈） |
| `tools/acgn.py` | 9 个 LLM 工具（插件模块内的 `ContextFunctionTool(FunctionTool)` 子类，`call()` 路径）+ `ToolContext` |
| `views/dashboard/` | WebUI 控制台前端（`AstrBotPluginView` 桥接）：总览 / 配置 / 订阅 / 用户账号四标签页，暗色 + 响应式 |

## 开发约定

- **存储统一入口**：一律使用 `self.storage`（`main.__init__` 里 `resolve_storage(self, context)` 自动选择新版 `context.storage` 或 AstrBot 4.30.5 的 Star KV）；**不要直接读 `self.context.storage`** —— 4.30.5 的 `Context` 没有该属性。新增持久化键时确保通过 `self.storage` 写入（KV 适配器靠索引枚举 keys）；`test_real_host.py` 必须保持无 `context.storage` 的真实形态，`test_storage_compat.py` 覆盖 KV-only 路径。
- **WebUI error_response**：真实 `astrbot.api.web.error_response(message, *, status_code=...)` 的 `status_code` 是 keyword-only；在 `webui.py` 必须写 `_error_response(msg, status_code=400)`，否则异常处理会抛 TypeError 被兜底成 `Internal server error`（`test_storage_compat.py` 用 keyword-only 假实现锁定）。
- **远端为准（v1.4.5 起）**：`/书架`、`/我的`、`/统计`、私聊 `/账号` 与 WebUI「刷新收藏」/绑定先 `fetch_remote_shelf` 从 Bangumi 拉取并覆盖缓存；**WebUI 账号页仅用 `get_user_collection_total` 轻量取远端总数（每账号 1 请求，不翻页）**；修改一律走 `update_remote_collection`（先 `get_user_collection` 读远端当前收藏保留原字段，再 `post_user_collection` 直写；剧集进度走 `push_episode_progress`）。**不要**恢复 `sync_shelf`/dirty/本地待推送队列；写失败直接报错不写本地假数据。改相关逻辑同步 `test_v14_features.py` 与 `test_webui_console.py`。
- **WebUI 确认弹窗**：不要用 `window.confirm`（AstrBot 插件 iframe 可能禁用原生弹窗，旧版订阅「移除」因此点不动）；统一使用 `views/dashboard` 的页面内 `#confirm-modal` / `confirmDialog({...})`（订阅移除、账号退出登录、清除缓存）。E2E 需覆盖弹窗取消/确认、移除后列表变化，并断言无原生 dialog。
- **不新增运行时重依赖**：解析 HTML 用标准库 `HTMLParser`，不要引入 BeautifulSoup 等。
- 新的用户可见错误必须通过 `_log_failure` / `log_failure` 记日志：预期内网络失败用 `warning`，未预期异常用 `error(..., exc_info=True)`。
- 修改 `config.schema.json` 时同步修改 `_conf_schema.json`（两者必须一致，测试会校验）与 `.astrbot-plugin/i18n/en-US.json`。
- 卡片字段的截断/上限放在 `core/cards.py` 并用测试锁定；模板只负责展示。
- 新增指令/工具时同步更新 `texts.py` 帮助文本、`README.md`、`tests/test_routing.py` / `test_tools_contract.py` / `test_plugin_smoke.py`；新功能须补 `test_v14_features.py` 或对应测试。
- 新增数据源时先在 `core/providers.py` 登记 spec/能力，客户端保持独立可测，接入 `main._apply_config` 与配置 schema/i18n。
- **用户隐私**：Bangumi 个人令牌仅存插件存储（`self.storage`，`bangumi:account:v1:{platform}:{sender}`），不得写入日志、回复或 Dashboard；聊天登录指令只在私聊接受。WebUI 的 `/accounts` 只返回公开摘要，`/config` 对 secret 只返回 `has_value`；`bind` 表单提交后前端立即清空令牌输入。`shelf:v1:*` 现在只是 Bangumi 远端收藏的**缓存快照**（登出/换绑/清除缓存会删），订阅键 `digest:v1:*`；改动数据模型时注意 `version`/迁移与 3000 条截断保护。
- **个人主页卡**：`core/profile.py::build_profile_stats` 只做纯统计，`core/cards.py::profile_card` 做裁剪/转义，模板 `templates/card_profile.html` 只展示；每次调用先 `/v0/me` + 全量收藏实时拉取（`MAX_USER_COLLECTIONS = 3000`，超上限时用 `truncated_note` 动态说明）；**高分作品 12 条 / 最近更新 10 条**；头像/高分封面复用 `renderer.image_uri` / `_cover_uris`；纯文本降级走 `compose_profile_text`；`tests/test_v14_features.py::test_profile_unit` 锁定统计/12+10/动态 3000 提示/空态/模板。
- **以图搜番引用图**：QQ 引用消息的图片在 AstrBot `Reply.chain`（`Reply` 组件的 `chain` 字段）里；`_collect_image_segments` 递归收集（支持嵌套引用、dict 形式，限深去重），**当前消息原生图片优先于引用图**；改提取逻辑时同步 `tests/test_v14_features.py` 的引用图用例与 `test_real_host.py` 的真实 `Reply`/`Image` 组件检查。
- **以图搜番卡片（v1.4.17）**：`features._impl_cmd_image_search` → `_enrich_image_search`（AniList `get_media` + Bangumi 原生标题/年份匹配）→ `cards.image_search_card` → `card_image_search.html`。命中帧预览由 `core/tracemoe.py::preview_image_url` 取 `size=l/m`；用户截图缩略图走 `CardRenderer.bytes_uri`；同一作品同一集同一秒的重复命中帧自动合并；低相似度、补充失败与配额写入页脚提示。改模板时保留视口约定（820/776、`min-height: 100vh`、居中），并同步 `test_cards.py::test_image_search_card` 与 `tests/test_v14_features.py` 的图文卡片用例。
- **传播入口与零门槛文案（v1.4.18）**：`guide.py::build_guide_payload` 的 `promo` 字段 → `cards.guide_card` 的 `promo_left/right` → 指南卡底部条；`card_digest.html` 改为渲染 `card.footer`（由 `_build_digest_card` 传入含插件市场入口的文案）；`card_quiz.html`、`card_image_search.html` 页脚/链接行带「插件市场搜『我是冻鳗糕手』」；`image_search_card` 提供 `market_hint`。README 首屏、`metadata.yaml`/`en-US.json`、`texts.py` 的零门槛说明保持一致：**指令模式无需 LLM/API Key，卡片需 T2I remote，失败回退文字**。增删卡片/首屏元素时同步 `tests/test_cards.py`、`test_v14_features.py` 与 `test_market_compliance.py`。
- **像素猜番（v1.4.19）**：`core/quiz.py` 提供出题、3 条线索（标签/简介需过滤作品名，不能泄题）、计分与排行榜纯逻辑；`features._impl_cmd_quiz` 维护每会话 `current`（`stage`/`attempts_left`/`eliminated`/`clues`/`hint_level`）与 `scores`；`CardRenderer.pixelated_uri` 用 Pillow 生成 10/22/44 像素宽封面，无 Pillow 时用 `BLUR_FALLBACK` 的 CSS 模糊兜底。规则：全群共用 3 次机会；答错只揭开像素并排除选项；提示只解锁文字线索且扣分；进行中再发 `/猜番` 重发当前题，`下一题` 才换题；答对/用尽/跳过都揭晓答案与详情。改玩法时同步 `card_quiz.html`、`test_cards.py` 与 `test_v14_features.py`。
- **更新日志写法**：只写玩家可感知的功能新增、优化与修复，不写 README/首屏/文档/GitHub/topics/测试计数等过程信息；`test_market_compliance.py::test_changelog_style` 会拦截这些词与测试/验证类元信息。
- **无空格猜番**：`猜A`/`猜B`/`猜C`/`猜D` 是 `main.py` 中独立注册的子指令（别名 `猜a-d`、`猜番A-D`），直接委托 `_impl_cmd_quiz(event, "A"…"D")`；不能只依赖 `/冻鳗 猜 A`（AstrBot 按空格分词，未注册的 `猜A` 会被当成 LLM 请求）。新增/调整猜番指令时同步 `test_plugin_smoke.py`、`test_real_host.py`（命令表与别名）及 `texts.py`/README。
- **每日日漫推送**：订阅按会话保存 `enabled` / `time`（`digest:v1:*`），关闭时保留记录；内容只取 Bangumi 当日放送表中的**日漫**（`classify_anime_origin`：meta_tags → tags → infobox 国家/地区 → 假名/电视台/官网证据；未知与合拍按非日漫排除），名称为封面由 `card_digest.html` 渲染为一张图（最多 24 部）；`/冻鳗 今日新番` 为手动入口（未订阅仅即时查看；已开启订阅的会话会记为今日已推送，避免当天定时重复）。改内容时同步 `core/digest.py`、`features.py`（`_build_digest_card` / `_maybe_send_digests` / `_impl_cmd_today`）、模板与 `test_v14_features.py`。
- **逐会话订阅管理**：`core/console.py` 提供 `list_subscriptions` / `save_subscription` / `delete_subscription`；**规范 scope = `group:{平台实例id}:{群号}`**（`CommandsMixin._scope(event)` 用 `get_platform_id()`，与 UMO 第一段一致；`canonical_scope_for_session` 负责剥离 unique_session 的 `_`/`%` 前缀并迁移合并旧记录）。WebUI 新增/保存订阅按 session 推导，**忽略客户端任意 `scope`**（`scope` 仅用于定位既有记录，且必须是合法 `平台id:消息类型:会话id`）；调度器与命令/WebUI 共用 `_subscription_lock()`，发送前在锁内重读记录；发送失败/内容失败的 `last_date`/重试语义见 `docs/COMMANDS.md`。WebUI「订阅」页与 `/冻鳗 订阅` 共用 `digest:v1:*` 数据，改后刷新 `_summary["subscription_count"]` 并调用 `_start_digest_scheduler()`；`/重载` 也会启动调度。新增/修改订阅 API 后同步 `test_webui_console.py`、`test_dashboard_e2e.py` 与 `test_real_host.py` 路由断言。
- **并发/失败语义（v1.4.7）**：账号写操作、全量刷新、登出/换绑在 `_user_lock(user_key)` 内串行，并在写前用 `_account_is_current` 复核令牌/UID；`console` 的 bind/logout/sync/clear 共用同一把锁。`fetch_remote_shelf` / `update_remote_collection` / `clear_*` / `save_*` 的 `bool` 返回值必须检查：存储失败要报错，不能回复「已退出/已登录」假成功。`PluginKVStorage._load_index` 读取失败不缓存空集、`_save_index` 失败向上抛并在后续写入补写完整索引。`_maybe_send_digests` 重试/内容失败/`last_date` 写失败内存去重见 `docs/COMMANDS.md`。
- **远端数据形态（v1.4.7）**：真实 `/v0/subjects/{id}` 的 `type=int`、`rating=dict`、`tags=list[dict]`、`eps`、`images` 由 `BangumiClient.brief_subject()` 归一化；`_resolve_bangumi_target` 合并 raw+brief，供 `/对比` 与收藏写回使用。不要用 Fake 的已格式化字段假设真实结构；`FakeBgm` 已加 `fetch_all_user_collections_with_total`（真实 `remote_total`）与 `brief_subject` 回归路径。
- **隐私与安全（v1.4.7）**：`normalize_remote_collection` 保留 `private`，`collection_payload` 回传 `private`；群聊 `/书架`、`/我的` 通过 `_without_private_entries` 隐藏私密条目并提示，群聊 `/账号` 不显示书架数量。真实错误文本/代理密码脱敏（`/代理` 回复用 `_mask_proxy`）；`/对比` 不再把 AniList 条目 ID 当排名。
- **工具归属**：9 个工具用 `tools/acgn.py::ContextFunctionTool`（pydantic `FunctionTool` 子类，`call(context, **kwargs)` 调 handler），不要退回 `FunctionTool(handler=partial(...))`——否则 `tool.__module__` 归属 astrbot，WebUI origin/权限/按插件过滤失效；`test_real_host.py` 用真实 `_resolve_tool_handler_module_path` 与 `.call()` 锁定。
- **多候选续执行（v1.4.8；v1.4.16 泛化到对比/推荐）**：`SessionState.pending_action` 随候选状态持久化（`export_state/restore_state`），绑定 `candidate_ids`、`owner`、`TTL`；`_resolve_bangumi_target(..., pending_action=...)` 在多候选时挂起，`kind` 支持 `collection` / `compare` / `recommend`。`_impl_cmd_select` 经 `_take_pending_action` 校验候选与 owner 后先出详情，再分派 `_continue_pending_{collection,compare,recommend}_action`；新搜索（`_send_search_result`）、新目标解析、直接 ID/当前选择、其他详情命令都会清旧意图；群聊仅 owner 可续写/继续对比推荐。不要把它改成“无条件按当前登录用户写入”，否则会跨用户误写。
- **候选序号快捷写（v1.4.9）**：`_select_candidate_by_index_for_write` 在任何有效的 SelectionStore 候选清单存在时把写指令数字目标按候选序号处理（`/想看 2`、`/评分 2 9`、`/进度 2 2`、`/短评 2 文本`），否则按 ID。`reply.search_cover_limit` 默认 10、上限 20；`initialize()` 的 `_migrate_legacy_cover_limit` 会把旧默认 4 一次性迁到 10（KV marker `migration:v1.4.9:cover_limit_10`），之后尊重手动值。改候选卡/封面逻辑同步 v14 回归。
- **多 yield 与 stop_event（v1.4.10）**：AstrBot 的 `PipelineScheduler._process_stages` 在 handler `yield` 后检查 `event.is_stopped()`，一旦为真就 break/return 并关闭生成器。因此**不要在会多次 yield 或 yield 后还有写入/后置处理的命令开头调用 `event.stop_event()`**；让处理函数自然 yield 完，发送结果会置 `_has_send_oper`，ProcessStage 不会回落 LLM。只有单结果命令保留提前 stop。`VEvent` 现记录 `stopped` 并带 `is_stopped()`；v14 的 `_collect_pipeline` 模拟该调度器语义，请用它覆盖多 yield/后置处理（不要只用 `_collect`）。
- **Bangumi 角色/人物名称搜索（v1.4.11；v1.4.12 起仅用于 `/作品` 名称查询与实体候选，`/人物`、`/角色 <人名>` 已改走萌百）**：`BangumiClient.search_characters/search_persons` 调实验性 `POST /v0/search/{characters,persons}`；`normalize_entity_name/entity_name_score` 归一化日文旧字体与简繁并打分（3 精确/2 包含/0 无关）。`_resolve_entity_name` 实现主类型→跨类型回退与多候选；SelectionStore 新增可持久化的 `KIND_BANGUMI_CHARACTER/PERSON`，`/选择` 会渲染对应档案；`/作品` 无参数时使用当前角色/人物选择。`_resolve_subject_arg` 返回 `(id, hint, pending_results)`，多候选必须由调用方 yield——v1.4.11 修复了它在内部 `async for _ in _send_search_result(...): pass` 丢弃候选导致 `/条目`、`/剧集`、`/角色`、`/相关` 多候选完全无回复的 bug。改实体搜索/候选逻辑同步 v14 `test_entity_name_search`。
- **人名查询走萌百（v1.4.12）**：`/人物`、`/人物 角色` 的名称路径只调 `MoegirlClient.search`，经 `_send_moegirl_entity_results`（精确标题→直接 `_send_moegirl_page`；否则萌百候选→`/选择`），**不得**回退 `search_persons/search_characters`；萌百关闭/无结果时明确提示。`/角色 <人名>` 只先做精确作品名识别（Bangumi subject search，异常/关闭可忽略），随后同样走萌百；萌百无结果才回退模糊作品候选。`/作品` 名称查询、实体候选与 `/选择` 的 `KIND_BANGUMI_CHARACTER/PERSON` 档案流程继续服务 `/作品` 与数字 ID，不要误删。`test_entity_name_search` 覆盖萌百主路径、候选 `/选择`、Bangumi 故障/关闭、数字 ID 与 `/作品`。
- **插件展示与元数据（v1.4.13）**：`metadata.yaml` 的 `short_desc` ≤50 字、`desc` 30–120 字、单段纯文本、不含版本历史/反引号；更新日志只写 `CHANGELOG.md`；`i18n/metadata` 同步简洁英文版。`tags` ≤8 且无重复；README 保留插件市场 / 压缩包 / Git 克隆三种安装方式；不在文档中检查或记录市场上架状态（是否上架由维护者自行发布）；`PUBLISH.md` 仅维护发布/上架步骤与自检清单。对照基准：2026-12-25 AstrBot Cloud 市场 Top150 下载/120 星标插件，`desc` 中位约 56 字、标签中位 0–2。`test_market_compliance` 会拦截长简介/版本历史泄漏/标签过多。
- **更新日志（v1.4.15）**：`CHANGELOG.md` 只写插件实际功能新增、优化、调整与修复。不写用户要求/反馈复述、调研/对比/参考过程、文档检查、验证计数与测试结果；合并同类改动，每条尽量一句话。`test_market_compliance.py::test_changelog_style` 限制总长（≤10000 字符）、最新条目（≤800 字符）与单版本条目（≤1200 字符），并禁止过程/验证类词语和小节。过程细节放在提交信息或内部文档。
- **图文指南与对比卡（v1.4.16）**：`core/guide.py::build_guide_payload(locale, version)` 提供中英文内容，`cards.guide_card` + `card_guide.html` 渲染；`_impl_cmd_help` 统一出图（`纯文本` 偏好或渲染失败回退 `HELP_TEXT`/`HELP_TEXT_EN`）。裸 `/冻鳗`/`/acgn` 由 `main.py` 的 `cmd_root_help` + `_BareCommandOnly` 精确匹配（不与子指令重复触发）；模块加载时把根 `CommandGroupFilter.equals` 置 False，避免 AstrBot 对裸组名抛 `command_group_help`。**不要删除该兼容钩子**，否则裸 `/冻鳗` 会被 AstrBot 内置帮助拦截；`test_real_host.py` 用真实过滤器锁定裸入口/子指令匹配。`/对比`、`/推荐` 通过 `pending_action.kind` 自动续执行；对比数据由 `_build_compare_payload` → `cards.compare_card` → `card_compare.html`，文本降级保留旧字段并补充新信息。AniList 富字段在 `_MEDIA_FIELDS` 与 `_normalize_media`（热度、收藏、均分、标签去剧透、日期、制作、高清封面、简介）；改这些字段同步 `test_anilist_unit`、`test_guide_and_compare_upgrade`、`test_cards.py` 与真实宿主断言。
- **文档**：`README.md`/`README_EN.md` 只留概览与核心入口；完整 50 个子指令与裸入口、配置、WebUI、FAQ 分别在 `docs/COMMANDS.md`、`CONFIGURATION.md`、`WEBUI.md`、`FAQ.md`，更新功能时同步这些文件与 README 链接。
- **新增配置项**：只要写进 `config.schema.json`（并同步 `_conf_schema.json` / i18n），WebUI 配置页就会自动生成对应控件；带 `slider` 的 int 自动 clamp，带 `options` 的 string 自动下拉。新增 Web API 时记得在 `WebUIMixin._register_web_views` 注册并补 `test_webui_console.py` / `test_dashboard_e2e.py`。

## 提交与发布

1. 修改后运行上面全部离线测试、ruff 与 `test_market_compliance.py`。
2. 更新 `CHANGELOG.md`，同步 `metadata.yaml`、`constants.py`、`PUBLISH.md`、i18n、`README*.md` 的版本徽标与测试计数（当前 v1.4.19：离线 1418 / 合规 92 / E2E 168 / 真实宿主 75）。
3. 提交 PR 前请确认 CI（Ruff / Python 3.10+3.12 离线测试含 v1.4 / 合规 / Dashboard E2E / Real AstrBot host）全绿。
4. 版本号遵循 SemVer：修复 → patch，新功能 → minor，破坏性变更 → major。
