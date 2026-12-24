"""带代理支持、超时控制、并发限制与 TTL 缓存的 HTTP 客户端。"""

from __future__ import annotations

import asyncio
import json
import re
import time
import urllib.parse
from collections.abc import Mapping
from typing import Any

import aiohttp
from astrbot.api import logger

LOG_PREFIX = "[冻鳗]"

# aiohttp-socks 支持的 scheme 与 aiohttp 支持的 scheme
_SOCKS_SCHEMES = {"socks4", "socks4a", "socks5", "socks5h"}
_PLAIN_SCHEMES = {"http", "https"}


class HttpError(RuntimeError):
    """HTTP 请求失败。"""

    def __init__(self, message: str, *, status: int | None = None, url: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.url = url


def normalize_proxy(raw: Any) -> str | None:
    """规范化代理地址。

    - 空值 -> None（直连）
    - socks4a:// -> socks4://，socks5h:// -> socks5://
      （aiohttp-socks 的 socks5 默认由代理解析域名，即 socks5h 语义）
    - 缺少 scheme 时补 http://
    """
    if raw is None:
        return None
    proxy = str(raw).strip()
    if not proxy:
        return None
    # 注意：不能用 urlparse 的 scheme 是否为空来判断有无协议头——
    # Python 3.10 与 3.12 对 "127.0.0.1:7890" 这种裸 host:port 的解析结果不同。
    # 直接检查 "://" 才跨版本稳定。
    if "://" not in proxy:
        return f"http://{proxy}"
    parsed = urllib.parse.urlparse(proxy)
    if parsed.scheme in _SOCKS_SCHEMES:
        scheme = (
            "socks4"
            if parsed.scheme == "socks4a"
            else ("socks5" if parsed.scheme == "socks5h" else parsed.scheme)
        )
        netloc = parsed.netloc
        if not netloc and parsed.path:
            netloc = parsed.path
        return f"{scheme}://{netloc}"
    return proxy


def proxy_is_socks(proxy: str | None) -> bool:
    """判断代理是否为 SOCKS 协议。"""
    if not proxy:
        return False
    return urllib.parse.urlparse(proxy).scheme in {"socks4", "socks5"}


def decode_body(raw: bytes, content_type: str = "") -> tuple[Any, str]:
    """按 Content-Type 解析响应体，返回 (解析结果, 原始文本)。"""
    charset = "utf-8"
    lowered = (content_type or "").lower()
    if "charset=" in lowered:
        charset = lowered.split("charset=", 1)[1].split(";")[0].strip() or "utf-8"
    if charset in {"gb2312", "gbk", "gb18030"}:
        charset = "gb18030"
    try:
        text = raw.decode(charset, errors="replace")
    except LookupError:
        text = raw.decode("utf-8", errors="replace")

    if "json" in lowered:
        try:
            return json.loads(text), text
        except json.JSONDecodeError:
            return None, text
    return None, text


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def error_snippet(text: str, limit: int = 120) -> str:
    """把错误响应体压缩成一行可读文本。

    网关故障常返回整页 HTML（nginx 的 500/502 页面），直接塞进聊天会刷屏，
    因此先去标签、压空白、截断；实在没有可读内容时返回空串。
    """
    raw = _TAG_RE.sub(" ", text or "")
    raw = _WS_RE.sub(" ", raw).strip()
    # 常见网关页面的标题已由状态码表达，去掉无意义的重复措辞
    for noise in (
        "500 Internal Server Error",
        "502 Bad Gateway",
        "503 Service Temporarily Unavailable",
        "504 Gateway Time-out",
        "400 Bad Request",
        "403 Forbidden",
        "404 Not Found",
        "500内部服务器错误",
        "错误",
    ):
        raw = raw.replace(noise, " ")
    raw = _WS_RE.sub(" ", raw).strip(" -|·")
    return raw[:limit]


class _TTLCache:
    """极简 TTL 缓存（进程内）。"""

    def __init__(self, ttl: int, max_items: int = 512) -> None:
        self.ttl = max(0, int(ttl))
        self.max_items = max(16, int(max_items))
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Any:
        if self.ttl <= 0:
            return None
        async with self._lock:
            item = self._store.get(key)
            if not item:
                return None
            expire_at, value = item
            if expire_at < time.monotonic():
                self._store.pop(key, None)
                return None
            return value

    async def set(self, key: str, value: Any) -> None:
        if self.ttl <= 0 or value is None:
            return
        async with self._lock:
            if len(self._store) >= self.max_items:
                # 简单淘汰：按过期时间清理一批
                now = time.monotonic()
                expired = [k for k, (exp, _) in self._store.items() if exp < now]
                for key_name in expired:
                    self._store.pop(key_name, None)
                if len(self._store) >= self.max_items:
                    for key_name in list(self._store)[: self.max_items // 4]:
                        self._store.pop(key_name, None)
            self._store[key] = (time.monotonic() + self.ttl, value)


class HttpClient:
    """所有对外请求的统一入口。"""

    def __init__(
        self,
        *,
        proxy: str | None = None,
        timeout: int = 15,
        user_agent: str = "AstrBot-ACGN-Query/1.0",
        max_concurrent: int = 4,
        cache_ttl: int = 600,
        min_interval: float = 0.35,
        max_429_retries: int = 2,
    ) -> None:
        self.proxy = normalize_proxy(proxy)
        self.timeout = max(3, int(timeout))
        self.user_agent = user_agent.strip() or "AstrBot-ACGN-Query/1.0"
        self._semaphore = asyncio.Semaphore(max(1, int(max_concurrent)))
        self._cache = _TTLCache(cache_ttl)
        self._session: aiohttp.ClientSession | None = None
        self._session_lock = asyncio.Lock()
        self._socks_warned = False
        self._last_headers: dict[str, str] = {}
        # 同一 host 两次请求的最小间隔 + 429 重试次数
        self.min_interval = max(0.0, float(min_interval))
        self.max_429_retries = max(0, int(max_429_retries))
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._host_next_at: dict[str, float] = {}

    @property
    def last_headers(self) -> dict[str, str]:
        """最近一次响应的头部（只读副本）。"""
        return dict(self._last_headers)

    # ------------------------------------------------------------------ 会话
    async def _get_session(self) -> aiohttp.ClientSession:
        async with self._session_lock:
            if self._session is None or self._session.closed:
                timeout = aiohttp.ClientTimeout(total=self.timeout)
                headers = {
                    "User-Agent": self.user_agent,
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "zh-CN,zh;q=0.9,ja;q=0.8",
                }
                self._session = aiohttp.ClientSession(timeout=timeout, headers=headers)
            return self._session

    async def close(self) -> None:
        """释放连接池。"""
        async with self._session_lock:
            session, self._session = self._session, None
        if session is not None and not session.closed:
            try:
                await session.close()
            except Exception as exc:  # pragma: no cover - 关闭失败不影响主流程
                logger.debug(f"{LOG_PREFIX} 关闭 HTTP 会话失败: {exc}")

    def update_runtime(
        self,
        *,
        proxy: str | None = None,
        timeout: int | None = None,
        user_agent: str | None = None,
        max_concurrent: int | None = None,
        cache_ttl: int | None = None,
    ) -> None:
        """热更新运行参数（配置变更后调用）。"""
        self.proxy = normalize_proxy(proxy)
        if timeout:
            self.timeout = max(3, int(timeout))
        if user_agent is not None and str(user_agent).strip():
            self.user_agent = str(user_agent).strip()
        if max_concurrent:
            self._semaphore = asyncio.Semaphore(max(1, int(max_concurrent)))
        if cache_ttl is not None:
            self._cache = _TTLCache(cache_ttl)

    # ------------------------------------------------------------------ 请求
    async def _require_socks_support(self) -> None:
        if not proxy_is_socks(self.proxy):
            return
        try:
            import aiohttp_socks  # noqa: F401
        except ImportError as exc:
            if not self._socks_warned:
                self._socks_warned = True
                logger.error(
                    f"{LOG_PREFIX} 配置了 SOCKS 代理但未安装 aiohttp-socks，"
                    "请执行: pip install aiohttp-socks（或改用 http:// 代理）"
                )
            raise HttpError(
                "配置了 SOCKS 代理但缺少 aiohttp-socks 依赖，请改用 http:// 代理"
            ) from exc

    @staticmethod
    def _host_key(url: str) -> str:
        return (urllib.parse.urlparse(url).netloc or "").lower()

    async def _throttle(self, url: str) -> None:
        """按 host 保证两次请求之间至少间隔 ``min_interval`` 秒。"""
        if self.min_interval <= 0:
            return
        host = self._host_key(url)
        if not host:
            return
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        async with lock:
            wait = self._host_next_at.get(host, 0.0) - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._host_next_at[host] = time.monotonic() + self.min_interval

    @staticmethod
    def _retry_delay(headers: Mapping[str, str], attempt: int) -> float:
        """解析 429 的等待时间：优先 Retry-After，否则指数退避（1s/2s…）。"""
        raw = ""
        try:
            raw = str(headers.get("Retry-After") or "").strip()
            delay = float(raw) if raw else 0.0
        except (TypeError, ValueError):
            delay = 0.0
        if delay <= 0:
            delay = float(2 ** max(0, attempt - 1))
        return min(max(delay, 0.5), 30.0)

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
        cache_key: str | None = None,
        cache_ttl: int | None = None,
        expect_json: bool = True,
    ) -> Any:
        """发起请求并按需解析 JSON。

        返回 ``(parsed_json_or_None, text)`` 中的 parsed 部分；
        当 ``expect_json`` 为 False 时返回原始文本。
        """
        if cache_key:
            cached = await self._cache.get(cache_key)
            if cached is not None:
                return cached

        await self._require_socks_support()
        session = await self._get_session()

        attempts = 1 + self.max_429_retries
        retry_delay: float | None = None
        request_headers = {"User-Agent": self.user_agent}
        if headers:
            request_headers.update(dict(headers))
        for attempt in range(1, attempts + 1):
            await self._throttle(url)
            retry_delay = None
            try:
                async with (
                    self._semaphore,
                    session.request(
                        method=method.upper(),
                        url=url,
                        params=dict(params) if params else None,
                        json=json_body,
                        data=data,
                        headers=request_headers,
                        timeout=aiohttp.ClientTimeout(total=self.timeout),
                        proxy=self.proxy,
                    ) as response,
                ):
                    raw = await response.read()
                    content_type = response.headers.get("Content-Type", "")
                    self._last_headers = dict(response.headers)
                    parsed, text = decode_body(raw, content_type)
                    if response.status == 429 and attempt < attempts:
                        retry_delay = self._retry_delay(response.headers, attempt)
                    elif response.status >= 400:
                        snippet = error_snippet(text)
                        detail = f"HTTP {response.status}"
                        if snippet:
                            detail += f"（{snippet}）"
                        raise HttpError(detail, status=response.status, url=url)
            except HttpError:
                raise
            except asyncio.TimeoutError as exc:
                raise HttpError(f"请求超时（{self.timeout}s）: {url}", url=url) from exc
            except aiohttp.ClientError as exc:
                raise HttpError(f"网络错误: {type(exc).__name__}: {exc}", url=url) from exc

            if retry_delay is not None:
                logger.warning(
                    f"{LOG_PREFIX} 触发限流 HTTP 429，{retry_delay:.1f} 秒后重试"
                    f"（第 {attempt}/{attempts - 1} 次重试）: {url}"
                )
                await asyncio.sleep(retry_delay)
                continue
            break

        result: Any = parsed if expect_json else text
        if result is None and expect_json:
            snippet = error_snippet(text)
            shown = f"（{snippet}）" if snippet else ""
            raise HttpError(f"响应不是合法 JSON{shown}: {url}", url=url)

        if cache_key:
            await self._cache.set(cache_key, result)
        return result

    async def get_json(self, url: str, **kwargs: Any) -> Any:
        """GET 并返回 JSON。"""
        return await self.request("GET", url, **kwargs)

    async def post_json(self, url: str, **kwargs: Any) -> Any:
        """POST 并返回 JSON。"""
        return await self.request("POST", url, **kwargs)

    async def post_multipart(
        self,
        url: str,
        *,
        fields: Mapping[str, Any] | None = None,
        files: Mapping[str, tuple[str, bytes, str]] | None = None,
        **kwargs: Any,
    ) -> Any:
        """POST multipart/form-data（文件上传，例如 trace.moe 以图搜番）。

        ``files`` 值格式：``(filename, content_bytes, content_type)``。
        """
        form = aiohttp.FormData()
        for key, value in (fields or {}).items():
            form.add_field(key, str(value))
        for key, fileinfo in (files or {}).items():
            filename, content, content_type = fileinfo
            form.add_field(key, content, filename=filename, content_type=content_type)
        return await self.request("POST", url, data=form, **kwargs)

    async def get_text(self, url: str, **kwargs: Any) -> str:
        """GET 并返回文本。"""
        kwargs["expect_json"] = False
        return await self.request("GET", url, **kwargs)

    async def get_bytes(self, url: str, *, max_size: int = 8 * 1024 * 1024) -> bytes:
        """GET 并返回原始字节（用于下载图片等二进制内容）。

        ``max_size`` 用于防止误下载超大文件。

        注意：必须**分块累计**读取。``StreamReader.read(n)`` 只保证返回
        "至多 n 字节"，一次调用可能少读（实测导致 JPEG 尾部缺失、图片下半
        发白），因此这里用 ``iter_chunked`` 读到 EOF。
        """
        await self._require_socks_support()
        session = await self._get_session()
        await self._throttle(url)
        try:
            async with (
                self._semaphore,
                session.request(
                    method="GET",
                    url=url,
                    proxy=self.proxy,
                    headers={"User-Agent": self.user_agent},
                    timeout=aiohttp.ClientTimeout(total=self.timeout),
                ) as response,
            ):
                if response.status >= 400:
                    raise HttpError(f"HTTP {response.status}", status=response.status, url=url)
                chunks: list[bytes] = []
                total = 0
                async for chunk in response.content.iter_chunked(64 * 1024):
                    total += len(chunk)
                    if total > max_size:
                        raise HttpError(f"文件过大（>{max_size} 字节）: {url}", url=url)
                    chunks.append(chunk)
                data = b"".join(chunks)
        except HttpError:
            raise
        except asyncio.TimeoutError as exc:
            raise HttpError(f"下载超时（{self.timeout}s）: {url}", url=url) from exc
        except aiohttp.ClientError as exc:
            raise HttpError(f"下载失败: {type(exc).__name__}: {exc}", url=url) from exc

        if not data:
            raise HttpError(f"响应为空: {url}", url=url)
        return data
