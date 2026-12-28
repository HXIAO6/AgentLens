"""固定裁判独立于智能体库，密钥仅在服务进程内保存，不复用参评者凭据。"""

import time
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, SecretStr
from ..connections import remote

router = APIRouter(prefix="/api/judge")
ID = "fixed-flash"
MODEL = "deepseek-flash"
URL = "https://api.deepseek.com"
_key = ""
_revision = 0


class Setup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: SecretStr = SecretStr("")


def status():
    return dict(id=ID, model=MODEL, base_url=URL, configured=bool(_key))


def target(key, entrants):
    if key != ID or not _key:
        raise HTTPException(400, "请在智能体配置中设置裁判模型的专用密钥")
    # 允许同款模型参评。仍只由固定裁判读取专用密钥，前端确认时提示潜在偏差。
    return dict(**status(), provider="DeepSeek", revision=_revision)


async def send(snapshot, messages):
    # 每次发送包括重审都核对连接版本，防止中途换密钥后继续计费
    live = target(ID, [])
    if snapshot != live:
        raise HTTPException(409, "裁判连接已变更，请重新确认")
    return await remote(live, messages, [], _key)


def read_key(body):
    value = body.api_key.get_secret_value().strip()
    if len(value) > 512 or any(not 33 <= ord(c) <= 126 for c in value):
        raise HTTPException(400, "请检查密钥格式")
    return value


@router.post("/save")
async def save(body: Setup):
    global _key, _revision
    value = read_key(body)
    if not value:
        raise HTTPException(400, "请填写裁判密钥")
    _key = value
    _revision += 1
    return status()


@router.post("/clear")
async def clear():
    global _key, _revision
    _key = ""
    _revision += 1
    return status()


@router.post("/test")
async def test(body: Setup):
    # 只发送固定测试短句，不发送用户题目，也不改变已保存的密钥
    value = read_key(body) or _key
    if not value:
        raise HTTPException(400, "请先填写密钥")
    start = time.monotonic()
    try:
        msg, _ = await remote(
            dict(**status(), provider="DeepSeek"),
            [{"role": "user", "content": "只回答 OK"}],
            [],
            value,
        )
        if not (msg.get("content") or "").strip():
            raise ValueError()
    except httpx.HTTPStatusError as err:
        raise HTTPException(
            400, f"DeepSeek 返回 HTTP {err.response.status_code}，请检查密钥和余额"
        ) from None
    except Exception:
        raise HTTPException(400, "测试失败，请检查网络与接口状态") from None
    return {"ms": round((time.monotonic() - start) * 1000)}
