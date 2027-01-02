<div align="center">

<img src="logo.png" width="128" height="128" alt="ACGN Master Logo">

# ACGN Master

**An ACGN & anime companion for AstrBot: Moegirlpedia, Bangumi, AniList and trace.moe, via natural language or `/冻鳗` commands.**

[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.16-00A4FF)](https://astrbot.app)
[![Version](https://img.shields.io/badge/version-1.5.1-FF6FB5)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-4%20guides-6C5CE7)](docs/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)

[中文](README.md) · **English** · [Detailed docs (Chinese)](docs/) · [Changelog](CHANGELOG.md)

</div>

> **Zero setup**: no LLM, API key or login needed for slash commands — install AstrBot, then send `/冻鳗`, `/冻鳗 以图搜番` or `/冻鳗 猜番`. Natural-language Q&A and the Bangumi shelf are optional extras. (Image cards require AstrBot's T2I `remote` strategy; failures fall back to text automatically.)

AstrBot's ACGN toolkit: four-source lookups, a Bangumi shelf, daily Japanese-anime digests, screenshot search and guess-the-anime quizzes — results rendered as image cards.

<p align="center">
  <img src="docs/screenshots/cards-showcase.gif" alt="ACGN Master card showcase" width="600">
</p>
<p align="center"><sub>Real card output: screenshot search / pixel quiz / rating comparison / visual guide / air schedule / season chart / subject detail / daily anime</sub></p>

**Three steps to start**:

1. **Install**: AstrBot dashboard → Plugins → Plugin Market, search “我是冻鳗糕手” (or `acgn`), install and reload.
2. **Try**: send `/冻鳗` for the visual guide; send `/冻鳗 以图搜番` with a screenshot, or `/冻鳗 猜番` to start a group quiz.
3. **Optional**: connect an LLM for natural-language Q&A, or DM `/冻鳗 登录` to manage your Bangumi shelf.

**Quick links**: [Preview](#preview) · [What you can do](#what-you-can-do) · [Installation](#installation) · [Quick start](#quick-start) · [Core commands](#core-commands) · [Configuration](#configuration) · [WebUI console](#webui-console) · [Troubleshooting](#troubleshooting) · [Development & docs](#development-tests--contributing)

## Preview

| Screenshot search | Pixel quiz |
| :---: | :---: |
| ![Screenshot search card](docs/screenshots/image-search-card.jpg) | ![Pixel quiz card](docs/screenshots/quiz-card.jpg) |
| **Rating comparison** | **Visual command guide** |
| ![Rating comparison card](docs/screenshots/compare-card.jpg) | ![Visual command guide](docs/screenshots/guide-card.jpg) |
| **Subject detail card** | **Moegirlpedia article card** |
| ![Subject detail card](docs/screenshots/subject-card.jpg) | ![Moegirlpedia article card](docs/screenshots/moegirl-card.jpg) |
| **Today's Japanese-anime digest** | **Bangumi profile card** |
| ![Today's Japanese-anime digest](docs/screenshots/digest-card.jpg) | ![Bangumi profile card](docs/screenshots/profile-card.jpg) |
| **Air schedule (week view)** | **Seasonal chart** |
| ![Air schedule card](docs/screenshots/schedule-card.jpg) | ![Seasonal chart card](docs/screenshots/season-card.jpg) |
| **Similar recommendations** | **Person's works** |
| ![Recommendation card](docs/screenshots/recommend-card.jpg) | ![Works card](docs/screenshots/works-card.jpg) |
| **Episode list** | **Characters and voice actors** |
| ![Episode list card](docs/screenshots/episodes-card.jpg) | ![Characters card](docs/screenshots/characters-card.jpg) |
| **Related works** | **Person / character profile** |
| ![Related works card](docs/screenshots/related-card.jpg) | ![Profile card](docs/screenshots/entity-card.jpg) |
| **WebUI overview** | **Per-session subscriptions** |
| ![WebUI overview](docs/screenshots/console-overview.jpg) | ![Per-session subscriptions](docs/screenshots/console-subscriptions.jpg) |

> More screenshots: [docs/screenshots/](docs/screenshots/).

## What you can do

| I want to… | How |
| --- | --- |
| Look up works, characters, voice actors, lore and air schedules | Ask in natural language, or use `/冻鳗 搜索`, `条目`, `剧集`, `角色`, `放送`, `萌百`; sources: Moegirlpedia / Bangumi / AniList / trace.moe |
| Manage my Bangumi collections | Log in by DM with a personal token; `想看/在看/看过/搁置/抛弃`, `评分`, `短评`, `进度` write directly to Bangumi; `书架` and `我的` fetch fresh every time (private entries hidden in group chats) |
| Find an anime from a screenshot | `/冻鳗 以图搜番` with an image in the same message or a quoted image message; renders a screenshot × matched-frame card with work details |
| Follow today's Japanese anime | Per-session `/订阅` switch and time; a daily digest image arrives on schedule; `/今日新番` shows it on demand |
| Discover and play | `/对比`, `/本季`, `/推荐`, `/随机`; `/猜番` is a pixel-cover quiz with progressive reveal, clue hints and a player leaderboard; `/对比` and `/推荐` auto-continue after candidate selection |
| Manage in the dashboard | WebUI console: Overview / Config / Subscriptions / User accounts; all 29 settings editable with hot-apply |

Also: 9 LLM function tools, 18 purpose-built image cards, proxy support and automatic text fallback.

## Installation

Requires **AstrBot ≥4.16** (the WebUI console and plugin Web APIs need **4.30+**). Platforms: aiocqhttp, qq_official, telegram, discord, lark, wecom, slack, kook, satori, misskey, webchat.

1. **Plugin market (recommended)**: AstrBot Dashboard → Plugins → Plugin Market → search **我是冻鳗糕手** or `acgn` → install and reload.
2. **Zip**: download `astrbot_plugin_acgn_query.zip` from Releases → Plugins → Install plugin → Upload zip.
3. **Manual**: `git clone https://github.com/ChaosCyan/astrbot_plugin_acgn_query.git` into `data/plugins/`, then restart or reload the plugin.

Dependencies: `aiohttp` and `Pillow` ship with AstrBot (missing Pillow falls back to original image embedding); SOCKS proxies also need `pip install aiohttp-socks`.
**Image cards require the AstrBot T2I `remote` strategy**; `local`/Pillow or a render failure falls back to text automatically (`render_mode` controls this).

## Quick start

```text
/冻鳗 番组 命运石之门     # multiple matches → candidate card
/冻鳗 选择 1               # pick one → subject detail card
/冻鳗 剧集                 # reuse the selection → episode card
/冻鳗 角色
/冻鳗 人物 角色 牧濑红莉栖  # character name search on Moegirlpedia
/冻鳗 人物 花泽香菜        # person name search on Moegirlpedia
/冻鳗 状态                 # sources/tools/status
/冻鳗 指南                 # visual command guide (bare /冻鳗 works too)
```

Natural language examples (the model must support function calling): "Steins;Gate rating?" · "Who is Misaka Mikoto?" · "What airs today?"
`/冻鳗` is also available as `/acgn`; common subcommands have English aliases such as `/acgn search` and `/acgn guide`. Send `/冻鳗` alone (or `/冻鳗 指南`) for a visual command cheat sheet. WebUI: AstrBot plugin page → **我是冻鳗糕手**.

## Core commands

> `/冻鳗` can be written as `/acgn`; omit `[ID|name]` to reuse the current selection. **Full subcommand table (50 subcommands, arguments, aliases, permissions; plus bare `/冻鳗` guide entry): [docs/COMMANDS.md](docs/COMMANDS.md) (Chinese).**

| Area | Common commands | Notes |
| --- | --- | --- |
| Search & select | `/冻鳗 搜索 <keyword>`, `/冻鳗 萌娘`, `/冻鳗 番组`, `/冻鳗 动画\|书籍\|游戏\|音乐\|三次元`, `/冻鳗 选择 N`, `/冻鳗 列表` | Numbered candidates; `--排序` / `--数量` optional |
| Details | `/冻鳗 条目`, `/冻鳗 剧集`, `/冻鳗 角色`, `/冻鳗 相关`, `/冻鳗 放送` | Episodes/characters/related accept an ID or title; `/角色 <full work name>` lists the Bangumi cast, `/角色 <character>` searches Moegirlpedia; schedule accepts a weekday |
| Moegirlpedia & people | `/冻鳗 萌百`, `/冻鳗 人物`, `/冻鳗 人物 角色`, `/冻鳗 作品`, `/冻鳗 作品 角色` | People/characters **search Moegirlpedia by name** (e.g. `/人物 角色 牧濑红莉栖`, `/人物 花泽香菜`; an exact title opens the page, multiple matches use `/选择 N`); numeric IDs and `/作品` name queries still use Bangumi; Moegirlpedia includes infobox/data-panel fields; works default 20, max 50 |
| Discover | `/冻鳗 对比`, `/冻鳗 本季`, `/冻鳗 推荐`, `/冻鳗 随机` | Compare/season/recommend from AniList; `/对比` and `/推荐` auto-continue after `/选择 N`; compare cards show both covers, score bars, stats table, tags and synopsis; random picks from Bangumi's top pool |
| Screenshot search | `/冻鳗 以图搜番` | Image in the same message or quoted; enrich matches with Bangumi / AniList profiles and render a screenshot-vs-matched-frame card with score bars, tags, synopsis and candidate scenes; trace.moe free quota ≈100/24h per IP |
| Quiz | `/冻鳗 猜番`, `/冻鳗 猜 A-D` or `/冻鳗 猜A-D`, `/冻鳗 猜 提示\|跳过\|排行\|规则\|结束` | Pixel-cover quiz: four options, three shared tries; wrong guesses reveal more pixels and remove that option; hints unlock clues at a score cost; per-player scores and streaks |
| Login & account | `/冻鳗 登录 <token>`, `/冻鳗 账号`, `/冻鳗 登出` | Login must be in a **private chat**; tokens are never shown |
| Collection writes | `/冻鳗 想看\|在看\|看过\|搁置\|抛弃`, `/冻鳗 评分`, `/冻鳗 短评`, `/冻鳗 进度` | Written straight to Bangumi; with multiple matches, pick via `/选择 N` and the write continues automatically |
| Shelf & profile | `/冻鳗 书架`, `/冻鳗 我的` (`统计`), `/冻鳗 同步` | Fresh remote fetch each time; the shelf card shows status totals, covers, ratings and progress; `/我的` renders the profile card; `/同步` is pull-only |
| Subscriptions | `/冻鳗 订阅`, `/冻鳗 订阅 开启 [HH:MM]`, `/冻鳗 订阅 HH:MM`, `/冻鳗 订阅 关闭`, `/冻鳗 订阅 时间 HH:MM`, `/冻鳗 今日新番` | Per-session; closing keeps the time; server-local time |
| System | `/冻鳗 状态`, `/冻鳗 偏好`, `/冻鳗 重载`, `/冻鳗 指南` | `/重载` is admin-only; `/偏好` sets this session's output format; bare `/冻鳗` or `/指南` shows the visual guide |

## Configuration

AstrBot Dashboard → Plugins → **我是冻鳗糕手** → Config, or WebUI → Config. **29 settings**, generated from the schema; **saved changes apply immediately**.

| Group | Count | Key items / notes |
| --- | ---: | --- |
| `network` | 7 | Proxy, timeout, UA, primary/fallback Bangumi & Moegirlpedia API bases |
| `bangumi` | 5 | Enable, optional `access_token`, search limit, summary length, retry count |
| `moegirl` | 3 | Enable, search limit, extract length (anonymous read-only) |
| `anilist` | 1 | Enable (public GraphQL, no key) |
| `trace_moe` | 1 | Enable (anonymous quota ≈100/24h per IP) |
| `subscriptions` | 2 | Global switch, default push time (HH:MM, server-local) |
| `reply` | 9 | Output mode (图片卡片/自动/纯文本), card quality, cover switch, candidate limit, TTL, source link, cache, concurrency |
| Master switch | 1 | Enable / disable the plugin |

Secrets such as `bangumi.access_token` are **write-only**: blank keeps the current value; use "clear saved value" to remove. Raise `timeout` to 20–30 when using a proxy; set `bangumi_fallback_api_base` if the primary API returns 5xx.
All 29 defaults and examples: **[docs/CONFIGURATION.md](docs/CONFIGURATION.md) (Chinese)**.

## WebUI console

AstrBot plugin page → **我是冻鳗糕手** opens a four-tab console:

- **Overview** — source status and connectivity test, extensions, registered tools and runtime summary.
- **Config** — edit all 29 settings; secrets show only configured/not set; save applies immediately.
- **Subscriptions** — per-session switch/time/add/remove, with an in-page confirmation dialog for removals.
- **User accounts** — bind/update Bangumi logins, refresh collections, log out, clear cache; each account uses one lightweight request for its remote total, while full pulls happen on Refresh / Shelf / Profile; tokens are never displayed.

The Config page can search settings by name, path or description (press `/` to focus, `Esc` to clear), jump between setting groups, and keeps the search bar sticky on desktop. A back-to-top button appears once you scroll. The console uses the plugin logo, compressed local illustrations, and follows AstrBot's light or dark theme.

Requires AstrBot **4.30+** plugin Web API/View; older hosts fall back to chat commands and the native config page. Tab details and the 7 API routes: **[docs/WEBUI.md](docs/WEBUI.md) (Chinese)**.

## Bangumi account, shelf & privacy

- Create a [personal token](https://next.bgm.tv/demo/access-token) on [bgm.tv](https://bgm.tv) and send `/冻鳗 登录 <token>` **in a private chat**; tokens in group chats are rejected.
- **Remote-first**: status, rating, comment and progress first read the current Bangumi collection, keep existing fields, then write directly. Failures are reported; no local fake data.
- `/书架`, `/我的` and `/统计` pull up to **3000** collections fresh before display (over the cap is reported); `/同步` force-refreshes only. Bangumi v0 has no uncollect endpoint — remove on the website, then refresh.
- **Group privacy**: private Bangumi collections are hidden in group `/书架` and `/我的` output (with a count note); group `/账号` never shows the shelf count. Writes keep the entry's private flag.
- Accounts and caches are isolated per platform + sender; tokens live only in plugin storage, are never logged or echoed, and are not visible to other users.
- Per-user writes are serialized; a logout racing an in-flight refresh cannot resurrect the account; storage failures are reported instead of pretending success.
- **Auto-continue after picking a candidate**: when a collection write (status / rating / progress, etc.), `/对比` or `/推荐` matches several entries, `/冻鳗 选择 N` shows the detail and then continues the original action automatically; you can also reply directly with `/冻鳗 想看 2`, `/冻鳗 评分 2 9` or `/冻鳗 进度 2 2` to target candidate #2 rather than treating 2 as a Bangumi subject ID. It runs once; new searches or write commands clear stale intents. In group chats only the initiator's selection continues the operation.
- **Visual command guide**: send `/冻鳗`, `/acgn` or `/冻鳗 指南` alone to get a grouped command cheat sheet with a four-step flow, command notes and tips (English in en-US sessions). Pure-text preference or a render failure falls back to the original help text.

More edge cases: **[docs/FAQ.md](docs/FAQ.md) (Chinese)**.

## Daily Japanese-anime push

- Each session has its own `/订阅 开启 [HH:MM]` (default `08:30`, server-local time); `/订阅 关闭` disables only that session and keeps the time.
- Delivers **today's Japanese anime only** as one image: titles + covers, up to 24; no personal watching list.
- Failed sends are not marked delivered and retry up to 3 times/day; content-generation failures neither send nor mark delivered; a failed `last_date` write is deduplicated in-process to avoid resending.
- `/冻鳗 今日新番` triggers the same image immediately without a subscription.
- Requires `cron_manager` on a real host; proactive push is limited on some platforms (e.g. `qq_official`); missed pushes catch up after restart; rendering falls back to text.

## Natural language & LLM tools

Nine tools: `moegirl_search`, `moegirl_article`, `bangumi_search`, `bangumi_subject`, `bangumi_episodes`, `bangumi_characters`, `bangumi_related`, `bangumi_calendar`, `bangumi_person`.

- The model needs **function calling**; tool descriptions require checking facts before answering and forbid fabrication.
- Routing: Moegirlpedia for lore/plot/memes, Bangumi for ratings/schedule/episodes/CV/staff/relations, AniList for comparisons/season/recommendations, trace.moe for screenshot search.

Full tool list, routing table and examples: **[docs/COMMANDS.md](docs/COMMANDS.md) (Chinese)**.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Bangumi timeout / 500 / 502 | Set `proxy` (Docker: host gateway), `timeout` 20–30 and `bangumi_fallback_api_base`; 429 follows `Retry-After` in one layer, only 5xx retries/switches base |
| Moegirlpedia prefix-only search / not found | Anonymous API limitation; use the fuller title (e.g. with `(work)`); automatic title fallback is built in |
| Card sends text only / no image | T2I must be `remote`; set `render_mode=自动/纯文本`; check `card_show_cover` and logs |
| Daily digest not received | Check `/订阅` in that chat or the WebUI; proactive push is limited on some platforms (e.g. `qq_official`); verify with `/今日新番` |
| Login / token invalid or expired | Regenerate on the official token page; send `/登录` by DM; never paste tokens in groups |
| Collections not updated / cap | Remote-first, fresh fetch; 3000-entry cap with a note; `/同步` force-refreshes; no uncollect endpoint; group chats show public entries only |
| WebUI won't open / save error | Needs AstrBot 4.30+; old hosts use chat commands + native config page; upgrade and reload, then check `[冻鳗]` logs |
| Character/person name lookup via Moegirlpedia | Name queries search Moegirlpedia: an exact title opens the page, otherwise candidates are listed for `/选择 N`; numeric IDs, `/角色 <full work name>` and `/作品` name queries still use Bangumi |
| Candidate covers / using an index in collection commands | Candidate covers default to 10 (0–20 adjustable); after a candidate list use `/选择 2` or directly `/想看 2`, `/评分 2 9`, `/进度 2 2` by candidate index |
| Screenshot search empty / quota | Attach a clear screenshot or quote an image message; ≈100/24h per IP; non-anime images may return nothing |

Full FAQ (accounts, collections, subscriptions, WebUI, cards, gateway, upgrade/migration): **[docs/FAQ.md](docs/FAQ.md) (Chinese)**; version history: **[CHANGELOG.md](CHANGELOG.md)**.

## Development, tests & contributing

- Dev setup, test commands, architecture and the full directory tree: **[CONTRIBUTING.md](CONTRIBUTING.md)**; version history: **[CHANGELOG.md](CHANGELOG.md)**.

## Credits & data sources

- Card rendering approach inspired by [astrbot_plugin_bilibili](https://github.com/Soulter/astrbot_plugin_bilibili) (ideas only, no code copied).
- Metadata/schema follow the [AstrBot plugin docs](https://docs.astrbot.app/dev/star/plugin-new.html) and [market spec](https://docs.astrbot.app/dev/plugin-market/2026-11-25.html).
- Data: Moegirlpedia (CC BY-NC-SA etc.; see site terms), Bangumi (copyright of Bangumi and contributors), AniList (public GraphQL), trace.moe (anonymous quota); respect their terms and rate limits.
- This project is not affiliated with those sites.

## License

[MIT](LICENSE) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Documentation](docs/)
