"""本机模型的协议和故障分支回归测试，全程不需要网络或真实推理。"""

import asyncio, json
import httpx
from backend import ollama


def fake(monkeypatch, handler):
    # 模拟本地端点，检查程序不会使用网络代理或改向云服务
    original = httpx.AsyncClient

    def client(**kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["base_url"] == "http://127.0.0.1:11434"
        return original(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(ollama.httpx, "AsyncClient", client)


def test_down(monkeypatch):
    def unavailable(req):
        raise httpx.ConnectError("offline")

    fake(monkeypatch, unavailable)
    assert asyncio.run(ollama.discover()) == {"connected": False, "models": []}


def test_filter(monkeypatch):
    def handle(req):
        if req.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": k, "size": 1000000000}
                        for k in ["chat", "vector", "remote:cloud", "no-tools"]
                    ]
                },
            )
        name = json.loads(req.content)["model"]
        assert name != "remote:cloud"
        caps = {
            "chat": ["completion", "tools"],
            "vector": ["embedding"],
            "no-tools": ["completion"],
        }
        return httpx.Response(200, json={"capabilities": caps[name]})

    fake(monkeypatch, handle)
    assert [m["name"] for m in asyncio.run(ollama.discover())["models"]] == ["chat"]


def test_two_calls(monkeypatch):
    def handle(req):
        assert not req.headers.get("authorization")
        data = json.loads(req.content)
        assert data["model"] == "local" and not data["stream"]
        msg = {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "mean", "arguments": {"value": "1,3"}}}
            ],
        }
        return httpx.Response(
            200, json={"message": msg, "prompt_eval_count": 100, "eval_count": 7}
        )

    fake(monkeypatch, handle)
    msg, usage = asyncio.run(ollama.complete_local({"model": "local"}, [], ["mean"]))
    assert usage == 107
    tool = {"role": "tool", "tool_call_id": msg["tool_calls"][0]["id"], "content": "2"}
    converted = ollama.native_messages([msg, tool])
    assert converted[-1]["tool_name"] == "mean"
    assert converted[0]["tool_calls"][0]["function"]["arguments"] == {"value": "1,3"}
