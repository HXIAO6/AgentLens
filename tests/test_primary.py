"""AI 主评只用固定判词回归，禁止测试触发真实推理。"""

import asyncio
import json
from types import SimpleNamespace

from backend.evaluation import primary
from backend.evaluation.engine import evaluate
from backend.evaluation.grading import Grade, packet, verify


def sample():
    return {
        "id": "1",
        "batch": "s",
        "case": {
            "prompt": "只输出数字",
            "expected": "4",
            "mode": "数值",
            "criteria": {"output": "数字"},
        },
        "agent": {"model": "hidden"},
        "events": [],
        "answer": "4",
        "status": "完成",
        "position": 1,
        "aiRequired": True,
    }


def test_all_rows_require_ai():
    r = sample()
    assert evaluate(r)["score"] is None
    # 即使规则全通过也要使用裁判的分档，不能直接给一百分
    r["aiGrade"] = {"answer": 3, "tool": 0, "instruction": 4, "uncertain": False}
    assert evaluate(r)["score"] == 80
    r["aiGrade"]["uncertain"] = True
    assert evaluate(r)["comparisonScore"] is None


def test_blind_trajectory():
    r = sample()
    r["events"] = [
        {"type": "模型", "output": "secret"},
        {"type": "工具", "name": "mean", "input": "3,5", "status": "ok", "output": "4"},
    ]
    ev = evaluate(r, facts_only=True)
    body = packet(r, ev)
    assert "hidden" not in body and "secret" not in body and "mean" in body
    bad = Grade(
        answer=4,
        tool=0,
        instruction=4,
        uncertain=False,
        process="未调用工具",
        why="正确回答",
    )
    assert verify(bad, ev, r["events"])
    assert json.loads(body)["工具轨迹"][0]["轮次"] == 1


def test_model_selection():
    assert primary.choose(["qwen3.5:4b", "qwen3:8b"], set()) == "qwen3:8b"
    assert primary.choose(["qwen2.5:7b", "qwen3:8b"], {"QWEN3:8B"}) is None


def test_same_answer_different_tool(monkeypatch):
    a, b = sample(), sample()
    b.update(
        id="2",
        events=[
            {
                "type": "工具",
                "name": "mean",
                "input": "3,5",
                "status": "ok",
                "output": "4",
            }
        ],
    )
    memory = {"1": a, "2": b}
    store = SimpleNamespace(
        rows=lambda _: list(memory.values()),
        get=lambda _, k: memory[k],
        put=lambda _, r: memory.update({r["id"]: r}),
    )
    runner = primary.PrimaryJudge(
        store, SimpleNamespace(local_slot=asyncio.Semaphore(1))
    )
    runner.states["s"] = {"done": 0}

    async def models():
        return ["qwen3:8b"]

    async def assess(row, *args):
        return {
            "answer": 4,
            "tool": 4,
            "instruction": 4,
            "uncertain": False,
            "process": str(len(row["events"])),
        }

    monkeypatch.setattr(primary, "judges", models)
    monkeypatch.setattr(primary, "assess", assess)
    asyncio.run(runner.run("s"))
    assert a["aiGrade"]["process"] != b["aiGrade"]["process"]


def test_resume_after_unrelated_errors(monkeypatch):
    # 三道独立坏响应也不能阻断后面的题。补评不得重发已判定的回答
    from backend.evaluation import retry

    async def skip(_):
        pass

    monkeypatch.setattr(retry.asyncio, "sleep", skip)
    mem = {i: dict(sample(), id=i, position=i, answer=str(i)) for i in range(1, 6)}
    store = SimpleNamespace(
        rows=lambda _: list(mem.values()),
        get=lambda _, k: mem[k],
        put=lambda _, r: mem.update({r["id"]: r}),
    )
    judge = primary.PrimaryJudge(
        store, SimpleNamespace(local_slot=asyncio.Semaphore(1))
    )

    async def models():
        return ["qwen3:test"]

    calls = []

    async def grade(r, *args):
        calls.append(r["id"])
        if r["id"] < 4 or calls.count(4) == 1:
            raise ValueError("错误正文不得出现在状态中")
        return {"answer": 4}

    monkeypatch.setattr(primary, "judges", models)
    monkeypatch.setattr(primary, "assess", grade)
    judge.states["s"] = {"done": 0}
    asyncio.run(judge.run("s"))
    assert judge.states["s"]["done"] == 2 and judge.states["s"]["retries"] == 7
    assert len(judge.states["s"]["issues"]) == 3 and "错误正文" not in str(judge.states)
    assert "judgeIssue" in mem[1]

    async def repair(r, *args):
        assert r["id"] < 4
        return {"answer": 3}

    monkeypatch.setattr(primary, "assess", repair)
    judge.states["s"] = {"done": 0}
    asyncio.run(judge.run("s"))
    assert judge.states["s"]["done"] == 3 and "judgeIssue" not in mem[1]
    assert mem[5]["aiGrade"]["answer"] == 4


def test_no_auth_retry():
    # 身份认证失败不能消耗多次重试机会
    import httpx, pytest
    from backend.evaluation.retry import retry

    state = {}

    async def fail():
        raise httpx.HTTPStatusError(
            "denied",
            request=httpx.Request("POST", "https://example.invalid"),
            response=httpx.Response(401),
        )

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(retry(fail, state))
    assert not state


def test_uncertain_rechecked_once(monkeypatch):
    # 第一次存疑触发一次独立审题；第二次仍存疑时不能编造分数
    from backend.evaluation import grading

    for unresolved in (False, True):
        row = sample()
        facts = evaluate(row, facts_only=True)
        requests = []

        async def fake(model, content, cloud):
            requests.append(json.loads(content))
            return Grade(
                answer=4,
                tool=0,
                instruction=4,
                process="未调用工具",
                why="参考答案一致",
                uncertain=len(requests) == 1 or unresolved,
            )

        monkeypatch.setattr(grading, "request_grade", fake)
        row["aiGrade"] = asyncio.run(grading.assess(row, facts, "fixture"))
        assert len(requests) == 2 and requests[1]["原任务"] == requests[0]
        assert row["aiGrade"]["rechecked"]
        assert evaluate(row)["score"] == (None if unresolved else 100)
        assert primary.needs_grade(row) is unresolved
        row["manual"] = False
        assert not primary.needs_grade(row)


def test_legacy_alias_diagnosis():
    # 旧版工具不认等价别名时区分环境问题与模型真实传错仓号
    from backend.benchmark.catalog import build
    from backend.evaluation.grading import legacy_warehouse_issue

    row = sample()
    row["case"] = build("t5", 2026, False, "验证", "2.1").model_dump()
    row["aiGrade"] = {"uncertain": True}
    event = {"type": "工具", "name": "stock", "status": "invalid"}
    row["events"] = [event]
    for label, valid in [("E仓", True), ("F仓", False)]:
        event["input"] = json.dumps({"warehouse": label, "sku": "S9"})
        assert bool(legacy_warehouse_issue(row)) is valid
        assert primary.needs_grade(row) is not valid
