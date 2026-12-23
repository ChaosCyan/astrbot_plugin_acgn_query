"""错误日志辅助：统一把用户可见的失败写入 AstrBot 日志。"""

from __future__ import annotations

from astrbot.api import logger

from ..constants import LOG_PREFIX
from .http import HttpError


def log_failure(what: str, exc: BaseException) -> None:
    """在给用户返回错误提示的同时写入 AstrBot 日志。

    - ``HttpError``（超时 / 网关 / 接口错误等预期内失败）：黄色 ``warning``；
    - 其它异常（代码 bug 等未预期错误）：红色 ``error``，并附完整堆栈。
    """
    if isinstance(exc, HttpError):
        logger.warning(f"{LOG_PREFIX} {what}失败: {type(exc).__name__}: {exc}")
    else:
        logger.error(f"{LOG_PREFIX} {what}异常: {type(exc).__name__}: {exc}", exc_info=True)
