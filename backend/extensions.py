"""声明式自定义工具。仅支持固定操作或已登记的 MCP 工具，不执行用户脚本。"""

import asyncio, json
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, Field
from .catalog import Tool, TOOLS, execute
from .connectors import registry, connect, invoke
from .analysis import clean

BUILTIN = frozenset(TOOLS)
CUSTOM = {}


class Definition(BaseModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,47}$")
    title: str = Field(min_length=1, max_length=50)
    hint: str = Field(min_length=1, max_length=260)
    sample: str = Field(min_length=1, max_length=3000)
    mode: Literal["替换文本", "提取 JSON 字段", "词典查询", "添加前后缀", "MCP"]
    first: str = Field(default="", max_length=3500)
    second: str = Field(default="", max_length=300)


def transform(d, value):
    # 字段路径只按键逐层取值，结果长度受限
    if d.mode == "替换文本":
        result = value.replace(d.first, d.second)
    elif d.mode == "添加前后缀":
        result = d.first + value + d.second
    elif d.mode == "词典查询":
        result = json.loads(d.first).get(value)
        if result is None:
            raise ValueError()
    else:
        result = json.loads(value)
        for name in d.first.split("."):
            if not isinstance(result, dict) or name not in result:
                raise ValueError()
            result = result[name]
    if not isinstance(result, str):
        result = json.dumps(result, ensure_ascii=False)
    if len(result) > 5000:
        raise ValueError()
    return result


def register(d):
    CUSTOM[d.id] = d
    TOOLS[d.id] = Tool(
        d.title, d.hint, lambda value: transform(d, value), ((d.sample, ""),)
    )


def restore(store):
    for k in list(CUSTOM):
        TOOLS.pop(k, None)
    CUSTOM.clear()
    for item in store.rows("custom_tools"):
        d = Definition.model_validate(item)
        if d.id not in BUILTIN:
            register(d)


def add(store, d, created):
    if d.id in TOOLS:
        raise HTTPException(409, "工具标识已存在，请换一个")
    if d.mode == "MCP":
        if d.second not in registry().get(d.first, {}).get("allow", []):
            raise HTTPException(400, "请先在本机登记并授权该工具")
        try:
            assert_object(d.sample)
        except ValueError:
            raise HTTPException(400, "MCP 示例应为 JSON 对象")
    else:
        try:
            if d.mode in ("替换文本", "提取 JSON 字段") and not d.first:
                raise ValueError()
            if d.mode == "词典查询":
                assert_object(d.first)
            transform(d, d.sample)
        except (TypeError, ValueError, RecursionError):
            raise HTTPException(400, "示例无法执行，请检查规则及输入")
    store.put("custom_tools", {**d.model_dump(), "created": created})
    register(d)
    return d.id


def assert_object(value):
    args = json.loads(value)
    if not isinstance(args, dict):
        raise ValueError()
    return args


async def invoke_tool(name, value, allowed):
    d = CUSTOM.get(name)
    if not d or d.mode != "MCP":
        return execute(name, value, allowed)
    if name not in allowed:
        return "未授权工具", "denied"
    if not isinstance(value, str) or len(value) > 5000:
        return "请输入 JSON 参数", "invalid"
    try:
        args = assert_object(value)
        async with asyncio.timeout(45):
            async with connect(d.first) as (session, tools):
                return clean(await invoke(session, tools, d.second, args)), "ok"
    except Exception:
        return "MCP 调用失败，请核对授权、参数和服务状态", "error"
