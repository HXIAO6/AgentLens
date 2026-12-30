"""模拟裁判和磁盘数据库，覆盖进程切换、复评原子性和历史证据隔离。"""

import asyncio
import json
from types import SimpleNamespace

import pytest

from backend.abilities import standardize
from backend.benchmark.catalog import build, scene
from backend.benchmark.revision31 import environment_issue
from backend.evaluation import primary
from backend.evaluation.engine import evaluate
from backend.store import SQLStore


def row(n):
    return {
        "id": str(n),
        "batch": "test",
        "position": n,
        "case": {"prompt": "输出数字" + str(n), "mode": "数值", "expected": str(n)},
        "status": "完成",
        "events": [],
        "answer": str(n),
        "aiRequired": True,
        "agent": {"model": "demo"},
    }


def make_judge(db):
    judge = primary.PrimaryJudge(db, SimpleNamespace(local_slot=asyncio.Semaphore(1)))
    judge.valid_cloud = lambda *_: True
    return judge


@pytest.mark.parametrize("force", [True, False])
def test_resume(tmp_path, monkeypatch, force):
    # 暂停时保证第一条在磁盘，其余请求阻塞；重新打开数据库，不依赖旧进程内状态
    url = f"sqlite:///{tmp_path / 'judge.db'}"
    db = SQLStore(url)
    for i in range(1, 9):
        r = row(i)
        if force:
            r["aiGrade"] = {"answer": 1}
        db.put("runs", r)
    calls = []

    async def run():
        gate = asyncio.Event()
        started = asyncio.Event()
        peak = active = 0

        async def assess(r, *args):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            calls.append(r["id"])
            if active == 3:
                started.set()
            try:
                await started.wait()
                if r["id"] != "1":
                    await gate.wait()
                return {"answer": 4}
            finally:
                active -= 1

        monkeypatch.setattr(primary, "assess", assess)
        judge = make_judge(db)
        judge.start("test", {"model": "judge"}, force)
        async with asyncio.timeout(5):
            while not judge.states["test"]["done"]:
                await asyncio.sleep(0.01)
        await judge.close()
        assert active == 0 and peak == 3
        db.engine.dispose()
        other = SQLStore(url)
        first = other.get("runs", "1")
        if force:
            assert (
                first["aiGrade"]["answer"] == 1
                and first["pendingGrade"]["grade"]["answer"] == 4
            )
        else:
            assert first["aiGrade"]["answer"] == 4
        gate.set()
        resumed = make_judge(other)
        resumed.start("test", {"model": "judge"}, force)
        await resumed.jobs["test"]
        assert not resumed.states["test"].get("error")
        assert calls.count("1") == 1
        for result in other.rows("runs"):
            assert result["aiGrade"]["answer"] == 4 and "pendingGrade" not in result
            if force:
                assert result["aiHistory"] == [{"answer": 1}]
        other.engine.dispose()

    asyncio.run(run())


def test_dedup_and_global_limit(monkeypatch):
    # 跨批共享限流；同批相同题面、轨迹和回答只向云端请求一次
    db = SQLStore("sqlite://")
    for i in range(14):
        db.put("runs", dict(row(i % 3), id=str(i), batch=str(i % 2)))
    peak = active = count = 0

    async def assess(*args):
        nonlocal peak, active, count
        active += 1
        peak = max(peak, active)
        count += 1
        await asyncio.sleep(0.01)
        active -= 1
        return {"answer": 4}

    monkeypatch.setattr(primary, "assess", assess)

    async def go():
        judge = make_judge(db)
        for name in ("0", "1"):
            judge.start(name, {"model": "judge"})
        await asyncio.gather(*judge.jobs.values())

    asyncio.run(go())
    assert peak == 3 and count == 6 and all("aiGrade" in r for r in db.rows("runs"))


def test_json_compatibility():
    # 老题解除错误行数限制，但内容错误、类型错误仍不能自动判为通过
    old = build("i1.2", 2026, False, "s", "3.0")
    r = dict(
        row(1),
        case=old.model_dump(),
        answer=json.dumps(json.loads(old.expected), indent=2),
        aiGrade={
            "answer": 4,
            "tool": 0,
            "instruction": 4,
            "uncertain": False,
            "conflicts": ["instruction 维度存在未满足的约束，不能给满分。"],
        },
    )
    assert evaluate(r)["score"] == 100 and not primary.needs_grade(r)
    assert evaluate(dict(r, answer='{"name":"林","email":"null"}'))["score"] is None
    assert old.criteria.lines == 1
    for b in (False, True):
        new = build("i1.2", 2026, b, "s", "3.1")
        assert new.mode == "JSON" and new.criteria.lines == 0


@pytest.mark.parametrize(
    "code,name,args",
    [
        ("t2.5", "stock", {"warehouse": "库09", "sku": "X"}),
        ("t3.2", "stock", {"warehouse": "库甲", "sku": "R"}),
        ("p4.4", "quote", {"vendor": "quote A"}),
    ],
)
def test_alias_version(code, name, args):
    old, new = [build(code, 2026, False, "s", v) for v in ("3.0", "3.1")]
    for case, status in ((old, "invalid"), (new, "ok")):
        assert scene(case.probe.model_dump()).invoke(name, args)[1] == status
        standardize([case], [{"id": "m", "provider": "Qwen"}])
        action = {
            "type": "工具",
            "name": name,
            "input": json.dumps(args),
            "status": status,
        }
        assert bool(
            environment_issue({"case": case.model_dump(), "events": [action]})
        ) == (status == "invalid")
    if code == "t2.5":
        assert (
            scene(new.probe.model_dump()).invoke(name, dict(args, warehouse="9"))[1]
            == "invalid"
        )
