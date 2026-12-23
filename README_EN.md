# ACGN Master · astrbot_plugin_acgn_query

[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.16-00A4FF)](https://astrbot.app)
[![Version](https://img.shields.io/badge/version-1.1.0-FF6FB5)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

An [AstrBot](https://astrbot.app) plugin that answers ACGN questions from **Moegirlpedia** and **Bangumi**
via natural-language LLM tools or Chinese-style commands, rendering bright ACGN-themed image cards.

> 中文文档见 [README.md](README.md)；本文件是简明的英文说明。

## Preview

| Subject detail card | Moegirlpedia page card |
| :---: | :---: |
| ![subject](docs/screenshots/subject-card.jpg) | ![moegirl](docs/screenshots/moegirl-card.jpg) |

## Features

- **Two data sources**: Moegirlpedia (MediaWiki API, anonymous read-only) and Bangumi (v0 API).
- **Natural language**: 9 LLM function tools; ask "Who is Misaka Mikoto?" / "Steins;Gate rating and cast?"
  and the model queries real data before answering.
- **Commands**: `/冻鳗` (alias `/acgn`) with search, candidate selection, subject details, episodes,
  characters, related works, daily calendar, person profiles and more.
- **Image cards**: 4 dedicated HTML templates — subject detail, Moegirlpedia article, candidate options,
  list card — with covers/images, grades, tags, episodes, cast and more. Moegirlpedia cards also show infobox facts and data-panel fields (name, colors, height, age, voice actor, abilities, school, …).
- **Candidate flow**: multiple matches show a numbered list; pick with `/冻鳗 选择 N`.
- **Proxy support**: `http://`, `https://`, `socks5h://`, `socks4a://` (SOCKS needs `aiohttp-socks`).
- **Resilience**: TTL cache, concurrency limit, gateway retry with exponential backoff, fallback API base,
  automatic title fallback (full/half-width brackets, base title) and candidate suggestions.
- **Per-session preferences**: `/冻鳗 偏好 [图片卡片|自动|纯文本|默认]` persists the output format via
  AstrBot `context.storage`.
- **WebUI dashboard**: a plugin page (status panel) showing data-source status, config summary,
  registered tools, session count and a connectivity test button.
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
| `reply` | `render_mode` (图片卡片/自动/纯文本), `card_quality`, `card_show_cover`, `search_option_limit`, `search_cover_limit`, `session_ttl`, `show_source_link`, `cache_ttl`, `max_concurrent` |

Full table with defaults and hints: see the Chinese [README.md](README.md#配置) or the WebUI config form.

## Commands

| Command | Purpose |
| --- | --- |
| `/冻鳗 搜索 <kw>` | Search Moegirlpedia + Bangumi |
| `/冻鳗 萌娘 <kw>` | Search Moegirlpedia |
| `/冻鳗 番组 <kw> [--类型 动画] [--排序 热度]` | Search Bangumi |
| `/冻鳗 选择 <N>` / `/冻鳗 列表` | Choose / re-show candidates |
| `/冻鳗 条目 [ID\|name]` | Bangumi subject details |
| `/冻鳗 剧集 [ID\|name] [N]` | Episodes |
| `/冻鳗 角色 [ID\|name]` | Characters & CV |
| `/冻鳗 相关 [ID\|name]` | Related works |
| `/冻鳗 放送 [星期]` | Daily air schedule |
| `/冻鳗 人物 <id>` / `/冻鳗 人物 角色 <id>` | Bangumi person / character profile |
| `/冻鳗 萌百 [title] [--章节 名称] [--简介]` | Moegirlpedia article |
| `/冻鳗 状态` | Runtime status |
| `/冻鳗 偏好 [mode]` | Per-session output format (persisted via `context.storage`) |
| `/冻鳗 重载` | Reload config (admin) |
| `/冻鳗 指南` | Guide (aliases 用法 / 说明书 / `guide`) |

## LLM tools

`moegirl_search`, `moegirl_article`, `bangumi_search`, `bangumi_subject`, `bangumi_episodes`,
`bangumi_characters`, `bangumi_related`, `bangumi_calendar`, `bangumi_person`

## Troubleshooting

- **Bangumi timeout** → set `proxy` (Docker: `http://172.18.0.1:7890`) and raise `timeout` to 20–30.
- **Bangumi 500/502** → proxy node gateway issue; plugin retries (429/5xx) and supports a fallback API base.
  Switch Clash node or retry later if it persists.
- **Moegirlpedia search is prefix-only** → anonymous API limitation (`opensearch`). Use the beginning of the title.
- **Cards not sent / only text** → AstrBot T2I must use the remote strategy; or set `render_mode` to 自动 / 纯文本.
- **Cards have large blank margins** → make sure the latest `templates/` are installed (viewport meta + centring).
- **Missing `aiohttp_socks`** → `pip install aiohttp-socks` or use an HTTP proxy.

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
python tests/test_market_compliance.py
python tests/verify_live.py --proxy http://127.0.0.1:7890
```

- The plugin follows the [AstrBot plugin docs](https://docs.astrbot.app/dev/star/plugin-new.html) and
  [plugin market spec](https://docs.astrbot.app/dev/plugin-market/2026-11-25.html).
- `config.schema.json` is the new schema file; `_conf_schema.json` is kept identical for older AstrBot.
- Code is checked/formatted with `ruff check .` and `ruff format --check .`.

## Credits & license

- Card rendering approach inspired by [astrbot_plugin_bilibili](https://github.com/Soulter/astrbot_plugin_bilibili)
  (idea only, no code copied).
- Data from [Moegirlpedia](https://zh.moegirl.org.cn/) and [Bangumi](https://bgm.tv/); follow their terms.
- MIT License — see [LICENSE](LICENSE). Changelog: [CHANGELOG.md](CHANGELOG.md).
