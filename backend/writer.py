"""固定角色密钥独立保存，禁止复用参评模型凭据。"""

from . import vault
import time

import httpx
from fastapi import APIRouter, HTTPException

from .connections import remote
from .evaluation.fixed import Setup, read_key

router = APIRouter(prefix="/api/writer")
ID = "writer-flash"
_key = ""
_revision = 0


def restore_key():
    # 仅在服务启动时读取本角色凭据。
    global _key
    _key = vault.read(ID, status()["base_url"])


def status():
    # 前端只获得公开配置，不返回密钥
    return {
        "id": ID,
        "name": "出题模型",
        "provider": "DeepSeek",
        "model": "deepseek-flash",
        "base_url": "https://api.deepseek.com",
        "configured": bool(_key),
    }


def target():
    if not _key:
        raise HTTPException(400, "请配置出题模型密钥或选用其他模型")
    return dict(
        **status(),
        revision=_revision,
        timeout=120,
        tools=[],
        system="依据用户场景设计可独立核验的测试题。",
    )


async def send(agent, messages):
    # 中途换密钥后，已开始的多轮生成不能使用新凭据继续请求
    if agent.get("revision") != _revision or not agent.get("draft"):
        raise HTTPException(409, "出题配置已变化，请重新确认")
    # 重新构造官方地址，保留出题任务的长响应超时标记
    return await remote({**target(), "draft": True}, messages, [], _key)


@router.post("/save")
async def save(body: Setup):
    global _key, _revision
    value = read_key(body)
    if not value:
        raise HTTPException(400, "请填写出题模型密钥")
    # 系统保存成功后再更新运行中的连接。
    vault.save(ID, status()["base_url"], value)
    _key = value
    _revision += 1
    return status()


@router.post("/clear")
async def clear():
    global _key, _revision
    vault.save(ID, status()["base_url"], "")
    _key = ""
    _revision += 1
    return status()


@router.post("/test")
async def test(body: Setup):
    # 测试只发送短消息，不修改已保存的连接
    value = read_key(body) or _key
    if not value:
        raise HTTPException(400, "请先填写出题模型密钥")
    start = time.monotonic()
    try:
        msg, _ = await remote(
            status(), [{"role": "user", "content": "只回答 OK"}], [], value
        )
        if not (msg.get("content") or "").strip():
            raise ValueError()
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            400, f"DeepSeek 返回 HTTP {e.response.status_code}，请检查密钥和余额"
        ) from None
    except (
        httpx.HTTPError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
    ):
        raise HTTPException(400, "测试失败，请检查网络与接口状态") from None
    return {"ms": round((time.monotonic() - start) * 1000)}
