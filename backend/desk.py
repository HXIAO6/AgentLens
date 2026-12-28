"""工作区应用层。路由只负责授权、输入校验和调度，不拼接命令行。"""

import asyncio
from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from .desk_files import SAMPLE, index, snapshots
from .models import fresh, Case, uid
from .timeline import Timeline
from .connectors import discover_tools, registry, connect, invoke
from .codex_run import binary, run_codex
from .planner import run_plan
from .ollama import discover
from .analysis import clean


class Directory(BaseModel):
    directory: str = Field(max_length=500)


class Selected(BaseModel):
    path: str = Field(max_length=500)
    stamp: str


class Request(Directory):
    files: list[Selected] = Field(min_length=1, max_length=5)
    engine: Literal["Codex", "Ollama"]
    prompt: str = Field(min_length=1, max_length=1500)
    model: str = Field(default="", max_length=100)
    server: str = "metrics"
    tools: list[str] = Field(default_factory=list, max_length=8)
    confirm: bool = False


class ToolRequest(BaseModel):
    server: str
    name: str
    arguments: dict


def desk(runner, service):
    api = APIRouter(prefix="/api/desk")

    @api.get("")
    async def setup():
        return dict(sample=str(SAMPLE), codex=bool(binary()), servers=list(registry()))

    @api.post("/files")
    async def files(req: Directory):
        try:
            return await asyncio.to_thread(index, req.directory)
        except (ValueError, OSError):
            raise HTTPException(
                400, "目录不可用，请指定本机非隐藏文件夹，不能选择盘符根目录"
            )

    @api.get("/tools/{server}")
    async def tools(server: str):
        if server not in registry():
            raise HTTPException(404, "未注册的服务")
        try:
            return await discover_tools(server)
        except Exception:
            raise HTTPException(400, "MCP 发现失败，请检查本机服务配置")

    @api.post("/try")
    async def probe(req: ToolRequest):
        try:
            async with asyncio.timeout(45):
                async with connect(req.server) as (connection, items):
                    return clean(
                        await invoke(connection, items, req.name, req.arguments)
                    )
        except Exception:
            raise HTTPException(400, "请核对授权列表、输入 JSON 和工具返回")

    @api.post("/run")
    async def run(req: Request):
        cloud = req.engine == "Codex"
        if cloud and not req.confirm:
            raise HTTPException(400, "请确认将选中的文件摘录交给 Codex")
        if cloud and not binary():
            raise HTTPException(400, "未找到 Codex CLI")
        if not cloud and req.model not in [
            m["name"] for m in (await discover())["models"]
        ]:
            raise HTTPException(400, "请选择可用的 Ollama 模型")
        if (
            not cloud
            and req.tools
            and not set(req.tools)
            <= set(registry().get(req.server, {}).get("allow", []))
        ):
            raise HTTPException(400, "工具不在服务授权清单中")
        try:
            data = await asyncio.to_thread(snapshots, req.directory, req.files)
        except Exception:
            raise HTTPException(
                400,
                "文件无法读取或已变化，请重新扫描，确认使用未加密的文档或 UTF-8 文本",
            )
        if sum(k.startswith("desk-") for k in runner.jobs) >= 4:
            raise HTTPException(429, "同时最多排队四个工作区任务")
        if cloud and any(k.startswith("desk-c-") for k in runner.jobs):
            raise HTTPException(409, "已有 Codex 任务，请稍后再试")
        agent = dict(
            id="desk-" + req.engine,
            name="Codex CLI" if cloud else "本地规划器",
            model="Codex CLI 默认模型" if cloud else req.model,
            provider=req.engine,
            version=1,
            tools=[] if cloud else req.tools,
        )
        r = fresh(
            agent, Case(prompt=clean(req.prompt)).model_dump(), uid(), service.rules()
        )
        r.update(
            id=("desk-c-" if cloud else "desk-l-") + uid(),
            source="Codex" if cloud else "自主规划",
            managed=True,
            files=list(data),
            server=None if cloud else req.server,
        )

        async def work(t):
            if cloud:
                await run_codex(t, data)
            else:
                async with runner.local_slot:
                    await run_plan(t, data, req.server, req.tools)

        runner.submit(r, Timeline(r, runner.store).supervise(work))
        return r["id"]

    return api
