"""场景组卷协议、补齐、参考答案与执行隔离测试，全部使用模拟接口。"""

import asyncio
import json
from types import SimpleNamespace

import pytest

from backend.evaluation.engine import evaluate
from backend.evaluation.grading import aggregate, packet
from backend.models import Case
from backend.scenarios import Request, compose, setup


def item(aspect, n):
    return {
        "aspect": aspect,
        "focus": "金额核对",
        "prompt": f"核算 {n} 加 10 等于多少，仅输出数字",
        "expected": str(n + 10),
        "mode": "数值",
        "keypoint": "只计算给出的两笔",
        "requirement": "仅输出一个数字",
    }


def generate(rounds):
    async def provider(agent, messages, tools):
        assert not tools and agent["draft"]
        assert "智能体自有提示词" not in str(messages)
        if "审核员" in messages[0]["content"]:
            return {
                "content": json.dumps(
                    [
                        {"id": x["id"], "ok": True, "reason": "已核实"}
                        for x in json.loads(messages[1]["content"])
                    ]
                )
            }, 10
        return {"content": json.dumps(rounds.pop(0), ensure_ascii=False)}, 20

    runner = SimpleNamespace(provider=provider, slots=asyncio.Semaphore(1))
    req = Request(
        agent="a",
        goal="核对报销金额与例外情况",
        suite="差旅核对",
        count=3,
        aspects=["常规任务", "边界条件"],
    )
    return asyncio.run(
        compose(
            req,
            {"provider": "DeepSeek", "timeout": 2, "system": "智能体自有提示词"},
            runner,
        )
    )


def test_fill_and_grade():
    first = item("常规任务", 1)
    result = generate(
        [
            [first, first, dict(item("边界条件", 2), expected="NaN")],
            [item("边界条件", 2), item("常规任务", 3)],
        ]
    )
    assert (
        result["attempts"] == 3 and len(result["cases"]) == 3 and not result["warning"]
    )
    cases = [Case.model_validate(c) for c in result["cases"]]
    actor = {"id": "a", "provider": "DeepSeek", "tools": ["real"], "system": "个性化"}
    target = setup(cases, [actor])[0]
    assert (
        not target["tools"]
        and target["system"] != actor["system"]
        and actor["tools"] == ["real"]
    )
    row = {
        "case": result["cases"][0],
        "status": "完成",
        "answer": "11",
        "events": [],
        "aiRequired": True,
        "scoring": "adaptive",
    }
    ev = evaluate(row, facts_only=True)
    assert "只计算给出的两笔" in packet(row, ev)
    verdict = aggregate(
        json.dumps(
            {
                "marks": [4, 4, 0],
                "uncertain": False,
                "why": "合计正确",
                "process": "未调用工具",
            }
        ),
        ev["items"],
    )
    row["aiGrade"] = verdict.model_dump()
    assert evaluate(row)["score"] == 75
    with pytest.raises(Exception, match="单独评测"):
        setup([cases[0], Case(prompt="其他")], [actor])


def test_partial_and_no_tool_injection():
    # 输出缺项时不得假称已完成或把模型指定的工具存为授权
    result = generate([[dict(item("常规任务", 0), tool="unsafe", id="spoof")], []])
    assert result["warning"] and len(result["cases"]) == 1
    assert not result["cases"][0]["tool"] and "id" not in result["cases"][0]
    with pytest.raises(ValueError):
        Case.model_validate(dict(result["cases"][0], tool="anything"))
    with pytest.raises(ValueError):
        Case.model_validate(dict(result["cases"][0], mode="JSON", expected="{bad}"))


def test_unstated_format_and_interruption():
    # 即使模拟审核全部通过，也不能按未声明的格式要求自动开测
    hidden = dict(item("常规任务", 1), mode="JSON", expected={"value": 11})
    result = generate([[hidden, item("边界条件", 2), item("常规任务", 3)]])
    assert "JSON" in result["cases"][0]["issue"] and result["warning"]
    assert "issue" not in result["cases"][1]
    # 第二次请求没有可用响应，已生成的草稿需明确标记
    broken = generate([[item("常规任务", 1)]])
    assert "尚未审题" in broken["cases"][0]["issue"]


def test_interrupted_drafts_resume(monkeypatch):
    # 前两组生成十题，第三组连续超时。续审只发送这十题，不再调出题接口
    from backend.scenarios import review_drafts

    async def skip_delay(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", skip_delay)
    calls = []

    async def provider(agent, messages, tools):
        body = json.loads(messages[1]["content"])
        if "审核员" in messages[0]["content"]:
            calls.append("审")
            return {
                "content": json.dumps(
                    [{"id": r["id"], "ok": True, "reason": "通过"} for r in body]
                )
            }, 1
        calls.append("出")
        if len(calls) > 2:
            raise TimeoutError("不应显示内部信息")
        return {
            "content": json.dumps(
                [item("常规任务", 10 * len(calls) + n) for n in range(5)]
            )
        }, 1

    runner = SimpleNamespace(provider=provider, slots=asyncio.Semaphore(1))
    agent = {"provider": "DeepSeek", "timeout": 2}
    req = Request(
        agent="a", goal="生成差旅核对题", suite="示例", count=15, aspects=["常规任务"]
    )
    result = asyncio.run(compose(req, agent, runner))
    assert len(result["cases"]) == 10 and result["retries"] == 1
    assert "超时" in result["warning"] and "内部" not in result["warning"]
    assert all(c["pendingAudit"] for c in result["cases"])
    resumed = asyncio.run(review_drafts(result["cases"], agent, runner))
    assert not resumed["warning"] and calls == ["出"] * 4 + ["审"] * 4
    assert all("issue" not in c and "pendingAudit" not in c for c in resumed["cases"])


def test_writer_auth_not_retried():
    # 密钥和余额异常立即停止，错误信息不包含上游原文
    import httpx
    from backend.scenarios import failure_reason

    for code in (401, 402, 403, 429, 503):
        exc = httpx.HTTPStatusError(
            "secret",
            request=httpx.Request("POST", "https://example.invalid"),
            response=httpx.Response(code),
        )
        reason, retry = failure_reason(exc)
        assert str(code) in reason and "secret" not in reason
        assert retry == (code in (429, 503))
