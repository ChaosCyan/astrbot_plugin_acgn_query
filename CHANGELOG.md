# 更新日志

本项目遵循[语义化版本](https://semver.org/lang/zh-CN/)。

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
