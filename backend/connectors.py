"""以官方 MCP 客户端连接本机受信任的 stdio 进程，不接受网页提供的启动命令。"""

import sys, json, asyncio
from contextlib import asynccontextmanager
from .desk_files import ROOT


def registry():
    defaults = {
        "metrics": {
            "command": sys.executable,
            "args": [str(ROOT / "scripts/metrics_server.py")],
            "allow": ["evaluate_runs", "count_terms"],
            "bindings": {"evaluate_runs": "csv_text", "count_terms": "text"},
        }
    }
    path = ROOT / "data/mcp.json"
    if path.exists():
        # 可选配置出错时保留内置服务，避免阻断工作区和外部观察
        try:
            config = json.loads(path.read_text("utf-8-sig"))
        except (OSError, ValueError):
            config = {}
        for key, spec in config.items() if isinstance(config, dict) else []:
            if (
                not isinstance(spec, dict)
                or not isinstance(spec.get("command"), str)
                or not isinstance(spec.get("allow"), list)
            ):
                continue
            if key.isidentifier() and key != "metrics" and spec.get("allow"):
                defaults[key] = spec
    return defaults


@asynccontextmanager
async def connect(name):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    cfg = registry()[name]
    # 第三方服务需在本机配置明确授权，限定能发现和调用的工具
    params = StdioServerParameters(
        command=cfg["command"],
        args=cfg.get("args", []),
        cwd=str(ROOT),
        env={
            "PYTHONUTF8": "1",
            "TEMP": str(ROOT / ".cache"),
            "TMP": str(ROOT / ".cache"),
        },
    )
    async with stdio_client(params) as channels:
        async with ClientSession(*channels) as session:
            await session.initialize()
            tools = {
                t.name: t
                for t in (await session.list_tools()).tools
                if t.name in cfg["allow"]
            }
            yield session, tools


async def discover_tools(name):
    async with asyncio.timeout(35):
        async with connect(name) as (_, items):
            return [
                dict(
                    name=k,
                    description=(v.description or "")[:320],
                    schema=v.inputSchema,
                )
                for k, v in items.items()
            ]


async def invoke(session, tools, name, args):
    # 本地验证输入，不把错误或未授权的工具调用交给服务器
    if name not in tools:
        raise ValueError("工具未授权")
    from jsonschema import validate

    validate(args, tools[name].inputSchema)
    result = await asyncio.wait_for(session.call_tool(name, args), 30)
    value = "\n".join(item.text for item in result.content if item.type == "text")[
        :3500
    ]
    if result.isError or not value:
        raise ValueError("工具返回错误或没有文本结果")
    return value
