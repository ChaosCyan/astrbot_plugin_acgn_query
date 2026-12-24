> **历史文档（v1.4.0–v1.4.1 时期）**：部分描述（如旧的同步模型、指令数、模板数）已过时；当前行为以 `docs/COMMANDS.md` / `CONFIGURATION.md` / `WEBUI.md` / `FAQ.md` 与 `CHANGELOG.md` 为准。

# 插件优化审计（2026-12-23）

对照 [AstrBot 插件开发文档](https://docs.astrbot.app/dev/star/plugin-new.html)、
[插件市场规范 2026-11-25](https://docs.astrbot.app/dev/plugin-market/2026-11-25.html) 与各指南，
以及插件市场下载/星标高位的真实插件实现，逐项审计本插件。

## 1. 调研范围

官方文档（docs/zh/dev，2026-12 拉取）：plugin-new、plugin-publish、plugin-market/2026-11-25、
guides/{simple, listen-message-event, send-message, plugin-config, plugin-i18n, html-to-pic,
storage, session-control, plugin-views/*, plugin-services, ai/tools}、plugin-platform-adapter。

市场数据来自 `https://cloud.astrbot.app/api/v1/market/plugins`（按 downloads / stars 排序，共 3917 个插件）。
下载量头部（快照）：

| 插件 | 下载 | GitHub 星 |
| --- | ---: | ---: |
| anka-afk/meme_manager | 225,209 | 591 |
| DBJD-CR/astrbot_plugin_proactive_chat | 172,542 | 552 |
| lxfight-s-Astrbot-Plugins/astrbot_plugin_livingmemory | 138,352 | 493 |
| Him666233/astrbot_plugin_group_chat_plus | 112,706 | 220 |
| menglimi/astrbot_plugin_private_companion | 110,480 | 668 |
| NickCharlie/astrbot_plugin_self_learning | 71,259 | 480 |
| AgIzT/astrbot_plugin_anysearch | 64,186 | 17 |
| shitianyaa/astrbot_plugin_get_px | 19,597 | 39 |
| Soulter/astrbot_plugin_bilibili | 4,286 | 105 |

同赛道：`in1t1a1/astrbot_plugin_memewiki`（梗百科，22,734 下载）分类为 `utility`。

**头部插件的共同做法**：`category` 分类字段、`config.schema.json` 新配置文件名、
`.astrbot-plugin/i18n/` 国际化、`pages/` 或 `views/` 的 WebUI 可视化页面、CHANGELOG / LICENSE /
CONTRIBUTING / 多语言 README、真实 AstrBot 宿主上的 CI（质量门禁 + 覆盖率）、兼容层（如
meme_manager 的 `astrbot_compat.py` 处理 AstrBot 内部模块布局变化）。

## 2. 本次已落地（v1.6.0）

| 项 | 依据 | 说明 |
| --- | --- | --- |
| `metadata.yaml` 增加 `category: utility` | 新版 plugin-new「推荐的插件市场分类」 | 同类百科查询 memewiki 也用 utility |
| `version` 加引号 | 「请用引号确保 YAML 将版本解析为字符串」 | `version: "1.6.0"` |
| `support_platforms` 补 `webchat` | 新版支持平台表新增 `webchat` | 其余保持已声明平台 |
| 新增 `config.schema.json` | plugin-config：「旧插件可以继续使用 `_conf_schema.json`。两个文件同时存在时只读取 `config.schema.json`」 | 新旧文件内容完全一致，兼容旧版 AstrBot；合规自检强制两者同步 |
| 配置项 `labels` / `subtitles`，修正网络提示（去掉无关 Pixiv 字样） | plugin-config / plugin-i18n | 输出形式下拉框更易理解 |
| `FunctionTool` 改为 `from astrbot.api import FunctionTool`，自动回退旧路径 | ai/tools：「AstrBot v4.30.0 之前的导入方式…」 | 兼容 `>=4.16,<5` |
| 新增 `.astrbot-plugin/i18n/en-US.json` | plugin-i18n | 覆盖 metadata 名称/描述 + 全部配置项文案 |
| 群聊 scope 改用 `event.get_group_id()`（带平台名） | listen-message-event/send-message：开启隔离对话后 `unified_msg_origin` 会按用户改写，群级定位应使用 `get_group_id()` | 修复隔离对话下同群候选/已选状态按用户分裂的 bug；私聊仍按 UMO |
| 自检从 58 → 70 项 | test_market_compliance | 覆盖 category / 引号 / 新旧 schema 一致性 / i18n 完整性 / 新 zip 文件 |

测试：离线 **463** 项通过，联网 **35** 项通过，`ruff check` + `ruff format --check` 通过。

## 3. 建议的下一步（未做，按 ROI 排序)

### A. WebUI 独立面板（中成本，高感知）
头部插件（meme_manager / get_px / livingmemory / self_learning / bilibili）几乎都有 `pages/` 或 `views/` 页面。
可在 `metadata.yaml` 中声明 `views`（`target: plugin_page`），放入 `views/dashboard/index.html` + `app.js`，
用 `context.register_web_api(f"/{PLUGIN_NAME}/status", handler, ["GET"], ...)` 暴露状态：当前配置摘要、
数据源开关、已注册工具、缓存/会话数量，并可加「测试连通性」「清空某会话选择」按钮。
依据：`guides/plugin-views/plugin-page.md` + `web-api.md`。

### B. 候选选择的交互按钮（中成本，部分平台可用）
`send-message.md` 的 `ActionRow` / `Button` + `@filter.button_action("...")`。Telegram / Discord / 飞书 /
QQ 官方机器人 / WebChat 等支持点击回调；aiocqhttp、企业微信等自动退化为文字按钮。应保留现有
`/冻鳗 选择 N` 文本回退，并在按钮 data 中带插件前缀与超时时间（`action_timeout`）。

### C. 精简 LLM 工具描述（低成本，省 token）
当前 9 个工具：描述合计 2729 字符、参数 JSON 合计 2162 字符。`_COMMON_RULES`（"先查证、勿凭记忆"）
在 9 个描述中重复，约 1.2k 字符。可把公共约束压缩成一句短规则并保留每工具独有的站点指引；
需回归 `tests/test_routing.py` 的关键词断言。

### D. 在真实 AstrBot 宿主上跑 CI（中成本，高保障）
现有测试以桩替代 `astrbot`；get_px、livingmemory 等在 CI 里安装真实 AstrBot 再跑质量门禁。
可新增一个 workflow job：pip install 最新稳定版 AstrBot + `python -m pytest` 或运行离线脚本，
防止后续 AstrBot API 变动（如导入路径）在发布后才暴露。

### E. 英文回复 / 多语言 README（中成本，可选）
目前只做了 WebUI 文案国际化；`await self.context.get_locale(event.unified_msg_origin)` 可按会话语言
选择回复文案。可再补 README_EN.md。

### F. 持久化偏好（小-中成本，可选）
用 `self.context.storage`（或 `data/plugin_data/<name>/`）保存每会话的 `render_mode` 偏好、
常用条目/最近查询统计（注意：`/冻鳗 重载` 会清空当前内存候选状态）。

## 4. 1.0.0 首发已实现的后续项

- **A. WebUI 独立面板**：`views/dashboard/{index.html,app.js,style.css}` + metadata `views`；
  `GET /{plugin}/status`、`POST /{plugin}/check`（`context.register_web_api`，旧版自动跳过）。
- **C. 精简 LLM 工具描述**：9 个工具描述 2729 → 1386 字符（-49%），总工具 schema ~4900 → ~3350 字符；
  新增描述预算测试（总量 < 1800、单个 < 260）。
- **E. 体验加分**：`README_EN.md`；en-US 会话的英文帮助 / 状态回复；`/冻鳗 偏好` 每会话输出形式，
  通过 `context.storage` 持久化；`logo.png` 缩至官方推荐的 256×256（220KB → 81KB）。
- 发布版本统一重置为 **1.0.0**（metadata / PLUGIN_VERSION / README 徽章 / CHANGELOG）。
