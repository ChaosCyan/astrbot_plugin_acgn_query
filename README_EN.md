# ACGN Master · astrbot_plugin_acgn_query

[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.16-00A4FF)](https://astrbot.app)
[![Version](https://img.shields.io/badge/version-1.4.6-FF6FB5)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

An [AstrBot](https://astrbot.app) plugin that answers ACGN questions from **Moegirlpedia** and **Bangumi**
via natural-language LLM tools or Chinese-style commands, rendering bright ACGN-themed image cards — now with a personal Bangumi-synced shelf, AniList discovery, screenshot search, daily digests and mini-games.

> 中文文档见 [README.md](README.md)；本文件是简明的英文说明。

## Preview

| Subject detail card | Moegirlpedia page card |
| :---: | :---: |
| ![subject](docs/screenshots/subject-card.jpg) | ![moegirl](docs/screenshots/moegirl-card.jpg) |

### WebUI console (v1.4.1+)

| Overview: sources / extensions / runtime | Subscriptions: per-session switch & push time |
| :---: | :---: |
| ![Console overview](docs/screenshots/console-overview.jpg) | ![Per-session subscription management](docs/screenshots/console-subscriptions.jpg) |
| **Config: all 29 fields editable, hot-applied on save** | **User accounts: login management (tokens never echoed)** |
| ![Console config](docs/screenshots/console-config.jpg) | ![Account management](docs/screenshots/console-accounts.jpg) |
| **Add a session subscription: unified_msg_origin + time + initial switch** | **Admin binding / updating a Bangumi login** |
| ![Add session subscription](docs/screenshots/console-subscription-add.jpg) | ![Bind login form](docs/screenshots/console-account-bind.jpg) |

| **Bangumi profile card (`/冻鳗 我的` / `/冻鳗 统计` — real 1593-collection profile, 12 top / 10 recent)** |
| :---: |
| ![Bangumi profile card](docs/screenshots/profile-card.jpg) |


## Features

- **Four data sources**: Moegirlpedia (MediaWiki API), Bangumi (v0 API), **AniList** (public GraphQL) and **trace.moe** (screenshot search) — all usable without API keys.
- **Personal ACGN collections (remote-first)**: sign in with your own Bangumi personal access token (DM only); `/冻鳗 想看/在看/看过/搁置/抛弃`, `/冻鳗 评分`, `/冻鳗 短评`, `/冻鳗 进度` **write directly to Bangumi** (read-before-write keeps existing fields); `/冻鳗 书架`, `/冻鳗 我的`, `/冻鳗 统计` **fetch fresh from Bangumi first** on every call; two-way sync and local dirty state were removed in v1.4.5. Multiple AstrBot users each keep separate accounts/caches.
- **Bangumi profile card**: `/冻鳗 我的` (aliases `资料`/`个人`/`名片`/`profile`/`me`) and `/冻鳗 统计` fetch `/v0/me` + all collections live (up to **3000** entries) and render avatar, nickname, sign, join date, totals/ratings/average/episodes, status & type distribution, top tags, **12 top-rated covers** and **10 recent updates**; text fallback included.
- **Discovery**: `/冻鳗 对比` (Bangumi × AniList scores), `/冻鳗 本季` (AniList seasonal chart), `/冻鳗 推荐` (AniList recommendations), `/冻鳗 随机` (random pick from Bangumi top pool).
- **Screenshot search**: `/冻鳗 以图搜番` with a screenshot in the same message **or quoted/replied image message** (reads the quoted image from AstrBot's `Reply.chain`, nested quotes supported; a native image in the current message takes priority) via trace.moe; free quota ≈100/24h per IP.
- **Per-session daily Japanese-anime push**: each chat independently configures switch & time via `/冻鳗 订阅 ...` or the **WebUI Subscriptions tab**; at the scheduled time the bot sends **today's Japanese anime only** (filtered) as **one image** (covers + titles, up to 24; no personal shelf data); `/冻鳗 今日新番` triggers it manually right now. `context.send_message` is required (not supported on `qq_official`).
- **Guess-the-anime quiz**: `/冻鳗 猜番` → cover + 4 options; answer with `/冻鳗 猜 A-D` **or no-space `/冻鳗 猜A-D` (also lowercase `猜a-d`, `猜番A-D`)**; use `提示 / 跳过 / 结束`.
- **Provider registry**: unified capability/status registry for all four sources + separate `anilist`, `trace_moe`, `subscriptions` config groups.
- **Bangumi category shortcuts**: `/冻鳗 动画 <kw>` (anime), `/冻鳗 书籍 <kw>` (books), `/冻鳗 游戏 <kw>` (games),
  `/冻鳗 音乐 <kw>` (music), `/冻鳗 三次元 <kw>` (live-action) search within each Bangumi category; `--sort` / `--limit` still work.
- **Natural language**: 9 LLM function tools; ask "Who is Misaka Mikoto?" / "Steins;Gate rating and cast?"
  and the model queries real data before answering.
- **Commands**: `/冻鳗` (alias `/acgn`) with search, candidate selection, subject details, episodes,
  characters, related works, daily calendar, person profiles, and person/character works.
- **Image cards**: **7** dedicated HTML templates — subject detail, Moegirlpedia article, candidate options, list card, quiz card, today's-Japanese-anime grid and the **Bangumi profile card** — with covers/images, grades, tags, episodes, cast, **staff credits**, and more. Moegirlpedia cards also show infobox facts and data-panel fields (name, colors, height, age, voice actor, abilities, school, …).
- **Works lists**: `/冻鳗 作品 <personID> [N]` for a person's works (with staff roles such as 补间动画/OP・ED 分镜);
  `/冻鳗 作品 角色 <characterID> [N]` for a character's appearances (主角/配角). The `bangumi_person` LLM tool includes top 12 works.
- **Facts in text & LLM**: Moegirlpedia text replies and the `moegirl_article` tool now include `【基本信息】` and data-panel fields
  (name, voice actor, moe traits, abilities, school, …) — not only the image card.
- **Candidate flow**: multiple matches show a numbered list; pick with `/冻鳗 选择 N`. Candidate lists and the current
  selection are persisted in plugin storage (`self.storage`: newer `context.storage` or 4.30.5 Star KV), so they survive reloads/restarts within the TTL.
- **Proxy support**: `http://`, `https://`, `socks5h://`, `socks4a://` (SOCKS needs `aiohttp-socks`).
- **Resilience**: TTL cache, concurrency limit, per-host request throttling (0.35s), HTTP 429 backoff
  (`Retry-After` or exponential, up to 2 retries), gateway retry, fallback API base,
  automatic title fallback (full/half-width brackets, base title) and candidate suggestions.
- **Per-session preferences**: `/冻鳗 偏好 [图片卡片|自动|纯文本|默认]` persists the output format via plugin storage.
- **WebUI console**: a full plugin-page console — **all 29 config fields editable online with hot-apply**, **per-session subscription management** (switch / push time / add / remove), **multi-user Bangumi login management** (bind / refresh collections / logout / clear cache; tokens are never returned; each accounts-page load pulls fresh collections first), four-source overview, extension stats and a 4-source connectivity test; subscription removal and destructive account actions use an **in-page custom confirmation dialog** (works even when AstrBot's iframe sandbox blocks `window.confirm`); glass UI with dark theme and responsive layout.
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
| `/冻鳗 以图搜番` | Screenshot search via trace.moe (attach an image in the same message, **or quote an image message**) |
| `/冻鳗 猜番` / `/冻鳗 猜 A-D` / **`/冻鳗 猜A-D` (no space)** / `猜 提示\|跳过\|结束` | Guess-the-anime quiz; `猜A`–`猜D` (plus lowercase and `猜番A-D` aliases) are registered subcommands and no longer fall through to the LLM |
| `/冻鳗 登录` / `/冻鳗 账号` / `/冻鳗 登出` | Bangumi token login (DM only) / status (live-fetches collections) / logout (clears token + local cache) |
| `/冻鳗 想看\|在看\|看过\|搁置\|抛弃 [ID\|name]` | **Write the collection status directly to Bangumi** (current selection if omitted) |
| `/冻鳗 评分 …` / `/冻鳗 短评 …` / `/冻鳗 进度 …` | Rate / comment / progress **written directly to Bangumi** (existing fields preserved) |
| `/冻鳗 书架 [status]` | **Fetch fresh from Bangumi**, then show the shelf list |
| `/冻鳗 我的` (`资料`/`个人`/`名片`/`profile`/`me`) / `/冻鳗 统计` | **Live Bangumi profile + collection stats rendered as a profile card** (up to 3000 collections; avatar, sign, join date, totals, status/type bars, tags, **12 top-rated works**, **10 recent updates**) |
| `/冻鳗 同步` (`刷新`/`refresh`) | Force-refresh the collection cache from Bangumi (one-way; two-way sync removed) |
| `/冻鳗 订阅` | Show this session's daily Japanese-anime push status (also configurable in the WebUI Subscriptions tab) |
| `/冻鳗 订阅 开启 [HH:MM]` / `/冻鳗 订阅 HH:MM` / `/冻鳗 订阅 时间 HH:MM` | Enable / set time **for this session only** |
| `/冻鳗 订阅 关闭` | Disable this session's push (time is kept; `开启` reuses it) |
| `/冻鳗 今日新番` | **Manually trigger today's Japanese-anime image now** (Japanese only; no subscription needed; in an enabled subscribed session it marks today as delivered to avoid a duplicate scheduled push) |
| `/冻鳗 指南` | Guide (aliases 用法 / 说明书 / `guide`) |

## Personal collections & Bangumi account (remote-first since v1.4.5)

1. Log in at [bgm.tv](https://bgm.tv), create a personal token at the official [access-token page](https://next.bgm.tv/demo/access-token).
2. **In a private chat with the bot**, send `/冻鳗 登录 <token>`. Group-chat tokens are rejected and never stored; never paste tokens into groups or issues.
3. The plugin validates the token with `GET /v0/me`, stores `access_token / username / nickname / uid` per AstrBot user (platform + sender id), and **pulls your Bangumi collections** (up to **3000**) into a local cache snapshot.
4. **Every read fetches first**: `/冻鳗 书架`, `/冻鳗 我的`, `/冻鳗 统计`, `/冻鳗 账号` and WebUI account-page loads always call Bangumi for the latest collections and replace the cache before displaying (up to **3000** entries; failures are reported / shown as `sync_error` rather than serving stale data as fresh).
5. **Every mutation writes Bangumi directly**: status (`想看/在看/看过/搁置/抛弃`), rating, comment and progress first read the current remote collection (keeping existing rating/comment/tags/progress), merge the change and `POST` it. Failures are reported immediately — no local fake data or pending queue. Progress for anime/live-action goes through Bangumi's episode-collection API; books use `ep_status`. Bangumi v0 has no uncollect endpoint, so remove on the website then `/冻鳗 同步` to refresh.
6. **Two-way sync removed**: there is no local editable shelf, `dirty` flag, conflict merge or "pending sync". `/冻鳗 同步` (alias `刷新`) and WebUI "refresh" are pull-only. Logging out clears the token and local cache (remote collections stay intact).
7. Tokens are stored only in plugin storage; they are never logged, shown by `/冻鳗 账号`, or returned by the dashboard (only aggregate counts are shown).

> Subscriptions are per session and independent; see the next sections for the daily Japanese-anime push details and WebUI Subscriptions tab.

## Daily new-anime push (v1.4.2; Japanese only since v1.4.3)

![Today's Japanese-anime card (real Bangumi calendar, 7 Japanese titles)](docs/screenshots/digest-card.jpg)

- **Per-session settings**: each conversation (group / private chat) stores its own `enabled` flag and `time`:
  - `/冻鳗 订阅` → show whether this session is enabled, its time and last delivery;
  - `/冻鳗 订阅 HH:MM` → set time & enable; `/冻鳗 订阅 开启 [HH:MM]` → enable (optionally change time);
  - `/冻鳗 订阅 时间 HH:MM` → change time & enable; `/冻鳗 订阅 关闭` → disable **this session only** and keep the time;
  - re-enabling after a close reuses the stored time; other sessions are never affected.
- **Content = today's Japanese anime only** (filter added in v1.4.3): selects today's entries from Bangumi's on-air calendar, filters out non-Japanese titles, and renders **titles + covers into a single image** (`card_digest.html`: 4-column cover grid, up to 24 titles, rating + start date, overflow note). Personal "watching" entries and nicknames are no longer mixed in.
- **`/冻鳗 今日新番`** works in any session: it immediately sends the same today's-new-anime image (falls back to text under `纯文本` preference or when rendering fails). It does not require a subscription and only contains Japanese anime; in a non-subscribed session it is a pure on-demand view, while in an enabled subscribed session it marks today as delivered so the scheduled push will not repeat (enabled/time are unchanged).
- **Background push**: on a real AstrBot host with `cron_manager`, due subscriptions are checked every 30 s; all due sessions in the same tick share one calendar fetch + one render. The image is sent via `context.send_message` (text fallback on failure). `qq_official` does not support proactive messages; missed pushes are caught up after restart. Server-local time.
- **Global config** `subscriptions.enable` / `subscriptions.default_time` still exists (editable in the WebUI config tab); `default_time` is only the default for newly enabled sessions.

## Japanese-only filter & WebUI subscription management (v1.4.3)

- **Japanese anime only**: for every entry in today's Bangumi on-air calendar the plugin reads the subject detail and classifies origin by `meta_tags` → `tags` → infobox country/region fields → Japanese kana / Japanese TV stations / `.jp` official site evidence. Chinese/domestic, US/EU, Korean, French etc. titles are excluded; co-productions carrying a non-Japanese country tag are treated as non-Japanese; entries with no evidence are conservatively excluded (kana in the title is only a fallback when detail fetch fails).
- Verified on 2026-12-24 (Thursday): **12 on-air titles → 7 Japanese anime kept**; 4 Chinese + 1 US title filtered. Detail requests reuse the HTTP cache; each tick filters, downloads covers and renders once for all due sessions.
- The digest card title/tagline now say 「今日更新的日漫 / 仅日漫」; the text fallback and `/冻鳗 今日新番` also contain Japanese anime only. Other commands such as `/冻鳗 放送` still show the full calendar.
- **WebUI → Subscriptions tab (4th tab)**: lists **all** per-session subscriptions including disabled ones — group/private label, raw `unified_msg_origin`, owner, last delivery, updated time, switch and push time. Toggle the **switch** and edit **time** (`HH:MM`) per row, then **Save**; only that session changes and counts refresh immediately.
- **Add session subscription**: provide `unified_msg_origin` (e.g. `aiocqhttp:GroupMessage:123456789`), push time and initial switch; optional `scope` (auto-derived for groups as `group:platform:group_id`, keep private origin as-is; fill manually if AstrBot session isolation changes the scope). **Remove** deletes the whole record with confirmation; to pause only, switch off and Save (time is kept).
- If the global `subscriptions.enable` is off, the tab shows a warning: per-session settings still save but nothing is pushed until the global switch is enabled in Config.
- Two-way consistent with chat commands: changes in the WebUI are immediately visible to `/冻鳗 订阅`, and subscriptions created in chat appear in the Subscriptions tab.

## AstrBot 4.30.5 real-KV storage compatibility (v1.4.4)

- **Root cause of `新增订阅失败：Internal server error`**: AstrBot 4.30.5's `Context` has **no `storage` attribute** (`context.storage` is a newer API); plugin persistence must use Star's `get_kv_data / put_kv_data / delete_kv_data`. Old code read `getattr(context, "storage", None)` → always `None` on 4.30.5, so saving a subscription raised “no storage”. In addition, `webui.py` passed `status_code` positionally to the real keyword-only `error_response(message, *, status_code=...)`; the exception handler then raised `TypeError`, which the host turned into the generic `Internal server error`.
- **Fix**:
  - New `core/storage.py`: `resolve_storage()` picks the newer `context.storage` when complete, otherwise a `PluginKVStorage` adapter over Star's KV API; since Star KV has no list-keys API, the adapter keeps a persistent index key and transparently supports `keys()` for account / shelf / subscription enumeration;
  - `main.py` initializes `self.storage = resolve_storage(self, context)`; selection/preferences (`commands.py` / `prefs.py`), account & shelf (`userdata`), and per-session subscriptions (`features.py` / `console.py`) all use `self.storage`. Data persists across reloads within the same version;
  - all `_error_response(..., status_code=...)` calls in `webui.py` now use the keyword argument; validation failures show a specific Chinese message (time format, missing session id, …) instead of 500;
  - `tests/test_real_host.py` now mirrors real 4.30.5 (**no `context.storage`**) and exercises subscription save/read through real Star KV; new `tests/test_storage_compat.py` (40 checks) covers the KV adapter/index/reload, preferences/accounts/shelf/subscriptions persistence, the reported `default:GroupMessage:523528830` input, no-storage readable errors, and keyword-only `error_response` regressions.
- Verified with real 4.30.5 without `context.storage`: adding `default:GroupMessage:523528830` succeeds (`group:default:523528830`) and is readable after reload; real-host suite passes **61 checks**.
- ⚠️ After upgrading to v1.4.4 and reloading the plugin, logins/shelves/preferences/subscriptions that never actually persisted on 4.30.5 need to be created once again (nothing had been written there before this fix).

## v1.4.5: WebUI remove-button fix, remote-first collections, Bangumi profile card

- **WebUI subscription "移除" did nothing — root cause & fix**: plugin pages run inside AstrBot Dashboard's iframe, where native `window.confirm` can be blocked. The old remove button (and account logout/clear-cache) called `window.confirm` and silently `return`ed when it was denied. v1.4.5 adds an **in-page confirmation modal** (`#confirm-modal`: title, message, cancel, confirm; ESC/backdrop cancel, focus restore, duplicate-submit guard) used by subscription removal and destructive account actions. The subscription "移除" now actually deletes after confirming. E2E covers: click remove → modal → cancel (record stays) → remove again → confirm → list 5→4, banner, and no native dialogs throughout.
- **Two-way sync removed → Bangumi is the source of truth**: `sync_shelf`, `dirty`, conflict merge and the pending queue are gone; local data is only a cache snapshot. Status/rating/comment/progress commands read the current remote collection (`GET /v0/users/{username}/collections/{subject_id}`), preserve existing fields, and write directly (`POST`); failures are surfaced, never queued. Every shelf read (commands + WebUI accounts page) fetches fresh from Bangumi first. `/冻鳗 同步` (alias `刷新`) is pull-only. Logout clears token + cache; WebUI actions are now **刷新收藏 / 退出登录 / 清除缓存**, and the "待同步" UI/API semantics were removed.
- **New Bangumi profile card**: `/冻鳗 我的` (aliases `资料`/`个人`/`名片`/`profile`/`me`) and `/冻鳗 统计` fetch `/v0/me` + all collections live and render a rich image: gradient profile header with avatar, nickname, @username, UID, signature and join date; 4 headline stats (total / rated / average / episodes); status and type distribution bars; top tags; top-rated covers with ★; recent updates; comment count and a limit note. Text fallback is complete. New `core/profile.py`, `core/cards.py::profile_card`, `templates/card_profile.html`, render mapping; real public-user preview included above. (v1.4.6 raised the cap to 3000 and the sections to 12 top-rated / 10 recent.)
- **Tests**: offline **1125**; Dashboard E2E **112**; real AstrBot 4.30.5 host **69**; 50 commands (including `cmd_profile` / `/我的` and `猜A–猜D`).

## v1.4.6: collection cap 3000, profile 12/10, quoted-image search, compact quiz answers

1. **Collection cap 500 → 3000; richer profile card**
   - `MAX_USER_COLLECTIONS = 3000` (~60 pages × 50); `fetch_remote_shelf` / `fetch_all_user_collections` now default to full fetch up to 3000, so 1000–2000+ collection accounts are no longer truncated.
   - Profile card: **top-rated works 4 → 12** (4 columns × 3 rows, real covers + ★) and **recent updates 5 → 10**; total card height ≈1713px; the overflow note is now dynamic (“more than 3000 entries — first 3000 counted”).
   - Regenerated `docs/screenshots/profile-card.jpg` from a real public user (1593 collections, all fetched): 1593 total / 658 rated / avg 7.70 / 4998 episodes, with 12 covers and 10 recent rows fully rendered.
   - Tests: default limit 3000 / adjustable limit / `truncated`; 16-entry fixture verifies 12 top / 10 recent and the dynamic 3000 note.

2. **Quoted image messages now work with `/冻鳗 以图搜番`**
   - Root cause: a QQ quoted message arrives as an AstrBot `Reply` component, and the quoted image lives in `Reply.chain`; the old code only scanned top-level components of the current message.
   - Fix: `_collect_image_segments` recursively walks `Reply.chain` (`message`/`content` fields and dict forms too, nested quotes supported, depth-limited and deduplicated); **a native image in the current message takes priority over the quoted one**. Added real `Reply`/`Image` component checks in the host test plus 6 offline quoted-image tests (normal quote, mixed empty quote, current-image priority, nested quote, dict quote, no-image hint).
   - The no-image hint now says “attach a screenshot in the same message, or quote an image message and send `/冻鳗 以图搜番`”.

3. **No-space `/冻鳗 猜A-D` no longer falls through to the LLM**
   - Root cause: AstrBot tokenises by whitespace, so `/冻鳗 猜A` yields subcommand token `猜A`; without a registered command it went to LLM chat.
   - Fix: four new commands `猜A`/`猜B`/`猜C`/`猜D` (aliases `猜a-d`, `猜番A-D`/`猜番a-d`) delegate to `_impl_cmd_quiz(event, "A"/"B"/"C"/"D")`; `/冻鳗 猜 A`, `/冻鳗 猜番 A` and `提示/跳过/结束` are unchanged.
   - Commands **46 → 50**; v14 covers compact correct/wrong/no-active-quiz and real host checks all four commands + aliases; help text and quiz-card note updated to “猜 A-D or 猜A-D”.

## WebUI console

AstrBot's plugin page hosts a four-tab console (`views/dashboard/`): **Overview**, **Config**, **Subscriptions**, **User accounts**.

- **Overview**: six stat cards (sources / signed-in users / shelf entries / new-anime subscriptions / sessions / LLM tools), four data sources with capability chips and inline probe results, extension features, runtime config summary, session info and the 9 LLM tools.
- **Config**: the form is generated dynamically from `config.schema.json` and covers **all 29 fields** (master switch + `network` / `bangumi` / `moegirl` / `anilist` / `trace_moe` / `subscriptions` / `reply`). Bool → switch, int → slider + number, options → select with subtitles, secret → password + configured state. Unsaved changes are highlighted; reset restores loaded values; save validates server-side (types, options, clamps), applies immediately and rolls back on failure. The secret `bangumi.access_token` is never echoed: leave blank to keep it, type a new value to replace, or tick "clear saved value" to clear it.
- **User accounts**: each page load first pulls fresh collections from Bangumi for every signed-in user and replaces the cache; shows nickname / @username / UID / user key (`platform:sender_id`) / login time / last pull / collected entries (marked as live) — never the access token; a failed pull keeps the cache and shows the error instead of faking fresh data. Admins can bind or update a user's Bangumi personal token (validated via `/v0/me` then pulls collections immediately), **刷新收藏** (force pull), **退出登录** (delete token and clear the local cache; remote collections unaffected) or **清除缓存** (local snapshot only; next load fetches again). Destructive actions use the in-page modal. Token inputs are cleared after submit and never appear in responses or logs.
- **Subscriptions**: per-session daily Japanese-anime push management — list all records (including disabled), switch on/off, edit push time and save, add by `unified_msg_origin` (+ optional `scope`), remove via the in-page confirmation modal; stats show enabled / disabled / total / default time and a warning appears when the global switch is off.
- **Routes**: `/{plugin}/status` (GET), `/check` (POST), `/config` (GET/POST), `/accounts` (GET), `/accounts/action` (POST: `bind` / `logout` / `clear_shelf` / `sync`), `/subscriptions` (GET), `/subscriptions/action` (POST: `save` / `delete`). All are behind AstrBot Dashboard authentication; older AstrBot without plugin web APIs skips registration silently.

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
- **WebUI save subscription / login / preference shows `Internal server error`** → fixed in v1.4.4: AstrBot 4.30.5's `Context` has no `storage`; the plugin now uses Star KV (`get_kv_data` etc., `core/storage.py`) and calls the keyword-only `error_response(..., status_code=...)` correctly. Upgrade + reload, then retry; if it still fails, share the `[冻鳗]` log or the browser Network response.
- **Why did earlier logins/preferences/subscriptions seem not to persist?** → on AstrBot 4.30.5 old versions read the non-existent `context.storage`, so nothing was actually written. Since v1.4.4, selection/preferences, Bangumi accounts/shelves and per-session subscriptions all persist through real plugin KV; redo older operations once after upgrading.
- **Where is data stored / will upgrading AstrBot lose it?** → in AstrBot plugin KV data (the newer `context.storage` and 4.30.5's Star `get_kv_data` share the same plugin store), with versioned keys `bangumi:account:v1:*`, `shelf:v1:*`, `digest:v1:*`, `pref:render_mode:*`, `selection:state:*`. Plugin reloads / AstrBot upgrades preserve it; no manual migration needed.
- **Token field shows blank in WebUI** → intended: secrets are never echoed. It shows 已配置/未设置; tick “清除已保存值” to clear, or type a new token to replace.
- **WebUI Subscriptions “移除” button does nothing** → fixed in v1.4.5: AstrBot's plugin iframe may block native `window.confirm`, which the old remove button relied on; it now uses an in-page modal (also for account logout / clear cache). Upgrade + reload and confirm in the modal.
- **How do I mark an anime as watching/completed/wish/dropped?** → after login send `/冻鳗 在看 <ID|name>`, `/冻鳗 看过 …`, `/冻鳗 想看 …`, `/冻鳗 抛弃 …` (or `搁置`). It writes directly to Bangumi; no `/同步` needed, and every `/冻鳗 书架` or `/我的` refetches fresh.
- **Where did two-way sync / “pending sync” go?** → removed in v1.4.5: there is no local editable shelf, dirty flag or conflict merge. Writes go directly to Bangumi and report failures immediately; `/冻鳗 同步` (alias `刷新`) is pull-only.
- **How do I get a Bangumi profile image?** → after login send `/冻鳗 我的` (aliases `资料`/`个人`/`名片`/`profile`/`me`) or `/冻鳗 统计`. Each call pulls `/v0/me` + collections live (up to 3000) and renders the profile card (avatar, sign, join date, collection/rating stats, status/type bars, tags, **12 top-rated works**, **10 recent updates**); text fallback is automatic, and >3000 entries are counted for the first 3000 with a note.
- **What is the collection limit?** → since v1.4.6 a single full fetch supports up to **3000** entries (~60 pages × 50), covering 1000–2000+ collection accounts. Above 3000 only the first 3000 are counted and the card/shelf says so; remote collections are never modified/deleted.
- **Quoting an image message with `/冻鳗 以图搜番` did nothing** → fixed in v1.4.6: QQ quoted images live in AstrBot's `Reply.chain`, which the old code never inspected. It now recursively reads quoted images (nested quotes included); a native image in the current message takes priority. Quoting text-only/recalled messages still reports “no usable image”.
- **`/冻鳗 猜A` without a space got an LLM chat reply** → fixed in v1.4.6: `猜A`/`猜B`/`猜C`/`猜D` are registered subcommands (aliases `猜a-d`, `猜番A-D`), so no-space answers reach the quiz directly; `/冻鳗 猜 A` and `/冻鳗 猜番 A` still work, and `提示/跳过/结束` remain under `/冻鳗 猜 提示` etc.
- **Logout in the WebUI / a logout left the shelf cached** → since v1.4.5 logout removes the token and clears the local cache (remote collections are untouched); re-login refetches. Use “清除缓存” separately to clear only the local snapshot.
- **Daily new-anime push not received** → check `/冻鳗 订阅` in that exact chat or the **WebUI → Subscriptions** tab (enabled? time reached? server-local); subscriptions are per session; check platform support for proactive messages (`qq_official` is unsupported) and the `[冻鳗] 发送今日新番失败` log; use `/冻鳗 今日新番` to verify data/rendering immediately.
- **Want to stop pushes for one group only** → `/冻鳗 订阅 关闭` in that group keeps its time and affects only that group; `/冻鳗 订阅 开启` re-enables it later.
- **Today's image has no personal watching list** → intended since v1.4.2: the push contains today's Bangumi on-air Japanese anime only (covers + names, max 24); use `/冻鳗 书架` or `/冻鳗 放送` for personal lists.
- **Why only Japanese anime in the daily push / where did Chinese or Western titles go?** → since v1.4.3 the digest keeps Japanese anime only via Bangumi `meta_tags` / `tags` / country metadata plus kana / Japanese-station / `.jp` evidence; domestic, US/EU, Korean, French titles and co-productions tagged with other countries are filtered, and entries without evidence are conservatively excluded. Use `/冻鳗 放送` for the full calendar.
- **How to enable/change a group's subscription in the WebUI** → open Console → Subscriptions: toggle the switch and edit time per row, then Save; or use “Add session subscription” with `unified_msg_origin` (`platform:GroupMessage:<group_id>` for groups, `platform:FriendMessage:<user_id>` for private chats) and time; scope can be left blank to auto-derive. “Remove” deletes the whole record (confirm); use the switch to pause only.
- **Where do I get a session's unified_msg_origin?** → have the user send `/冻鳗 订阅 开启 08:30` in that chat; it then appears in the WebUI Subscriptions tab with its raw origin, ready to edit or copy.
- **Today's new-anime arrives as text only** → check `render_mode`, AstrBot T2I remote strategy and `templates/card_digest.html`; text fallback still lists all titles/ratings/dates.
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
python tests/test_storage_compat.py
python tests/test_market_compliance.py
python tests/verify_live.py --proxy http://127.0.0.1:7890

# CI-only checks
python tests/test_dashboard_e2e.py   # Playwright console E2E: overview/config/subscriptions/remove-modal/accounts/errors (112 checks)
python tests/test_real_host.py       # real AstrBot 4.30.5 host smoke (50 commands, 9 tools, real KV + real Reply components)
```

Current offline suite: **1125 checks**; plus 35 live checks, 112 dashboard browser checks and 69 real-host checks.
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
