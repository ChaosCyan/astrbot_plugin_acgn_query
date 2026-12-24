# WebUI 控制台

> 适用于 **v1.4.11** · 需要 **AstrBot ≥4.30** 的插件 Web API / Plugin Page；旧版 AstrBot 仍可用聊天指令 + 原生插件配置页。
> 入口：AstrBot 插件页 →「我是冻鳗糕手」。外观：侧栏 + 四页签、暗色主题、响应式（320/390 宽可用）。

## 四个页签

### ① 总览

- 6 个统计卡：数据源 / 已登录用户 / 书架收藏 / 新番订阅 / 活跃会话 / LLM 工具；运行配置摘要（代理脱敏、超时、缓存、并发、输出形式等）；
- 四数据源状态与能力标签；「测试连通性」并发探测 Bangumi / 萌娘百科 / AniList / trace.moe，显示耗时与消息；
- 扩展功能、已注册工具、会话数；外部链接（萌百/Bangumi/AniList/trace.moe/GitHub）为**可选中 URL + 复制按钮**，令牌申请页给出完整地址；
- 修改配置/手动刷新后会清空旧的连通性测试结果，避免误导。

### ② 配置

- 表单由 `config.schema.json` 动态生成，共 **29 项**（总开关 + `network` / `bangumi` / `moegirl` / `anilist` / `trace_moe` / `subscriptions` / `reply`）；字段说明、默认值、范围见 [CONFIGURATION.md](CONFIGURATION.md)；
- 有未保存修改时显示 dirty 标记；**刷新/切换前若存在 dirty 配置或订阅草稿，会先弹确认**；保存期间所有配置控件与保存/重置按钮禁用，防止“保存中继续编辑又丢失”；
- 保存只等待 `config` 与 `status`，账号/订阅在后台刷新，不再拖住「保存中…」按钮；失败时保留页面内表单值并显示原因；
- secret（如 `bangumi.access_token`）只显示「已配置 / 未设置」，API 不回传明文；留空保存=保持原值，勾选「清除已保存值」才清除；
- 未知键、类型/选项错误返回 400；滑块越界由后端 clamp；保存失败会回滚配置并恢复运行态；
- 保存后热应用（含数据源/工具/订阅调度），无需重载插件；LLM 工具列表若在会话中未即时刷新，可重载插件或重启 AstrBot。

### ③ 订阅（逐会话每日日漫推送）

- 列出全部订阅（含已关闭）：状态开关、时间、上次推送、关联用户、会话标签、`unified_msg_origin`；顶部统计已开启/已关闭/全部/默认时间；全局开关关闭时显示警告；
- 每行可改开关/时间后「保存」，或「移除」整条记录（页内确认）；
- 每张卡的未保存修改以 **draft** 保留：编辑卡 1 后去保存卡 2，卡 1 的草稿不会丢，并显示「● 未保存」；保存/移除成功只清对应 scope 的草稿；点「刷新」若要丢弃草稿会先确认；
- 「添加会话订阅」：填 `unified_msg_origin`（必填，`平台实例id:GroupMessage:群号` / `平台实例id:FriendMessage:用户ID`）+ 时间 + 初始开关。**新增订阅的 `scope` 由 `session` 推导，客户端传入的任意 scope 会被忽略**；`scope` 字段仅用于定位/更新已有记录。这也防止为不存在的平台/任意 UMO 建重复订阅；
- 操作中行按钮与刷新/添加按钮禁用并显示「保存中… / 移除中… / 刷新中…」；请求序号机制保证慢的旧响应不会覆盖新数据；
- 订阅的规范 scope、unique_session 剥离、旧记录迁移与发送失败重试见 [COMMANDS.md](COMMANDS.md#每日日漫新番推送)。

### ④ 用户账号（Bangumi 登录管理）

- **账号页每次加载只做轻量计数**：每账号 1 次 `GET /collections?limit=1` 取远端 `total`（不再翻页）；2 个 1593 条账号从 ~22s 降到 <1s。完整拉取留给「刷新收藏」、绑定、用户 `/书架`、`/我的`、`/统计`；
- 列出公开摘要：昵称、`@username`、UID、用户标识（`平台:发送者ID`）、登录时间、**上次完整拉取**、收藏总数（实时总数 / 失败时显示缓存）；**永不返回或显示 access_token**；
- 标签按真实结果显示：全部成功「Bangumi 实时」、部分失败「部分失败」、全失败/未刷新「缓存」；每行 `sync_error` 给出失败原因；`live` / `failed_count` / `ok_count` 随响应返回；
- 管理员可为任意 AstrBot 用户**绑定/更新** Bangumi 个人令牌：先经 `/v0/me` 校验，成功保存后立即全量拉取；保存失败/清除旧缓存失败会抛可读错误，不假装绑定成功；
- 操作：**刷新收藏**（全量重新拉取并写入缓存）、**退出登录**（删除令牌并清除缓存，远端收藏不受影响；删除失败会报错）、**清除缓存**（只清本地快照）；敏感操作均用页内确认弹窗；
- 关闭绑定表单会清空令牌输入框；提交成功/失败也会清空；错误不回显令牌，日志不记录请求体；
- 全量刷新最多 60 次串行请求（3000 条，含限速），可能需要数十秒；这是宿主 bridge 无取消/超时下的已知限制，可改用后台等待或稍后重试。

## iframe / 无障碍 / 交互细节

- AstrBot 4.30.5 的插件页 iframe sandbox 无 `allow-popups`、无 `allow-modals`：外链不能用 `target=_blank`，因此全部改为 URL 文本 + 复制按钮（`navigator.clipboard` 不可用时回退隐藏 textarea + `document.execCommand("copy")`，实测可用）；确认/删除使用页内 modal，不调用 `window.confirm`；
- 弹窗打开时 `.shell` 设 `inert`，Tab/Shift+Tab 在弹窗内循环；ESC/遮罩关闭；关闭后焦点归还；`pre-line` 保留确认文案换行；
- 配置数字输入与输出形式下拉有 `aria-label`；初始导航 `aria-current="page"`；`prefers-reduced-motion` 下滚动不做平滑动画；隐藏属性不会被 `.badge` 样式覆盖；
- 页面全部 DOM 文本使用 `textContent` / `el()` 构造，无 `innerHTML`/eval；静态资源为外部 `app.js`/`style.css`（无内联脚本）；
- 表单自动收起 timer 在重开/关闭时清理；`beforeunload` 在有未保存配置/订阅草稿时提醒（sandbox 是否展示原生提示由浏览器决定）。

## 后端 Web API（7 条）

由 `context.register_web_api` 注册（旧版无该 API 时静默跳过）；路由前缀为 `/{plugin_name}/`（当前 `astrbot_plugin_acgn_query`）。响应均为业务 JSON，**不含任何令牌**；错误用 AstrBot `error_response`（`status="error"`）。

| 路由 | 方法 | 说明 |
| --- | --- | --- |
| `/{name}/status` | GET | 总览状态（数据源/扩展/工具/网络/会话/链接；代理脱敏） |
| `/{name}/check` | POST | 四数据源并发连通性探测 |
| `/{name}/config` | GET / POST | 读取动态配置（secret 仅 `has_value`）/ 校验并保存；`values` + `clear`（仅 secret）；非法/空载荷需校验，失败 400 |
| `/{name}/accounts` | GET | 用户摘要列表 + `total` / `shelf_total` / `live` / `failed_count` / `ok_count`（轻量远端总数） |
| `/{name}/accounts/action` | POST | `bind`（token）/ `logout` / `clear_shelf` / `sync`；失败映射 400/502 可读错误 |
| `/{name}/subscriptions` | GET | 全部订阅（含关闭）+ `enabled` / `disabled` / `default_time` / `global_enabled` |
| `/{name}/subscriptions/action` | POST | `save`（更新/按 session 新增；scope 服务端推导）/ `delete`（整条移除） |

**鉴权与生命周期**：路由沿用 AstrBot Dashboard 登录鉴权（未额外按 `request.username` 做逐用户授权；本控制台按管理员面板设计，配置/账号管理操作均为管理员级）。`terminate()` 会从 `context.registered_web_apis` 移除本插件路由，并设置 `_terminated` 守卫：即使旧实例仍被宿主路由引用，也返回 503「插件已停用或正在重载」；正常重载由新实例覆盖同名路由。

**已知宿主限制**：AstrBot 4.30.5 的 bridge `apiGet/apiPost` 未暴露 timeout/AbortSignal；全量刷新/绑定等长操作只能禁用按钮与显示进度文案，不能从页面取消。`config.save_config()` 目前同步执行（4.30.5 提供异步接口，后续可优化）。

## 截图

| 总览 | 配置 | 订阅 |
| :---: | :---: | :---: |
| ![总览](screenshots/console-overview.jpg) | ![配置](screenshots/console-config.jpg) | ![订阅](screenshots/console-subscriptions.jpg) |
| **用户账号** | **新增订阅** | **绑定登录** |
| ![账号](screenshots/console-accounts.jpg) | ![新增订阅](screenshots/console-subscription-add.jpg) | ![绑定](screenshots/console-account-bind.jpg) |

更多：`docs/screenshots/` · [指令全表](COMMANDS.md) · [配置参考](CONFIGURATION.md) · [FAQ](FAQ.md) · [返回主页](../README.md)
