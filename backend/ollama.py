"""本机 Ollama 适配器。禁止代理、重定向及云模型，密钥不参与本地请求。"""

import json
import httpx
from .catalog import TOOLS

URL = "http://127.0.0.1:11434"


class LocalError(Exception):
    """仅传递本地定义的排障提示，不透传服务端原始响应。"""


async def discover():
    # 读取元数据，不因扫描模型而占用显存
    async with httpx.AsyncClient(base_url=URL, trust_env=False, timeout=4) as c:
        try:
            tags = await c.get("/api/tags")
            tags.raise_for_status()
            models = []
            for tag in tags.json()["models"]:
                name = tag["name"]
                if tag.get("remote_host") or name.endswith(("-cloud", ":cloud")):
                    continue
                info = await c.post("/api/show", json={"model": name})
                if info.is_error:
                    continue
                data = info.json()
                caps = data.get("capabilities", [])
                if not data.get("remote_host") and {"completion", "tools"} <= set(caps):
                    models.append(
                        dict(
                            name=name,
                            size=round(tag["size"] / 1e9, 1),
                            thinking="thinking" in caps,
                        )
                    )
            return dict(connected=True, models=sorted(models, key=lambda m: m["size"]))
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            return dict(connected=False, models=[])


def native_messages(messages):
    # OpenAI 风格的字符串参数需转换成 Ollama 的结构化对象，工具响应按名称配对
    converted = []
    names = {}
    for m in messages:
        item = {"role": m["role"], "content": m.get("content") or ""}
        if m.get("tool_calls"):
            item["tool_calls"] = []
            for call in m["tool_calls"]:
                f = call["function"]
                names[call["id"]] = f["name"]
                item["tool_calls"].append(
                    {
                        "function": {
                            "name": f["name"],
                            "arguments": json.loads(f["arguments"]),
                        }
                    }
                )
        if m["role"] == "tool":
            item["tool_name"] = names[m["tool_call_id"]]
        converted.append(item)
    return converted


async def complete_local(agent, messages, tools):
    # 使用相同的工具定义，模型决定调用哪种工具，后端仍执行白名单校验
    payload = dict(
        model=agent["model"],
        messages=native_messages(messages),
        stream=False,
        think=False,
        options={"temperature": 0, "num_ctx": 4096, "num_predict": 512},
    )
    # 报告需要比短答案更长的输出，普通能力对比仍保持原有采样限制
    # 批量拟题需要完整 JSON，单独增加输出长度
    if agent.get("draft"):
        payload["options"].update(num_ctx=8192, num_predict=3500)
    if agent.get("id") == "research":
        payload["options"].update(num_ctx=8192, num_predict=1536)
    if tools:
        payload["tools"] = definitions(tools, agent.get("lab", False))
    async with httpx.AsyncClient(base_url=URL, trust_env=False, timeout=160) as c:
        try:
            res = await c.post("/api/chat", json=payload)
            res.raise_for_status()
            data = res.json()
            if data.get("done_reason") == "length":
                raise LocalError("本地模型输出达到长度限制，请缩短任务后重试")
            msg = data["message"]
            calls = []
            for i, call in enumerate(msg.get("tool_calls") or []):
                fn = call["function"]
                calls.append(
                    dict(
                        id=f"local_{len(messages)}_{i}",
                        type="function",
                        function=dict(
                            name=fn["name"],
                            arguments=json.dumps(fn["arguments"], ensure_ascii=False),
                        ),
                    )
                )
            tokens = (
                data["prompt_eval_count"] + data["eval_count"]
                if "prompt_eval_count" in data and "eval_count" in data
                else None
            )
            if not calls and not msg.get("content"):
                raise LocalError("模型未返回答案或工具调用")
            return dict(
                role="assistant", content=msg.get("content", ""), tool_calls=calls
            ), tokens
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise LocalError("Ollama 请求失败，请检查本地服务、模型及剩余显存") from exc


def definitions(tools, lab=False):
    # 同名工具也只从模拟注册表读取
    if lab:
        from .benchmark.sandbox import definitions as simulated

        return simulated(tools)
    return [
        {
            "type": "function",
            "function": {
                "name": k,
                "description": TOOLS[k].title + "。" + TOOLS[k].hint,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "value": {
                            "type": "string",
                            "description": "工具输入，示例 " + TOOLS[k].samples[0][0],
                        }
                    },
                    "required": ["value"],
                    "additionalProperties": False,
                },
            },
        }
        for k in tools
    ]
