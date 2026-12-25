# 发布与上架清单（维护者）

> **当前状态（2026-12-25）**：GitHub Releases 已发布至 **v1.4.13**；**尚未向 AstrBot Cloud 提交上架**——在官方插件市场搜索「我是冻鳗糕手」/`acgn` 暂无记录，因此 README 当前把压缩包 / Git 克隆列为安装方式。下方第 2 节用于首次提交或后续更新市场记录。

## 0. 当前信息核对

| 项 | 当前值 |
| --- | --- |
| `plugin_id`（`author/name`） | `ChaosCyan/astrbot_plugin_acgn_query`（发布后保持稳定） |
| `author` / `repo` | `ChaosCyan` / <https://github.com/ChaosCyan/astrbot_plugin_acgn_query> |
| 元数据版本 | `v1.4.13`（`metadata.yaml`、`constants.py`、README 徽标、i18n、CHANGELOG 同步） |
| 分类 / 平台 / 版本 | `utility`、11 个官方 `support_platforms` key、`astrbot_version: ">=4.16,<5"` |
| 市场简介 | `short_desc` 48 字（卡片一句话）；`desc` 86 字（详情页）；版本历史只放 `CHANGELOG.md` |
| 标签 | `ACGN`、`二次元`、`番剧`、`Bangumi`、`萌娘百科`、`以图搜番`、`猜番`（≤ 8） |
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

然后创建 GitHub Release 并上传 `astrbot_plugin_acgn_query.zip`。压缩包由插件根目录打包，排除 `.git`、`__pycache__`、`.ruff_cache`、`.venv`、`tests/_preview`、`*.pyc` 与 `*.zip`；包内顶层目录名必须为 `astrbot_plugin_acgn_query`。

## 2. 提交 / 更新 AstrBot Cloud 市场

1. 打开 <https://cloud.astrbot.app/publish>，注册 / 登录 AstrBot Cloud 账号；
2. 填写仓库地址 `https://github.com/ChaosCyan/astrbot_plugin_acgn_query`；
3. 系统读取 `metadata.yaml` 生成市场记录（`plugin_id = author/name`，`category`、`tags`、`short_desc`、`desc`、`views` 亦来自该文件）；
4. 提交审核；通过后在插件市场可搜索「我是冻鳗糕手」或相关关键词。后续更新只需推送新版本并按 Cloud 页面提示更新市场记录。

> 市场记录中的 `author`、`name`、`repo` 必须与 `metadata.yaml` 一致，发布后不要更改；`version` 使用不带 `v` 前缀的语义化版本。

## 3. 上架前自检项

- [ ] `metadata.yaml` 的 `name` 与压缩包内目录名一致（`astrbot_plugin_acgn_query`）；
- [ ] `version` 为语义化版本且不带 `v` 前缀，并在 `constants.py`、CHANGELOG、README 徽标、i18n 同步；
- [ ] `repo` 是真实可访问的 GitHub HTTPS 地址；
- [ ] `author` 不含 `/`，且与仓库所有者一致（市场据此去重）；
- [ ] **简介保持精简**：`short_desc` ≤ 50 字、`desc` 30–120 字、纯文本单段、不含版本历史 / 更新日志 / 反引号；`i18n.en-US` 同步简洁版本；
- [ ] `tags` ≤ 8 个、无重复；`category: utility`；`support_platforms` 均为官方 key；
- [ ] `logo.png` 存在（256×256）；`views` 指向存在的视图文件；
- [ ] 压缩包 **< 16MB**（当前约 2.2MB）；包内无 `__pycache__`、`.git`、`.venv`、`tests/_preview`；
- [ ] `README.md` 含功能介绍、安装、配置、指令、常见问题与许可证；安装说明与当前市场上架状态一致（已上架前不要写“市场搜索即可安装”）；
- [ ] `LICENSE` 存在（MIT）；`requirements.txt` 仅列必要依赖（`aiohttp`；AstrBot 本体已含 `aiohttp` 与 Pillow）；
- [ ] 运行 `ruff check .`、`ruff format --check .`、`tests/test_market_compliance.py --strict` 与全部测试通过；
  - 当前基线：离线 **1296** 项（含市场合规 **84** 项）、Dashboard E2E **168** 项、真实 AstrBot 4.30.5 宿主 **71** 项。

## 4. 版本升级流程

1. 修改代码与 `CHANGELOG.md`（新版本放在顶部）；
2. 更新 `metadata.yaml` 的 `version`、`constants.py` 的 `PLUGIN_VERSION`、i18n、README 徽标与测试计数；
3. 重新生成压缩包并运行自检与全部测试；
4. 推送 main 与 tag、创建 Release、上传 zip；到 Cloud 页面提交更新，市场按版本号提示用户升级。

## 5. 本次（v1.4.13）对比市场头部插件的调整

- 对照 AstrBot Cloud 当前 Top 150 下载 / Top 120 星标插件（`/api/v1/market/plugins` 快照）：头部 `desc` 中位数约 **56 字**（P90 约 145–191 字），此前本插件 `desc` 为 **1312 字**且混入 v1.4.7–v1.4.12 更新日志 → 已精简为 **86 字**、`short_desc` **48 字**，版本历史仅保留在 `CHANGELOG.md`；
- 头部大多 `tags` 为 0–4 个（少数 8–22），此前本插件为 10 个且中英重复 → 已精简为 7 个；
- 头部 `support_platforms` 多数省略或只列已测试平台；本插件保留 11 个官方 key（均为已声明且文档注明主动推送限制的平台）；
- `category: utility` 与新版 plugin-new 推荐分类及同类百科/查询插件（如梗百科）一致；`astrbot_version` 与 `>=4.16` 兼容声明保持一致；
- 检查发现 README 此前写“插件市场（推荐）搜索安装”，但官方市场当前并无本插件记录 → 已改为压缩包 / Git 优先，并明确标注“尚未上架”；
- README 增加 128×128 Logo 展示；GitHub 仓库描述与 topics 同步为当前能力范围。
