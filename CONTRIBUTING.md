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
| `main.py` | 插件入口：配置、生命周期、`@acgn.command` **注册壳**（AstrBot 按 handler 的 `__module__` 绑定插件，指令注册函数必须留在 main.py） |
| `commands.py` | `CommandsMixin`：指令实现体（`_impl_cmd_*`）与搜索/卡片/发送辅助 |
| `prefs.py` | `PrefsMixin`：每会话渲染偏好（`context.storage` 持久化） |
| `webui.py` | `WebUIMixin`：Dashboard 状态接口与连通性探测；不包含任何密钥 |
| `texts.py` / `constants.py` | 中英文帮助文本 / 插件元信息常量 |
| `core/http.py` | 统一 HTTP：代理、超时、并发限制、TTL 缓存、**按 host 限速、429 退避** |
| `core/bangumi.py` | Bangumi API 客户端与格式化 |
| `core/moegirl.py` | 萌百匿名 API 客户端、信息框字段文本化 |
| `core/wikiinfo.py` | 零依赖 HTMLParser：解析 `.moe-infobox`（含旧版 table）与 `.acml-dataPanel` |
| `core/cards.py` / `core/render.py` / `templates/` | 卡片数据整形、HTML 渲染与回退 |
| `core/selection.py` | 候选/已选状态（可序列化，支持 `context.storage` 恢复） |
| `tools/acgn.py` | 9 个 LLM FunctionTool 及 `ToolContext` |
| `views/dashboard/` | Dashboard 插件页前端（`AstrBotPluginView` 桥接） |

## 开发约定

- **不新增运行时重依赖**：解析 HTML 用标准库 `HTMLParser`，不要引入 BeautifulSoup 等。
- 新的用户可见错误必须通过 `_log_failure` / `log_failure` 记日志：预期内网络失败用 `warning`，未预期异常用 `error(..., exc_info=True)`。
- 修改 `config.schema.json` 时同步修改 `_conf_schema.json`（两者必须一致，测试会校验）与 `.astrbot-plugin/i18n/en-US.json`。
- 卡片字段的截断/上限放在 `core/cards.py` 并用测试锁定；模板只负责展示。
- 新增指令/工具时同步更新 `texts.py` 帮助文本、`README.md`、`tests/test_routing.py` / `test_tools_contract.py` / `test_plugin_smoke.py`。

## 提交与发布

1. 修改后运行上面全部离线测试、ruff 与 `test_market_compliance.py`。
2. 更新 `CHANGELOG.md`，同步 `metadata.yaml`、`constants.py`、`README*.md` 的版本徽标与测试计数。
3. 提交 PR 前请确认 CI（Ruff / Python 3.10+3.12 / Dashboard E2E / Real AstrBot host）全绿。
4. 版本号遵循 SemVer：修复 → patch，新功能 → minor，破坏性变更 → major。
