"""判分重试与脱敏错误分类。每条回答单独处理，失败原因不记录请求正文或密钥。"""

import asyncio
import httpx
from fastapi import HTTPException


def classify(error):
    # 返回面向用户的解释、能否重试、是否为整批连接问题
    if isinstance(error, httpx.HTTPStatusError):
        code = error.response.status_code
        if code in (401, 403):
            return "裁判密钥或权限异常", False, True
        if code == 402:
            return "裁判余额不足", False, True
        if code == 429:
            return "裁判接口限流", True, False
        return f"裁判接口 HTTP {code}", code == 408 or code >= 500, False
    if isinstance(error, httpx.TimeoutException):
        return "裁判请求超时", True, False
    if isinstance(error, httpx.TransportError):
        return "裁判网络连接异常", True, False
    if isinstance(error, HTTPException):
        return "裁判配置已变更，请重新确认", False, True
    if isinstance(error, ValueError) and str(error) == "证据过长":
        return "评分证据超出长度限制", False, False
    return "裁判返回格式或评分项不完整", True, False


async def retry(operation, state):
    # 单次判分最多补试两次，限流时遵守短等待提示，长等待交由用户稍后补评
    for attempt in range(3):
        try:
            return await operation()
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            IndexError,
            httpx.HTTPError,
            HTTPException,
        ) as exc:
            _, again, _ = classify(exc)
            if not again or attempt == 2:
                raise
            delay = 2**attempt
            if isinstance(exc, httpx.HTTPStatusError):
                wait = exc.response.headers.get("retry-after")
                if wait:
                    if not wait.isdecimal() or len(wait) > 3 or int(wait) > 12:
                        raise
                    delay = max(delay, int(wait))
            state["retries"] = state.get("retries", 0) + 1
            await asyncio.sleep(delay)
