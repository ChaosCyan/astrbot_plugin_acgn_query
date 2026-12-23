"""核心模块：HTTP 客户端与两个数据源客户端。"""

from .bangumi import BangumiClient
from .http import HttpClient, HttpError, normalize_proxy
from .moegirl import MoegirlClient
from .utils import normalize, truncate

__all__ = [
    "BangumiClient",
    "HttpClient",
    "HttpError",
    "MoegirlClient",
    "normalize",
    "normalize_proxy",
    "truncate",
]
