"""凭据按智能体和服务地址隔离。自定义地址不会继承其他服务或其他智能体的密钥。"""

import os
from . import vault
from urllib.parse import urlsplit
import httpx
from fastapi import HTTPException

PROVIDERS = {
    "DeepSeek": ("https://api.deepseek.com", "DEEPSEEK_API_KEY"),
    "Qwen": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "DASHSCOPE_API_KEY"),
    "兼容接口": (os.getenv("AGENTLENS_BASE_URL", ""), "AGENTLENS_API_KEY"),
}
KEYS = {}
AGENT_KEYS = {}


def secret(provider):
    return KEYS.get(provider) or os.getenv(PROVIDERS[provider][1], "")


def base_url(agent):
    provider = agent["provider"]
    raw = (agent.get("base_url") or PROVIDERS[provider][0]).strip().rstrip("/")
    try:
        parsed = urlsplit(raw)
        port = parsed.port
        valid = parsed.hostname and not (
            parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or chr(92) in raw
            or any(c.isspace() for c in raw)
        )
        if not valid or (
            parsed.scheme != "https"
            and not (
                parsed.scheme == "http"
                and parsed.hostname in ("127.0.0.1", "localhost", "::1")
            )
        ):
            raise ValueError()
        if parsed.port is not None and not port:
            raise ValueError()
    except ValueError:
        raise HTTPException(
            400, "接口地址须为 HTTPS 或本机 HTTP，不能包含密钥、查询串或账号"
        )
    return raw.removesuffix("/chat/completions")


def credentials(a, provided=""):
    if a["provider"] not in PROVIDERS:
        return ""
    url = base_url(a)
    if provided:
        return provided
    saved = AGENT_KEYS.get(a.get("id"))
    if saved and saved[:2] == (a["provider"], url):
        return saved[2]
    if url == PROVIDERS[a["provider"]][0].rstrip("/").removesuffix("/chat/completions"):
        return secret(a["provider"])
    return ""


def restore_keys(agents):
    # 仅恢复当前数据库登记的智能体；接口和角色必须同时匹配。
    AGENT_KEYS.clear()
    KEYS.clear()
    for provider, (url, _) in PROVIDERS.items():
        if url:
            KEYS[provider] = vault.read("provider/" + provider, url)
    for agent in agents:
        if agent["provider"] not in PROVIDERS:
            continue
        try:
            url = base_url(agent)
        except HTTPException:
            continue
        key = vault.read("agent/" + agent["id"], agent["provider"] + "|" + url)
        if key:
            AGENT_KEYS[agent["id"]] = (agent["provider"], url, key)


def forget(agent_id):
    # 清除系统凭据后再释放缓存，删除模型和手动清除共用同一入口。
    vault.save("agent/" + agent_id, "", "")
    AGENT_KEYS.pop(agent_id, None)


def remember(a, key):
    if a["provider"] not in PROVIDERS:
        forget(a["id"])
        return
    if key:
        url = base_url(a)
        vault.save("agent/" + a["id"], a["provider"] + "|" + url, key)
        AGENT_KEYS[a["id"]] = (a["provider"], url, key)
    elif a["id"] in AGENT_KEYS and AGENT_KEYS[a["id"]][:2] != (
        a["provider"],
        base_url(a),
    ):
        forget(a["id"])


async def remote(a, messages, definitions, key=None):
    # 请求目标与密钥绑定，不跟随跨地址重定向
    url = base_url(a)
    credential = credentials(a) if key is None else key
    if not credential and not url.startswith("http://"):
        raise HTTPException(400, "请在编辑智能体时填写 API 密钥")
    payload = {"model": a["model"], "messages": messages, "stream": False}
    if definitions:
        payload["tools"] = definitions
    # 连接仍限制为 45 秒，读取跟随单题上限。Runner 同时约束所有轮次的总耗时
    timeout = httpx.Timeout(45, read=min(a.get("timeout", 45), 120))
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        r = await client.post(
            url + "/chat/completions",
            json=payload,
            headers={"Authorization": "Bearer " + credential} if credential else {},
        )
        r.raise_for_status()
        data = r.json()
    return data["choices"][0]["message"], (data.get("usage") or {}).get("total_tokens")
