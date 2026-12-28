"""验证工作区白名单、真实进程通信和事件脱敏。"""

import asyncio
import json
import pytest
from backend.desk import Selected
from backend.desk_files import index, snapshots, SAMPLE
from backend.connectors import connect, invoke
from backend.codex_run import observe
from backend.timeline import Timeline


def test_selection():
    # 即使手动伪造网页请求，也不能跳过索引读取工作区外的内容
    items = [Selected(**row) for row in index(str(SAMPLE))]
    assert set(snapshots(str(SAMPLE), items)) == {"criteria.md", "runs.csv"}
    for name in ("../README.md", "runs.csv"):
        with pytest.raises(ValueError):
            snapshots(str(SAMPLE), [Selected(path=name, stamp="0")])
    with pytest.raises(ValueError):
        index(str(SAMPLE.anchor))


def test_metrics():
    async def verify():
        # 启动独立的 MCP 进程，验证实际协议和授权范围
        async with connect("metrics") as (session, tools):
            result = await invoke(
                session,
                tools,
                "evaluate_runs",
                {"csv_text": (SAMPLE / "runs.csv").read_text()},
            )
            groups = json.loads(result)
            assert groups["Atlas"]["pass_pct"] == 75
            assert groups["Birch"]["success_ms"] == 200
            with pytest.raises(ValueError):
                await invoke(session, tools, "unknown", {})

    asyncio.run(verify())


def test_observer():
    # 同一条命令的开始与结束只计一次工具调用
    class Memory:
        def put(self, *args):
            pass

    r = dict(source="Codex", events=[])
    t = Timeline(r, Memory())
    item = dict(
        type="command_execution",
        id="test",
        command="Get-Content sensitive.txt",
        aggregated_output="sensitive",
    )
    observe(t, dict(type="item.started", item=item))
    observe(t, dict(type="item.completed", item=item))
    observe(
        t, dict(type="item.completed", item=dict(type="reasoning", text="sensitive"))
    )
    assert "sensitive" not in str(r)
    assert len([e for e in r["events"] if e["type"] == "工具"]) == 1
    assert not r["pending"]
