# 发布与上架清单（维护者）

> GitHub Release 发布、AstrBot Cloud 提交 / 更新与上架前自检。

## 0. 当前信息核对

| 项 | 当前值 |
| --- | --- |
| `plugin_id`（`author/name`） | `ChaosCyan/astrbot_plugin_acgn_query`（发布后保持稳定） |
| `author` / `repo` | `ChaosCyan` / <https://github.com/ChaosCyan/astrbot_plugin_acgn_query> |
| 元数据版本 | `1.5.1`（`metadata.yaml` 为准；`constants.py`、README / README_EN 徽标与 `CHANGELOG.md` 保持一致） |
| 分类 / 平台 / AstrBot | `utility`、11 个官方 `support_platforms` key、`astrbot_version: ">=4.16,<5"` |
| 简介 | `short_desc` 50 字、`desc` 112 字；版本历史只放 `CHANGELOG.md` |
| 标签 | `二次元`、`番剧`、`追番`、`动漫`、`动画`、`QQ机器人`、`Bangumi`、`以图搜番`（≤ 8） |
| Logo / 许可证 | `logo.png` 256×256 RGBA PNG / MIT（`LICENSE`） |

元数据结构、简介长度、标签数量与中英文一致性由 `tests/test_market_compliance.py` 自动校验：

```bash
python tests/test_market_compliance.py --strict
```

## 1. 发布新版本（GitHub）

```bash
# 修改代码 / 文档 / CHANGELOG 后：
git add .
git commit -m "fix: ... (vX.Y.Z)"
git tag vX.Y.Z
git push origin main
git push origin vX.Y.Z
```

创建 GitHub Release 并上传 `astrbot_plugin_acgn_query.zip`。压缩包由插件根目录打包，排除 `.git`、`__pycache__`、`.ruff_cache`、`.venv`、`tests/_preview`、`docs/screenshots`、`*.pyc` 与 `*.zip`；包内顶层目录名必须为 `astrbot_plugin_acgn_query`。README 预览截图与 GIF 只保留在仓库，不进入安装包，包内 README 的图片链接指向仓库资源。

## 2. 提交 / 更新 AstrBot Cloud

1. 打开 <https://cloud.astrbot.app/publish>，注册 / 登录 AstrBot Cloud 账号；
2. 填写仓库地址 `https://github.com/ChaosCyan/astrbot_plugin_acgn_query`；
3. 系统读取 `metadata.yaml` 生成市场记录（`plugin_id = author/name`，`category`、`tags`、`short_desc`、`desc`、`views` 亦来自该文件）；
4. 提交审核；通过后可在插件市场搜索「我是冻鳗糕手」或相关关键词。后续更新推送新版本后，按 Cloud 页面提示更新市场记录。

> 市场记录中的 `author`、`name`、`repo` 必须与 `metadata.yaml` 一致，发布后不要更改；`version` 使用不带 `v` 前缀的语义化版本。

## 3. 上架前自检项

- [ ] `metadata.yaml` 的 `name` 与压缩包内目录名一致（`astrbot_plugin_acgn_query`）；
- [ ] `version` 为语义化版本且不带 `v` 前缀，并在 `constants.py`、`CHANGELOG.md`、README / README_EN 徽标同步；
- [ ] `repo` 是真实可访问的 GitHub HTTPS 地址；
- [ ] `author` 不含 `/`，且与仓库所有者一致（市场据此去重）；
- [ ] **简介保持精简**：`short_desc` ≤ 50 字、`desc` 30–120 字、纯文本单段、不含版本历史 / 更新日志 / 反引号；`i18n.en-US` 同步简洁版本；
- [ ] `tags` ≤ 8 个、无重复；`category: utility`；`support_platforms` 均为官方 key；
- [ ] `logo.png` 存在（256×256）；`views` 指向存在的视图文件；
- [ ] 压缩包 **< 16MB**，含 README、CHANGELOG、metadata、核心视图与 tests；不携带 `docs/screenshots`（截图仅保留在仓库）；包内无 `__pycache__`、`.git`、`.venv`、`tests/_preview`；
- [ ] `README.md` 含功能介绍、安装（插件市场 / 压缩包 / Git 克隆）、配置、指令、常见问题与许可证；
- [ ] `CHANGELOG.md` 只记录功能更新、优化与修复（无需求复述、调研/对比过程、验证计数），整体精简；由合规测试检查；
- [ ] `LICENSE` 存在（MIT）；`requirements.txt` 仅列必要依赖（`aiohttp`；AstrBot 本体已含 `aiohttp` 与 Pillow）；
- [ ] 运行 `ruff check .`、`ruff format --check .`、`tests/test_market_compliance.py --strict` 与全部测试通过。

## 4. 版本升级流程

1. 修改代码与 `CHANGELOG.md`（新版本放在顶部，只写面向用户的变化）；
2. 更新 `metadata.yaml` 的 `version`、`constants.py` 的 `PLUGIN_VERSION`、README / README_EN 徽标；
3. 重新生成压缩包，运行自检与全部测试；
4. 推送 main 与 tag、创建 Release、上传 zip；到 Cloud 页面提交更新。
