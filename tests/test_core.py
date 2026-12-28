"""覆盖本地执行、工具授权、统计规则和模拟模型循环。"""

import asyncio
import pytest
from backend.catalog import TOOLS, execute
from backend.models import fresh, defaults, Agent, Case
from backend.analysis import analyze, clean, judge
from backend.runner import Runner
from backend.store import SQLStore


@pytest.mark.parametrize(
    "tool,value,expected", [(k, v, w) for k, t in TOOLS.items() for v, w in t.samples]
)
def test_sample(tool, value, expected):
    assert execute(tool, value, [tool]) == (expected, "ok")


def test_guard():
    assert execute("mean", "1,2", [])[1] == "denied"
    assert execute("calculate", "abs(1)", ["calculate"])[1] == "invalid"
    assert "secret" not in clean("password=secret")


def test_rules():
    r = fresh({"provider": "离线"}, Case(prompt="x").model_dump(), "", defaults())
    r.update(events=[dict(type="工具", name="x", input="?", status="invalid")] * 3)
    assert len(analyze(r, defaults())["alerts"]) == 3
    assert judge(r) is None


def test_model():
    # 假服务只模拟通用接口，不接触真实账号
    async def provider(a, m, t):
        if len(m) == 2:
            return {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "1",
                        "function": {"name": "mean", "arguments": '{"value":"1,3"}'},
                    }
                ],
            }, 7
        assert m[-1]["content"] == "2"
        return {"content": "2"}, 4

    db = SQLStore("sqlite://")
    r = fresh(
        Agent(name="测试", provider="Qwen").model_dump(),
        Case(prompt="平均", expected="2").model_dump(),
        "",
        defaults(),
    )
    asyncio.run(Runner(db, provider).run(r))
    saved = db.get("runs", r["id"])
    assert saved["passed"] and saved["tokens"] == 11
    assert saved["events"][2]["type"] == "工具"
