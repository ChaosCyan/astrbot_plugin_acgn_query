# 配置参考

> 适用于 **v1.4.14**。配置文件：[config.schema.json](../config.schema.json)；AstrBot 4.30.5 读取的 [_conf_schema.json](../_conf_schema.json) 与其保持逐字节一致。
> 共 **29 项**（含总开关）：在 AstrBot 面板 → 插件 → 我是冻鳗糕手 → 配置，或 WebUI 控制台「配置」页编辑；**保存后热生效**（重建客户端/工具/摘要）。

## 说明与约定

- 敏感字段（`bangumi.access_token` 等 secret）**只写不回显**：读取 API 只给 `has_value`；留空保存 = 保持原值，勾选「清除已保存值」（`clear`）才删除。
- 整数滑块超出范围会被后端 clamp 到 min/max；未知配置键、类型错误、非法选项会返回 400 错误。
- 总开关 `enable=false`：停用全部数据源、Bangumi 收藏/订阅推送、LLM 工具注册；`/冻鳗 指南`、`状态`、`偏好`、`重载` 等本地管理指令仍可用。
- 修改 `network.proxy` / `timeout` / `user_agent` 后，已创建的 aiohttp 会话也会立即按新值请求（请求级 timeout / User-Agent），无需重载。
- 订阅推送时间使用**服务器本地时间**（不是 AstrBot 全局 timezone），请按宿主机时区设置。
- 主地址 5xx 时自动重试并切换 `*_fallback_api_base`；**429 只由 HTTP 层按 `Retry-After` 重试一次链路（最多 2 次重试），不再与 Bangumi 层叠加放大**。

## 总开关

| 配置项 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `enable` | bool | `True` | 总开关：关闭后停用全部数据源查询、Bangumi 收藏/订阅推送，也不向 LLM 注册工具；/冻鳗 指南、状态、偏好、重载等本地指令仍可用。 |

## 网络 Network（`network`，7 项）

Bangumi 在部分网络环境下需要代理；萌娘百科一般可直连。

| 配置项 | 类型 / 范围 | 默认 | 说明 |
| --- | --- | --- | --- |
| `network.proxy` | string | 空 | 代理地址：留空表示直连。支持 http:// 与 socks5h://（需已安装 aiohttp-socks）。Docker 部署时填宿主机网关，例如 http://172.18.0.1:7890。 |
| `network.timeout` | int（5–60（步长 1）） | `15` | 请求超时（秒）：单次 HTTP 请求的最大等待时间。代理较慢时可调大。 |
| `network.user_agent` | string | `AstrBot-ACGN-Query/1.0 (AstrBot plugin; +https://github.com/AstrBotDevs/AstrBot)` | User-Agent：部分站点（如萌娘百科）要求可识别的 UA。建议保留默认值或改成你自己的联系方式。 |
| `network.bangumi_api_base` | string | `https://api.bgm.tv` | Bangumi API 地址：直连不通时可改为自建反代地址（不要以 / 结尾）。 |
| `network.bangumi_fallback_api_base` | string | 空 | Bangumi 备用 API 地址：主地址返回 5xx（网关故障）时自动改用该地址重试。可填自建反代或镜像，例如 https://api.bgm.example.com。留空则不启用。 |
| `network.moegirl_api_base` | string | `https://zh.moegirl.org.cn` | 萌娘百科 API 地址：直连不通时可改为镜像站或自建反代地址（不要以 / 结尾）。 |
| `network.moegirl_fallback_api_base` | string | `https://mzh.moegirl.org.cn` | 萌娘百科备用 API 地址：主地址请求失败时自动改用该地址重试。 |

## Bangumi（`bangumi`，5 项）

| 配置项 | 类型 / 范围 | 默认 | 说明 |
| --- | --- | --- | --- |
| `bangumi.enable` | bool | true | 启用 Bangumi 查询 |
| `bangumi.access_token` | string | 空 | Bangumi Access Token（可选） **secret，只写不回显**：留空即可：搜索与公开条目接口无需鉴权。填写后可用于需要登录的接口，并提高限流阈值。 |
| `bangumi.search_limit` | int（1–20（步长 1）） | `5` | 搜索结果条数：单次搜索返回给 LLM/用户的条目数量。 |
| `bangumi.summary_max_chars` | int（80–2000（步长 20）） | `300` | 简介截断长度（字符）：Bangumi 简介可能非常长，超过该长度会被截断并标注。 |
| `bangumi.retry_times` | int（0–5（步长 1）） | `2` | 网关错误重试次数：网关错误重试次数：Bangumi 返回 500/502/503/504 时的重试次数（指数退避，最多还会切换备用 API 地址）。429 由 HTTP 层按 Retry-After 单独重试，不在此层叠加。 |

## 萌娘百科 Moegirlpedia（`moegirl`，3 项）

萌娘百科使用匿名公开只读接口查询，无需登录、不保存任何账号凭证。搜索为标题前缀匹配（如「御坂」可命中「御坂美琴」）；正文与配图接口匿名完全可用。

| 配置项 | 类型 / 范围 | 默认 | 说明 |
| --- | --- | --- | --- |
| `moegirl.enable` | bool | true | 启用萌娘百科查询 |
| `moegirl.search_limit` | int（1–20（步长 1）） | `5` | 搜索结果条数 |
| `moegirl.extract_max_chars` | int（200–8000（步长 100）） | `1200` | 正文截断长度（字符）：萌娘百科条目正文往往很长，默认只取前 1200 字符并标注截断。 |

## AniList（`anilist`，1 项）

AniList 公开 GraphQL 无需密钥；用于多站评分对比、本季新番与相似推荐。

| 配置项 | 类型 / 范围 | 默认 | 说明 |
| --- | --- | --- | --- |
| `anilist.enable` | bool | true | 启用 AniList：关闭后 /冻鳗 对比、本季、推荐 会提示已关闭，不影响 Bangumi/萌百查询。 |

## trace.moe（`trace_moe`，1 项）

上传动画截图识别作品/集数/时间点；匿名免费配额约 100 次/24 小时，无需密钥。

| 配置项 | 类型 / 范围 | 默认 | 说明 |
| --- | --- | --- | --- |
| `trace_moe.enable` | bool | true | 启用 trace.moe 以图搜番 |

## 订阅与每日简报 Subscriptions（`subscriptions`，2 项）

通过 /冻鳗 订阅 HH:MM 开启；后台会定时用 AstrBot 主动消息推送今日放送与个人追番。

| 配置项 | 类型 / 范围 | 默认 | 说明 |
| --- | --- | --- | --- |
| `subscriptions.enable` | bool | true | 启用订阅/每日简报 |
| `subscriptions.default_time` | string | `08:30` | 默认推送时间：24 小时制 HH:MM，按服务器本地时间；可用 /冻鳗 订阅 HH:MM 按会话覆盖。 |

## 回复与卡片 Reply（`reply`，9 项）

| 配置项 | 类型 / 范围 | 默认 | 说明 |
| --- | --- | --- | --- |
| `reply.render_mode` | string 选项：图片卡片 / 自动 / 纯文本 | `图片卡片` | 输出形式：图片卡片：指令查询渲染成专用图文卡片（推荐，需要 AstrBot 的 T2I 使用 remote 自建服务策略，local/Pillow 策略不支持 HTML 模板）；自动：先尝试卡片，失败则发文本；纯文本：只发文字。 |
| `reply.card_quality` | int（40–100（步长 2）） | `92` | 卡片画质：JPEG 质量，越高越清晰、体积越大。默认 92。 |
| `reply.card_show_cover` | bool | true | 卡片显示配图：在卡片中显示作品封面 / 条目配图（由插件经代理下载后内嵌，不依赖渲染服务的网络）。关闭可显著减小体积。 |
| `reply.search_option_limit` | int（1–20（步长 1）） | `10` | 候选清单最多显示条数：搜索命中多个条目时，列出的编号清单最多显示多少条；用户用 /冻鳗 选择 <序号> 选择。 |
| `reply.search_cover_limit` | int（0–20（步长 1）） | `10` | 候选封面图张数：候选卡片中附带缩略图的数量，默认 10（与默认候选清单条数一致）；设为 0 关闭（省流量）。建议不小于「候选清单最多显示条数」，否则后面的候选会显示空白占位。旧版默认 4 的配置升级时会自动迁移为 10（仅一次，之后可手动调小）。缩略图同样走插件代理下载。 |
| `reply.session_ttl` | int（60–7200（步长 60）） | `900` | 候选/选择状态保留时间（秒）：用户搜索并选择条目后，这段时间内可以直接用 /冻鳗 剧集 等指令复用该条目；过期后需要重新搜索。 |
| `reply.show_source_link` | bool | true | 附带来源链接：在文本结果末尾、以及卡片底部显示萌娘百科/Bangumi 页面链接。 |
| `reply.cache_ttl` | int（0–3600（步长 60）） | `600` | 缓存时间（秒）：相同查询在该时间内直接返回缓存，设为 0 关闭缓存。 |
| `reply.max_concurrent` | int（1–16（步长 1）） | `4` | 最大并发请求数：限制同时进行的 HTTP 请求数量，避免触发站点限流。 |

## 相关文档

- [完整指令表](COMMANDS.md) · [WebUI 控制台](WEBUI.md) · [常见问题](FAQ.md) · [项目主页](../README.md)
