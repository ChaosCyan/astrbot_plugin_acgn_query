# 参与贡献

感谢愿意改进「我是冻鳗糕手」（`astrbot_plugin_acgn_query`）。提交前请运行测试与 `ruff`；改动尽量聚焦一个主题，并说明测试结果。

## 快速开始

```bash
git clone https://github.com/ChaosCyan/astrbot_plugin_acgn_query.git
cd astrbot_plugin_acgn_query
pip install aiohttp pydantic jsonschema jinja2 pyyaml Pillow ruff

# 离线测试（无需安装 AstrBot，不访问网络）
for t in tests/test_core.py tests/test_cards.py tests/test_routing.py \
  tests/test_selection.py tests/test_tools_contract.py tests/test_plugin_smoke.py \
  tests/test_v14_features.py tests/test_webui_console.py \
  tests/test_storage_compat.py tests/test_market_compliance.py; do
  python "$t" || break
done

ruff check . && ruff format --check .
```

可选的真实环境验证：

```bash
# 联网验证数据源 / 卡片渲染
python tests/verify_live.py --proxy http://127.0.0.1:7890
python tests/render_preview.py --proxy http://127.0.0.1:7890

# Dashboard E2E
pip install playwright && python -m playwright install chromium
python tests/test_dashboard_e2e.py

# 真实 AstrBot 宿主（注册表 / 指令 / 工具）
pip install astrbot==4.30.5
python tests/test_real_host.py
```

## 代码结构

| 位置 | 职责 |
|---|---|
| `main.py` | 插件入口、配置与生命周期、**指令注册**、裸 `/冻鳗` 图文指南入口 |
| `commands.py` | 基础指令、搜索/候选、卡片发送与公共辅助 |
| `features.py` | AniList、以图搜番、书架/登录、订阅/日报、猜番、随机等增强指令 |
| `prefs.py` | 每会话渲染偏好 |
| `webui.py` / `core/console.py` | Dashboard 页面接口与后端（配置、账号、订阅） |
| `core/` | 数据客户端与模型：Bangumi / 萌娘百科 / AniList / trace.moe / HTTP / 存储 / 候选 / 收藏 / 订阅 / 猜番 / 卡片 / 渲染 / 指南 |
| `templates/` | 10 套 Jinja 图片卡片模板 |
| `tools/acgn.py` | 9 个 LLM 工具 |
| `views/dashboard/` | WebUI 控制台前端 |
| `tests/` | 离线测试与联网/浏览器/真实宿主验证脚本 |

## 开发约定

### AstrBot 兼容

- **指令注册留在 `main.py`**（AstrBot 按 handler 的 `__module__` 绑定插件）。不要删除裸 `/冻鳗` / `/acgn` 的兼容钩子（`_BareCommandOnly`、`CommandGroupFilter.equals = False`）；指南入口处理函数使用 `cmd_guide_entry`，不要改回 `cmd_root_help`（AstrBot 按「模块名_函数名」持久化 `resolved_command`，旧配置会把生效主名覆盖回 `冻鳗`）。
- **不要过早 `event.stop_event()`**：AstrBot 4.30.5 的调度器在 handler `yield` 后检查 `is_stopped()`，会关闭生成器。会多次 yield 或 yield 后还要写状态/发详情的命令必须自然跑完；单结果命令才提前 stop。多 yield 流程用 `_collect_pipeline` 测试。
- **存储统一走 `self.storage`**，不要直接读 `self.context.storage`（4.30.5 的 `Context` 没有该属性）。
- **WebUI**：`error_response(..., status_code=...)` 的 `status_code` 是 keyword-only；确认操作使用页面内 `confirmDialog`，不要用 `window.confirm`。
- **工具归属**：LLM 工具使用 `ContextFunctionTool(FunctionTool)` 子类，不要退回 `FunctionTool(handler=partial(...))`。

### 数据、状态与隐私

- **收藏以远端为准**：读取先用 `fetch_remote_shelf` 覆盖缓存，写入走 `update_remote_collection` / `push_episode_progress`；写失败直接报错，不做本地假成功或待推送队列。
- **账号并发**：写、刷新、登录/登出、换绑按用户加锁，写前复核账号仍是当前令牌；存储失败不得回复成功。
- **scope**：群聊用「平台实例 + 群号」；订阅 scope 为 `group:{平台实例id}:{群号}`；WebUI 新增/保存订阅忽略客户端任意 scope；调度器与命令共用锁并在发送前重读记录。
- **隐私**：Bangumi 令牌只存插件存储，不进日志、回复或 WebUI；登录仅私聊；群聊隐藏私密收藏；代理密码脱敏。
- **真实数据**：Bangumi 条目的 `type`、`rating`、`tags`、`eps` 等以真实 v0 结构为准，经 `BangumiClient.brief_subject` 归一化；不要按假数据结构写死。

### 配置、依赖与扩展

- 不新增加重运行时依赖；HTML 解析使用标准库 `HTMLParser`。
- 改 `config.schema.json` 必须同步 `_conf_schema.json`（内容一致）与 `.astrbot-plugin/i18n/en-US.json`。新配置会自动进入 WebUI 表单，支持 `slider` clamp 与 `options` 下拉。
- 新增数据源先在 `core/providers.py` 登记，客户端保持独立可测；新增指令/工具同步 `texts.py`、README/docs 与路由/契约测试。
- 新 Web API 在 `WebUIMixin._register_web_views` 注册，并补 `test_webui_console.py` / `test_dashboard_e2e.py`。
- 用户可见错误统一经 `_log_failure` / `log_failure` 记录：预期网络失败 `warning`，未知异常 `error(..., exc_info=True)`。

### 卡片与功能边界

- **卡片分层**：`core/cards.py` 负责数据裁剪、截断与 HTML 转义，模板只展示（Jinja 未开 autoescape）；图片走 data URI；纯文本偏好或渲染失败必须回退可读文本。
- **模板约定**：保持 820 视口、776px 卡片宽、`min-height: 100vh` 与居中布局；新模板加入 `core/render.py::TEMPLATE_FILES` 并补测试。
- **以图搜番**：`_collect_image_segments` 支持嵌套引用且当前消息图片优先；`preview_image_url` 生成命中帧预览；同作品同集同秒的重复命中合并；补全失败不阻断识番；低相似度有提示。
- **像素猜番**：像素封面渐进揭示，全群共用 3 次机会，答错排除选项并揭开更多像素，提示扣分，按玩家记录积分；线索不得泄露作品名，卡片数据不含答案；进行中 `/猜番` 重发当前题，`下一题` 才换题；`猜A-D` 无空格指令在 `main.py` 独立注册。
- **对比/推荐**：多候选通过 `pending_action` 挂起，`/选择 N` 校验发起人后先出详情再自动续执行；新搜索/新目标应清除旧意图。
- **人物查询**：角色/人物名称查询走萌娘百科；`/作品` 名称与数字 ID 仍走 Bangumi 实体流程，不要改回旧路径。
- **订阅**：只推当日日漫，逐会话保存开关与时间（关闭保留记录）；修改订阅逻辑同步 WebUI、调度器与 `test_v14_features.py` / `test_webui_console.py` / `test_dashboard_e2e.py`。

## 测试要求

- 纯逻辑放 `core/` 并写单测；模板在 `test_cards.py` / `test_v14_features.py` 断言关键内容、转义与空态；命令流程覆盖成功、失败与边界；隐私、存储、WebUI 改动补对应回归。
- 测试应使用桩与假客户端，不访问网络；不要用 mock 绕过关键错误路径。
- 提交前至少运行完整离线测试与 `ruff`。涉及 WebUI 运行 `test_dashboard_e2e.py`；涉及指令/工具尽量运行 `test_real_host.py`。

## 提交与发布

- 提交信息简洁说明改动内容；一个 PR 尽量只做一件事，附测试结果与必要的截图。
- 版本使用 SemVer。发布时更新 `metadata.yaml`、`constants.py`、README 徽标与 `CHANGELOG.md`（只写面向用户的变化），并按 `PUBLISH.md` 打包、打 tag、创建 Release。
- 行为变更同步 `README.md`、`README_EN.md` 与 `docs/`；文档只保留当前有效内容。

## 反馈问题

请附上 AstrBot 版本、平台适配器、复现步骤与相关 `[冻鳗]` 日志；**不要粘贴 Bangumi 令牌或代理密码**。
