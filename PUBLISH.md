# 上架插件市场 · 发布清单

> 本文件面向维护者。完成下面 3 个步骤即可在 [AstrBot Cloud](https://cloud.astrbot.app/publish) 提交插件。

## 0. 发布前必须替换的占位符

| 文件 | 占位符 | 替换为 |
| --- | --- | --- |
| `metadata.yaml` | `author: ChaosCyan` | 你的 GitHub 用户名（市场用 `author/name` 作为 `plugin_id`，**不要含 `/`**） |
| `metadata.yaml` | `repo: https://github.com/ChaosCyan/astrbot_plugin_acgn_query` | 你的真实仓库地址（HTTPS，GitHub） |
| `LICENSE` | `Copyright (c) 2026 ChaosCyan` | 你的署名 |
| `README.md` | 截图路径与仓库链接 | 与你的仓库一致 |

替换后运行自检：

```bash
python tests/test_market_compliance.py --strict
```

`--strict` 会把"仍是占位符"视为失败；发布前应当通过。

## 1. 建仓库并推送

```bash
cd astrbot_plugin_acgn_query
git init
git add .
git commit -m "feat: astrbot_plugin_acgn_query v1.4.10"
git branch -M main
git remote add origin https://github.com/ChaosCyan/astrbot_plugin_acgn_query.git
git push -u origin main
```

> `.gitignore` 已排除 `__pycache__/`、`tests/_preview/`、`.venv/`、`*.zip`，不会把开发产物推上去。

## 2. 打标签（可选但推荐）

市场按 `metadata.yaml` 的 `version` 识别版本，打 tag 便于回溯：

```bash
git tag v1.4.10
git push origin v1.4.10
```

## 3. 在 AstrBot Cloud 提交

1. 打开 <https://cloud.astrbot.app/publish>，注册/登录 AstrBot Cloud 账号；
2. 填写仓库地址 `https://github.com/ChaosCyan/astrbot_plugin_acgn_query`；
3. 系统会读取 `metadata.yaml` 生成市场记录（`plugin_id = author/name`）；
4. 提交后在插件市场即可搜索到「我是冻鳗糕手」。

## 4. 上架前自检项

- [ ] `metadata.yaml` 的 `name` 与压缩包内目录名一致（`astrbot_plugin_acgn_query`）；
- [ ] `version` 为语义化版本且不带 `v` 前缀；
- [ ] `repo` 是真实可访问的 GitHub HTTPS 地址；
- [ ] `author` 不含 `/`，且与仓库所有者一致（市场据此去重）；
- [ ] 压缩包 **< 16MB**（当前约 2.1MB）；
- [ ] 包内无 `__pycache__`、`.git`、`tests/_preview`、`.venv`；
- [ ] `logo.png` 存在（256×256）；
- [ ] `README.md` 含功能介绍、安装、配置、指令、常见问题与许可证；
- [ ] `LICENSE` 存在（MIT）；
- [ ] 依赖只列 `aiohttp`（AstrBot 本体已含 `aiohttp` 与 `pillow`）；
- [ ] 运行 `ruff check .` 与 `ruff format --check .` 通过；
- [ ] 运行全部测试通过（离线 1125 项）。

## 5. 版本升级流程

1. 修改代码与 `CHANGELOG.md`；
2. 更新 `metadata.yaml` 的 `version`；
3. 重新生成压缩包并自检；
4. 推送后到 Cloud 页面点击"更新"，市场会按版本号提示用户升级。
