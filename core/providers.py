"""数据源 Provider 注册表。

把「有哪些外部数据源、各自能做什么、是否启用、如何探测」收拢到一个地方，
Dashboard、状态文本、连通性探测与文档都从这里读取，新增一个源只需登记一条 spec。

当前接入：
- Bangumi：搜索/条目/剧集/角色/作品/放送/个人书架同步；
- 萌娘百科：搜索/条目正文/信息框/资料表；
- AniList：公开 GraphQL（评分对比/本季新番/推荐/英文罗马音搜索）；
- trace.moe：截图识番（约 100 次/24h 匿名配额）。

各客户端保持独立类（便于单测与缓存），本模块提供统一的能力声明与状态汇总。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProviderSpec:
    """一个外部数据源的静态描述。"""

    id: str
    name: str
    capabilities: tuple[str, ...]
    requires_auth: bool = False
    config_key: str = ""


PROVIDER_SPECS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        id="bangumi",
        name="Bangumi",
        capabilities=(
            "search",
            "subject",
            "episodes",
            "characters",
            "works",
            "calendar",
            "compare",
            "shelf_sync",
        ),
        requires_auth=False,
        config_key="bangumi",
    ),
    ProviderSpec(
        id="moegirl",
        name="萌娘百科",
        capabilities=("search", "article", "infobox", "data_panel"),
        requires_auth=False,
        config_key="moegirl",
    ),
    ProviderSpec(
        id="anilist",
        name="AniList",
        capabilities=("search", "seasonal", "recommendations", "score_compare"),
        requires_auth=False,
        config_key="anilist",
    ),
    ProviderSpec(
        id="trace_moe",
        name="trace.moe",
        capabilities=("image_search",),
        requires_auth=False,
        config_key="trace_moe",
    ),
)

PROVIDER_IDS = tuple(spec.id for spec in PROVIDER_SPECS)


def provider_capabilities() -> dict[str, list[str]]:
    """能力矩阵（测试/文档用）。"""
    return {spec.id: list(spec.capabilities) for spec in PROVIDER_SPECS}


def _summary(plugin: Any) -> dict[str, Any]:
    value = getattr(plugin, "_summary", None)
    return value if isinstance(value, dict) else {}


def provider_enabled(plugin: Any, provider_id: str) -> bool:
    summary = _summary(plugin)
    enabled = bool(summary.get("enable", True))
    if provider_id == "bangumi":
        return enabled and bool(summary.get("bangumi_enabled", True))
    if provider_id == "moegirl":
        return enabled and bool(summary.get("moegirl_enabled", True))
    if provider_id == "anilist":
        return enabled and bool(summary.get("anilist_enabled", True))
    if provider_id == "trace_moe":
        return enabled and bool(summary.get("trace_moe_enabled", True))
    return False


def dashboard_sources(plugin: Any) -> list[dict[str, Any]]:
    """Dashboard / 状态面板的数据源列表（兼容原 sources 结构，附带 capabilities）。"""
    summary = _summary(plugin)

    def detail_bangumi() -> str:
        text = f"重试 {summary.get('bangumi_retry', 2)} 次"
        if summary.get("bangumi_fallback"):
            text += "，备用 API 已配置"
        if summary.get("bangumi_token"):
            text += "，Access Token 已配置"
        if summary.get("bangumi_accounts"):
            text += f"，{summary['bangumi_accounts']} 位用户已登录"
        return text

    details = {
        "bangumi": detail_bangumi(),
        "moegirl": "匿名只读 · 标题前缀匹配 + 信息框",
        "anilist": "公开 GraphQL · 多站评分 / 本季 / 推荐",
        "trace_moe": "免费匿名额度 · 以图搜番",
    }
    sources: list[dict[str, Any]] = []
    for spec in PROVIDER_SPECS:
        enabled = provider_enabled(plugin, spec.id)
        sources.append(
            {
                "id": spec.id,
                "name": spec.name,
                "enabled": enabled,
                "detail": details.get(spec.id, ""),
                "capabilities": list(spec.capabilities),
            }
        )
    return sources


def extra_feature_status(plugin: Any) -> dict[str, Any]:
    """非数据源类扩展能力（书架/订阅/猜番）的状态摘要，供 Dashboard 展示。"""
    summary = _summary(plugin)
    return {
        "shelf": {
            "enabled": bool(summary.get("bangumi_enabled", True)),
            "accounts": int(summary.get("bangumi_accounts") or 0),
            "entries": int(summary.get("shelf_entries") or 0),
        },
        "subscriptions": {
            "enabled": bool(summary.get("subscriptions_enabled", True)),
            "count": int(summary.get("subscription_count") or 0),
            "default_time": summary.get("digest_time") or "08:30",
        },
        "quiz": {"enabled": bool(summary.get("bangumi_enabled", True))},
    }


__all__ = [
    "PROVIDER_IDS",
    "PROVIDER_SPECS",
    "ProviderSpec",
    "dashboard_sources",
    "extra_feature_status",
    "provider_capabilities",
    "provider_enabled",
]
