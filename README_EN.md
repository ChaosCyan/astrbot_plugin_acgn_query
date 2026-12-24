# ACGN Master · astrbot_plugin_acgn_query

[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.16-00A4FF)](https://astrbot.app)
[![Version](https://img.shields.io/badge/version-1.4.1-FF6FB5)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

An [AstrBot](https://astrbot.app) plugin that answers ACGN questions from **Moegirlpedia** and **Bangumi**
via natural-language LLM tools or Chinese-style commands, rendering bright ACGN-themed image cards — now with a personal Bangumi-synced shelf, AniList discovery, screenshot search, daily digests and mini-games.

> 中文文档见 [README.md](README.md)；本文件是简明的英文说明。

## Preview

| Subject detail card | Moegirlpedia page card |
| :---: | :---: |
| ![subject](docs/screenshots/subject-card.jpg) | ![moegirl](docs/screenshots/moegirl-card.jpg) |

### WebUI console (v1.4.1)

| Overview: sources / extensions / runtime | User accounts: login management (tokens never echoed) |
| :---: | :---: |
| ![Console overview](docs/screenshots/console-overview.jpg) | ![Account management](docs/screenshots/console-accounts.jpg) |
| **Config: all 29 fields editable, hot-applied on save** | **Admin binding / updating a Bangumi login** |
| ![Console config](docs/screenshots/console-config.jpg) | ![Bind login form](docs/screenshots/console-account-bind.jpg) |


## Features

- **Four data sources**: Moegirlpedia (MediaWiki API), Bangumi (v0 API), **AniList** (public GraphQL) and **trace.moe** (screenshot search) — all usable without API keys.
- **Personal ACGN shelf + Bangumi sync**: sign in with your own Bangumi personal access token (DM only); `/冻鳗 想看/在看/看过/搁置/抛弃`, `/冻鳗 评分`, `/冻鳗 短评`, `/冻鳗 进度`, `/冻鳗 书架`, `/冻鳗 统计`; two-way sync with `/冻鳗 同步`. Multiple AstrBot users each keep separate tokens/shelves.
- **Discovery**: `/冻鳗 对比` (Bangumi × AniList scores), `/冻鳗 本季` (AniList seasonal chart), `/冻鳗 推荐` (AniList recommendations), `/冻鳗 随机` (random pick from Bangumi top pool).
- **Screenshot search**: `/冻鳗 以图搜番` with a screenshot in the same message (trace.moe; free quota ≈100/24h per IP).
- **Daily digest**: `/冻鳗 订阅 HH:MM` pushes today's Bangumi airing + your watching list via `context.send_message` (not supported on `qq_official`).
- **Guess-the-anime quiz**: `/冻鳗 猜番` → cover + 4 options; answer with `/冻鳗 猜 A-D`, use `提示 / 跳过 / 结束`.
- **Provider registry**: unified capability/status registry for all four sources + separate `anilist`, `trace_moe`, `subscriptions` config groups.
- **Bangumi category shortcuts**: `/冻鳗 动画 <kw>` (anime), `/冻鳗 书籍 <kw>` (books), `/冻鳗 游戏 <kw>` (games),
  `/冻鳗 音乐 <kw>` (music), `/冻鳗 三次元 <kw>` (live-action) search within each Bangumi category; `--sort` / `--limit` still work.
- **Natural language**: 9 LLM function tools; ask "Who is Misaka Mikoto?" / "Steins;Gate rating and cast?"
  and the model queries real data before answering.
- **Commands**: `/冻鳗` (alias `/acgn`) with search, candidate selection, subject details, episodes,
  characters, related works, daily calendar, person profiles, and person/character works.
- **Image cards**: 5 dedicated HTML templates — subject detail, Moegirlpedia article, candidate options,
  list card, quiz card — with covers/images, grades, tags, episodes, cast, **staff credits**, and more. Moegirlpedia cards also show infobox facts and data-panel fields (name, colors, height, age, voice actor, abilities, school, …).
- **Works lists**: `/冻鳗 作品 <personID> [N]` for a person's works (with staff roles such as 补间动画/OP・ED 分镜);
  `/冻鳗 作品 角色 <characterID> [N]` for a character's appearances (主角/配角). The `bangumi_person` LLM tool includes top 12 works.
- **Facts in text & LLM**: Moegirlpedia text replies and the `moegirl_article` tool now include `【基本信息】` and data-panel fields
  (name, voice actor, moe traits, abilities, school, …) — not only the image card.
- **Candidate flow**: multiple matches show a numbered list; pick with `/冻鳗 选择 N`. Candidate lists and the current
  selection are persisted in `context.storage`, so they survive reloads/restarts within the TTL.
- **Proxy support**: `http://`, `https://`, `socks5h://`, `socks4a://` (SOCKS needs `aiohttp-socks`).
- **Resilience**: TTL cache, concurrency limit, per-host request throttling (0.35s), HTTP 429 backoff
  (`Retry-After` or exponential, up to 2 retries), gateway retry, fallback API base,
  automatic title fallback (full/half-width brackets, base title) and candidate suggestions.
- **Per-session preferences**: `/冻鳗 偏好 [图片卡片|自动|纯文本|默认]` persists the output format via
  AstrBot `context.storage`.
- **WebUI console**: a full plugin-page console — **all 29 config fields editable online with hot-apply**, **multi-user Bangumi login management** (bind/update, logout, clear shelf, sync; tokens are never returned), four-source overview, extension stats and a 4-source connectivity test; redesigned glass UI with dark theme and responsive layout.
- **i18n**: English metadata/config text and English help/status replies; Chinese by default.

## Installation

1. AstrBot Dashboard → **Plugins → Plugin Market**, search **我是冻鳗糕手** / `acgn` and install, or
2. Download the zip from Releases → **Plugins → Install plugin → Upload zip**.

Dependencies: `aiohttp` (bundled with AstrBot). `Pillow` is used for image compression when available.
For SOCKS proxies install `aiohttp-socks` separately.

## Quick start

```
/冻鳗 番组 命运石之门          # search Bangumi; multiple hits → candidate card
/冻鳗 选择 1                  # pick candidate 1
/冻鳗 剧集                    # reuse the selection → episode list card
/acgn search 御坂美琴          # English aliases work too
/acgn guide                   # English guide when the session locale is en-US
```

Natural language: "命运石之门评分多少？" "Who voices Okabe?" "今天有什么新番？"

## Where each site shines

| Question | Source |
| --- | --- |
| Character lore, plot, settings, memes, quotes | Moegirlpedia |
| Ratings, rankings, episode count/titles, air dates, cast (CV), staff, related works, calendar | Bangumi |

Every tool description requires the model to query before answering and never fabricate.

## Image cards

- HTML templates under `templates/`; rendered with `Star.html_render(...)`; requires AstrBot T2I **remote**
  strategy (HTML templates are not supported by local/Pillow). Falls back to plain text automatically.
- Images are downloaded by the plugin through its proxy, resized and embedded as base64, so the renderer
  does not need network access.
- Viewport is pinned (`<meta name="viewport" content="width=820">` + `viewport_width`/`viewport_height`/`full_page`)
  so the screenshot fits the card; templates also centre the card when old renderers ignore options.

## Configuration highlights

| Group | Keys |
| --- | --- |
| `network` | `proxy`, `timeout`, `user_agent`, `bangumi_api_base`, `bangumi_fallback_api_base`, `moegirl_api_base`, `moegirl_fallback_api_base` |
| `bangumi` | `enable`, `access_token`, `search_limit`, `summary_max_chars`, `retry_times` |
| `moegirl` | `enable`, `search_limit`, `extract_max_chars` (anonymous public APIs only, no login) |
| `anilist` | `enable` (public GraphQL, no key) |
| `trace_moe` | `enable` (anonymous quota ≈100/24h per IP) |
| `subscriptions` | `enable`, `default_time` (HH:MM server-local; per-session override via `/冻鳗 订阅 HH:MM`) |
| `reply` | `render_mode` (图片卡片/自动/纯文本), `card_quality`, `card_show_cover`, `search_option_limit`, `search_cover_limit`, `session_ttl`, `show_source_link`, `cache_ttl`, `max_concurrent` |

Full table with defaults and hints: see the Chinese [README.md](README.md#配置) or the WebUI config form.

## Commands

| Command | Purpose |
| --- | --- |
| `/冻鳗 搜索 <kw>` | Search Moegirlpedia + Bangumi |
| `/冻鳗 萌娘 <kw>` | Search Moegirlpedia |
| `/冻鳗 番组 <kw> [--类型 动画] [--排序 热度]` | Search Bangumi |
| `/冻鳗 动画 <kw>` / `/冻鳗 书籍 <kw>` / `/冻鳗 游戏 <kw>` / `/冻鳗 音乐 <kw>` / `/冻鳗 三次元 <kw>` | Bangumi category-only search (anime / books / games / music / live-action) |
| `/冻鳗 选择 <N>` / `/冻鳗 列表` | Choose / re-show candidates |
| `/冻鳗 条目 [ID\|name]` | Bangumi subject details |
| `/冻鳗 剧集 [ID\|name] [N]` | Episodes |
| `/冻鳗 角色 [ID\|name]` | Characters & CV |
| `/冻鳗 相关 [ID\|name]` | Related works |
| `/冻鳗 放送 [星期]` | Daily air schedule |
| `/冻鳗 人物 <id>` / `/冻鳗 人物 角色 <id>` | Bangumi person / character profile |
| `/冻鳗 作品 <personID> [N]` / `/冻鳗 作品 角色 <characterID> [N]` | Person's works / character's appearances (default 20, max 50) |
| `/冻鳗 萌百 [title] [--章节 名称] [--简介]` | Moegirlpedia article (includes infobox/data-panel facts) |
| `/冻鳗 状态` | Runtime status |
| `/冻鳗 偏好 [mode]` | Per-session output format (persisted via `context.storage`) |
| `/冻鳗 重载` | Reload config (admin) |
| `/冻鳗 对比 [ID\|name]` | Bangumi × AniList score comparison |
| `/冻鳗 本季 [N]` / `/冻鳗 推荐 [ID\|name]` / `/冻鳗 随机 [type] [--year YYYY]` | Seasonal chart / recommendations / random pick |
| `/冻鳗 以图搜番` | Screenshot search via trace.moe (attach image in the same message) |
| `/冻鳗 猜番` / `/冻鳗 猜 A-D` / `猜 提示\|跳过\|结束` | Guess-the-anime quiz |
| `/冻鳗 登录` / `/冻鳗 账号` / `/冻鳗 登出` | Bangumi token login (DM only) / status / logout |
| `/冻鳗 想看\|在看\|看过\|搁置\|抛弃 [ID\|name]` | Add to shelf with status |
| `/冻鳗 评分 …` / `/冻鳗 短评 …` / `/冻鳗 进度 …` | Rate / comment / episode progress (syncs to Bangumi) |
| `/冻鳗 书架 [status]` / `/冻鳗 统计` / `/冻鳗 同步` | Shelf list / stats / two-way sync |
| `/冻鳗 订阅 [HH:MM\|关闭]` | Daily digest subscription |
| `/冻鳗 指南` | Guide (aliases 用法 / 说明书 / `guide`) |

## Personal shelf & Bangumi account

1. Log in at [bgm.tv](https://bgm.tv), create a personal token at the official [access-token page](https://next.bgm.tv/demo/access-token).
2. **In a private chat with the bot**, send `/冻鳗 登录 <token>`. Group-chat tokens are rejected and never stored; never paste tokens into groups or issues.
3. The plugin validates the token with `GET /v0/me`, stores `access_token / username / nickname / uid` per AstrBot user (platform + sender id), and pulls your Bangumi collections into the local shelf.
4. Local shelf edits push immediately to Bangumi; `/冻鳗 同步` pulls remote updates first, then pushes local dirty entries (local wins on conflict). Remote collection deletions are only mirrored when the remote list is complete (up to 500 entries are fetched; above that deletion detection is skipped). Progress for anime/live-action is pushed through Bangumi's episode-collection API; books use `ep_status`. Bangumi v0 has no uncollect endpoint, so removal is done on the website then `/冻鳗 同步`.
5. Tokens are stored only in plugin `context.storage`; they are never logged, shown by `/冻鳗 账号`, or returned by the dashboard (only aggregate counts are shown).

> Daily digests rely on a background loop that starts only in a real AstrBot host with `cron_manager`; proactive messages use `context.send_message` (not supported by `qq_official`). Time is server-local; missed deliveries are caught up after restart.

## WebUI console

AstrBot's plugin page hosts a three-tab console (`views/dashboard/`): **Overview**, **Config**, **User accounts**.

- **Overview**: six stat cards, four data sources with capability chips and inline probe results, extension features, runtime config summary, session info and the 9 LLM tools.
- **Config**: the form is generated dynamically from `config.schema.json` and covers **all 29 fields** (master switch + `network` / `bangumi` / `moegirl` / `anilist` / `trace_moe` / `subscriptions` / `reply`). Bool → switch, int → slider + number, options → select with subtitles, secret → password + configured state. Unsaved changes are highlighted; reset restores loaded values; save validates server-side (types, options, clamps), applies immediately and rolls back on failure. The secret `bangumi.access_token` is never echoed: leave blank to keep it, type a new value to replace, or tick "clear saved value" to clear it.
- **User accounts**: lists every signed-in AstrBot user with nickname / @username / UID / user key (`platform:sender_id`) / login time / last sync / shelf & dirty counts — never the access token. Admins can bind or update a user's Bangumi personal token (validated via `/v0/me` and synced immediately), trigger a sync, log the user out (keeps local shelf) or clear the local shelf (does not touch Bangumi's website). Token inputs are cleared after submit and never appear in responses or logs.
- **Routes**: `/{plugin}/status` (GET), `/check` (POST), `/config` (GET/POST), `/accounts` (GET), `/accounts/action` (POST: `bind` / `logout` / `clear_shelf` / `sync`). All are behind AstrBot Dashboard authentication; older AstrBot without plugin web APIs skips registration silently.

## LLM tools

`moegirl_search`, `moegirl_article` (includes infobox facts), `bangumi_search`, `bangumi_subject`,
`bangumi_episodes`, `bangumi_characters`, `bangumi_related`, `bangumi_calendar`,
`bangumi_person` (includes top works)

## Troubleshooting

- **Bangumi timeout** → set `proxy` (Docker: `http://172.18.0.1:7890`) and raise `timeout` to 20–30.
- **Bangumi 500/502** → proxy node gateway issue; plugin retries (429/5xx) and supports a fallback API base.
  Switch Clash node or retry later if it persists.
- **Moegirlpedia search is prefix-only** → anonymous API limitation (`opensearch`). Use the beginning of the title.
- **Cards not sent / only text** → AstrBot T2I must use the remote strategy; or set `render_mode` to 自动 / 纯文本.
- **Cards have large blank margins** → make sure the latest `templates/` are installed (viewport meta + centring).
- **Missing `aiohttp_socks`** → `pip install aiohttp-socks` or use an HTTP proxy.
- **HTTP 429** → the HTTP layer throttles per host and retries with backoff (warning in logs); try again later if it persists.
- **Moegirlpedia infobox fields missing** → only `.moe-infobox` (including legacy `table.moe-infobox`) and `.acml-dataPanel` are parsed;
  unusual templates fall back to plain excerpt without affecting the query.
- **Login token invalid / expired** → create a fresh token at https://next.bgm.tv/demo/access-token and send it in DM again.
- **WebUI config / account management** → open the plugin page console. Only AstrBot 4.30+ supports plugin web APIs; older hosts fall back to chat commands + AstrBot's native plugin config page. Secrets are write-only in the console; blank means keep.
- **Token field shows blank in WebUI** → intended: secrets are never echoed. It shows 已配置/未设置; tick “清除已保存值” to clear, or type a new token to replace.
- **Daily digest not received** → check `/冻鳗 订阅 HH:MM` (server-local time), Platform support for proactive messages (`qq_official` is unsupported), and the `[冻鳗] 发送每日简报失败` log.
- **trace.moe no match / quota** → use a clear cropped screenshot in the same message; free anonymous quota ≈100/24h per IP; no match also happens for non-anime images.
- **AniList comparison unmatched** → AniList search is weak for Chinese titles; try the original/romaji title or specify a Bangumi ID.

## Development & tests

```bash
python -m venv .venv && . .venv/bin/activate
pip install aiohttp pydantic jsonschema jinja2 pyyaml Pillow ruff
python tests/test_core.py
python tests/test_cards.py
python tests/test_routing.py
python tests/test_selection.py
python tests/test_tools_contract.py
python tests/test_plugin_smoke.py
python tests/test_v14_features.py
python tests/test_webui_console.py
python tests/test_market_compliance.py
python tests/verify_live.py --proxy http://127.0.0.1:7890

# CI-only checks
python tests/test_dashboard_e2e.py   # Playwright console E2E: overview/config/accounts/errors (83 checks)
python tests/test_real_host.py       # real AstrBot 4.30.5 host smoke (44 commands, 9 tools)
```

Current offline suite: **911 checks**; plus 35 live checks, 83 dashboard browser checks and 55 real-host checks.
See [CONTRIBUTING.md](CONTRIBUTING.md) for architecture and contribution guidelines.

- The plugin follows the [AstrBot plugin docs](https://docs.astrbot.app/dev/star/plugin-new.html) and
  [plugin market spec](https://docs.astrbot.app/dev/plugin-market/2026-11-25.html).
- `config.schema.json` is the new schema file; `_conf_schema.json` is kept identical for older AstrBot.
- Code is checked/formatted with `ruff check .` and `ruff format --check .`.

## Credits & license

- Card rendering approach inspired by [astrbot_plugin_bilibili](https://github.com/Soulter/astrbot_plugin_bilibili)
  (idea only, no code copied).
- Data from [Moegirlpedia](https://zh.moegirl.org.cn/), [Bangumi](https://bgm.tv/), [AniList](https://anilist.co/) and [trace.moe](https://trace.moe/); follow their terms and rate limits.
- MIT License — see [LICENSE](LICENSE). Changelog: [CHANGELOG.md](CHANGELOG.md).
