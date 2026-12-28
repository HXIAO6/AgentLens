"""用固定样本校验生成、分轮轨迹和盲测边界，不请求真实模型。"""

import asyncio
import json

import pytest
from fastapi import HTTPException

from backend.abilities import FAULT, SKILLS, TOOLS, Blueprint, generate, standardize
from backend.catalog import execute
from backend.evaluation.engine import evaluate
from backend.models import Case, defaults, fresh
from backend.runner import Runner
from backend.store import SQLStore


def bank(seed=2026):
    return generate(Blueprint(skills=list(SKILLS), depth=3, seed=seed))


def successful(c):
    # 使用真实工具重放路径，输出由工具计算，避免只比较题库里的同一个值
    events = []
    result = c.expected
    for i, (name, value) in enumerate(c.probe.route):
        result, status = execute(name, value, TOOLS)
        assert status == "ok"
        if c.probe.skill == "异常恢复" and c.probe.variant == "B" and not i:
            result, status = FAULT, "error"
        events.extend(
            [
                {"type": "模型"},
                {
                    "type": "工具",
                    "name": name,
                    "input": value,
                    "output": result,
                    "status": status,
                },
            ]
        )
    return {
        "case": c.model_dump(),
        "events": events,
        "answer": result,
        "status": "完成",
    }


@pytest.mark.parametrize("seed", [1, 2026, 999999])
def test_bank(seed):
    rows = bank(seed)
    assert len(rows) == 30 and rows == bank(seed)
    for a, b in zip(rows[::2], rows[1::2]):
        assert a.probe.title == b.probe.title
        if a.probe.skill == "异常恢复":
            assert a.prompt == b.prompt and a.expected == b.expected
        else:
            assert a.prompt != b.prompt and a.expected != b.expected
    for c in rows:
        assert evaluate(successful(c))["label"] == "全部达标"
        assert Case.model_validate_json(c.model_dump_json()) == c
    assert bank(2026)[0].expected == "10" and bank(2026)[1].expected == "2"


def test_protocol():
    a = {
        "id": "m",
        "provider": "Ollama",
        "name": "测试",
        "tools": TOOLS + ["custom"],
        "system": "旧指令",
    }
    rows = bank()
    new = standardize(rows, [a])[0]
    assert (
        new["tools"] == TOOLS
        and a["system"] == "旧指令"
        and new["system"] != a["system"]
    )
    with pytest.raises(HTTPException):
        standardize(rows, [{**a, "tools": []}])
    with pytest.raises(HTTPException):
        standardize(rows + [Case(prompt="混用")], [a])
    rows[0].expected = "伪造"
    with pytest.raises(HTTPException):
        standardize(rows, [a])


def test_false_success():
    # 直接猜对最终数字、在同轮并行发起依赖调用、传错参数都不能拿到完整分
    sample = successful(bank()[6])
    sample["events"].pop(2)
    assert evaluate(sample)["label"] == "部分达标"
    sample = successful(bank()[7])
    sample["events"][-1]["input"] = "0"
    assert evaluate(sample)["parts"]["tool"]["state"] == "未通过"
    sample = successful(bank()[9])
    sample["events"].clear()
    assert evaluate(sample)["recovery"] == "未触发超时"


def test_runner_recovery(tmp_path):
    store = SQLStore(f"sqlite:///{tmp_path / 'abilities.db'}")
    c = bank()[9]
    name, value = c.probe.route[0]

    # 同一个题面必须先看到超时、再成功，标准答案与验收条件不会发给模型
    async def provider(agent, messages, tools):
        if len(messages) == 2:
            assert messages[-1]["content"] == c.prompt
        if len(messages) == 6:
            assert messages[-1]["content"] == c.expected
            return {"content": c.expected}, 10
        if len(messages) == 4:
            assert messages[-1]["content"] == FAULT
        call = {
            "id": str(len(messages)),
            "function": {"name": name, "arguments": json.dumps({"value": value})},
        }
        return {"tool_calls": [call]}, 10

    agent = standardize(
        [c],
        [
            {
                "id": "m",
                "name": "模拟",
                "tools": TOOLS,
                "provider": "Ollama",
                "model": "local",
            }
        ],
    )[0]
    run = fresh(agent, c.model_dump(), "trial", defaults())
    try:
        asyncio.run(Runner(store, provider).run(run))
        assert run["passed"] and run["evaluation"]["recovery"] == "已恢复"
        assert run["tokens"] == 30
    finally:
        store.engine.dispose()
