"""以固定样本检验评分约束，裁判调用使用替身，不发送真实数据。"""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.evaluation import adjudication as judge
from backend.evaluation.engine import evaluate
from backend.evaluation.results import card
from backend.evaluation.summary import summarize


def row(text="A.快乐", model="m1"):
    # 两份记录仅在被测模型和回答上有差异
    return {
        "agent": {"model": model, "name": model, "id": model, "version": 1},
        "case": {
            "prompt": "悲伤的反义词？ A.快乐 B.愤怒",
            "mode": "完全匹配",
            "expected": "A",
        },
        "id": model,
        "answer": text,
        "position": 1,
        "status": "完成",
        "events": [],
        "date": "2026",
        "batch": "b",
    }


def test_equivalence_and_format():
    for text in ("A", "A.快乐", "快乐", "**A. 快乐**"):
        assert evaluate(row(text))["score"] == 100
    assert evaluate(row("B.愤怒"))["score"] == 0
    r = row()
    r["case"]["prompt"] += " 只输出选项字母"
    ev = evaluate(r)
    assert ev["score"] == 85 and ev["label"] == "部分达标"
    assert judge.eligible(row("A.愤怒"))
    assert judge.eligible(row("因为它们意思相反，所以我选A。"))


def test_comparable_scores():
    a, b = row(), row("B", "m2")
    for r in (a, b):
        r["case"].update(
            mode="数值", expected="20", prompt="十加十", criteria={"output": "数字"}
        )
    a["answer"] = "结果是20。"
    b["answer"] = "25"
    assert [m["score"] for m in card([a, b], {}, {})["scores"]] == [80, 20]
    b["answer"] = "20 或 25"
    assert not card([a, b], {}, {})["scores"]
    assert all(m["ranking"] is None for m in summarize([a, b], paired=False)["models"])
    b["status"] = "失败"
    assert [m["ranking"] for m in summarize([a, b])["models"]] == [80, 0]


def test_quote_and_conflict():
    # 只允许格式差异，不能补写漏掉的形容词
    c = {"mode": "包含", "expected": "聪明、勤奋"}
    raw = "1. **聪明**\n2. **勤奋**"
    assert judge.evidence(raw, '"聪明、勤奋"', c) == raw
    assert not judge.evidence("1. 聪明", "聪明、勤奋", c)
    assert judge.evidence("“他”是**主语**。", '"他"是主语。', c) == "“他”是**主语**。"
    r = row("选择 A")
    r["answerHistory"] = [{"model": "q", "passed": False}]
    r["answerReview"] = {
        "model": "q",
        "source": "本地 Qwen",
        "passed": True,
        "reason": "正确",
    }
    assert evaluate(r)["score"] is None
    r["answerReview"] = {"source": "人工", "passed": True, "reason": "人工确认"}
    assert evaluate(r)["score"] == 100 and not judge.eligible(r, True)


def test_cloud_adapter(monkeypatch):
    # 不传工具、参评身份和调用历史，且严格校验返回结构
    a = {"provider": "DeepSeek", "model": "deepseek-flash", "id": "a"}
    store = SimpleNamespace(get=lambda *args: a)
    # 固定裁判只使用独立密钥
    monkeypatch.setattr(judge.fixed, "_key", "dummy")
    with pytest.raises(HTTPException):
        judge.cloud_target(store, "a", {"DEEPSEEK-FLASH"})

    async def remote(agent, messages, tools):
        assert not tools and agent == a
        assert "inspected-model" not in str(messages)
        return {"content": '{"outcome":"正确","reason":"含义相同","quote":"快乐"}'}, 0

    monkeypatch.setattr(judge, "remote", remote)
    r = row("快乐", "inspected-model")
    verdict = asyncio.run(judge.ask(a["model"], r["case"], r["answer"], a))
    assert judge.validate(r, verdict, a["model"])["passed"]


def test_blind_duplicate(monkeypatch):
    # 相同答案复用同一判定，且不能交给本轮被测模型
    entries = [row("我选 A"), row("我选 A", "m2")]
    memory = {r["id"]: r for r in entries}
    store = SimpleNamespace(
        rows=lambda _: entries,
        get=lambda _, k: memory[k],
        put=lambda _, r: memory.update({r["id"]: r}),
    )
    referee = judge.Referee(store, SimpleNamespace(local_slot=asyncio.Semaphore(1)))
    referee.states["b"] = {"done": 0}
    calls = []

    async def models():
        return ["m1", "m2", "qwen:7b"]

    async def ask(name, case, text):
        calls.append(name)
        return judge.Verdict(outcome="正确", quote=text, reason="选项正确")

    monkeypatch.setattr(judge, "judges", models)
    monkeypatch.setattr(judge, "ask", ask)
    asyncio.run(referee.run("b"))
    assert calls == ["qwen:7b"]
    assert all(evaluate(r)["score"] == 100 for r in entries)
