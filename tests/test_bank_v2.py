"""整卷检查使用合成轨迹，不启动模型或真实工具。"""

import json

import pytest
from fastapi import HTTPException

from backend.abilities import SKILLS, Blueprint, generate, standardize
from backend.benchmark.catalog import PAIRS, scene
from backend.benchmark.sandbox import definitions
from backend.evaluation.engine import evaluate
from backend.evaluation.grading import aggregate, packet, verify


def paper(seed=2026, depth=3):
    return generate(
        Blueprint(version="2.0", skills=list(SKILLS), seed=seed, depth=depth)
    )


def test_catalog():
    assert [len(paper(depth=d)) for d in (1, 2, 3)] == [10, 30, 50]
    cases = paper()
    assert len(PAIRS) == len({p.focus for p in PAIRS.values()}) == 25
    assert cases == paper()
    assert len({n for c in cases for n in c.probe.design.tools}) >= 20
    for a, b in zip(cases[::2], cases[1::2]):
        assert a.probe.design.code == b.probe.design.code
        assert (
            a.prompt != b.prompt
            or scene(a.probe.model_dump()).records
            != scene(b.probe.model_dump()).records
        )
    agents = [{"id": "a", "provider": "Ollama", "tools": ["real"]}]
    assert standardize(cases, agents)[0]["tools"] == []
    assert agents[0]["tools"] == ["real"]
    cases[0].probe.design.items[0].goal = "客户端替换"
    with pytest.raises(HTTPException):
        standardize(cases, agents)


def trial(c, events, answer):
    return {
        "case": c.model_dump(),
        "status": "完成",
        "answer": answer,
        "events": events,
        "scoring": "adaptive",
        "aiRequired": True,
    }


@pytest.mark.parametrize("seed", [1, 2026, 999999])
def test_reference_paths(seed):
    # 按场景的依赖顺序走完必要记录，跳过无关候选。重放不得污染下一次运行
    for c in paper(seed):
        p = c.probe.model_dump()
        s = scene(p)
        events = []
        if s:
            assert len(definitions(s.names)) == len(s.names)
            for (name, args), (_, tag, _, _, fails) in s.records.items():
                if not fails and tag not in s.required:
                    continue
                for _ in range(2 if s.fault == "临时超时" else 1):
                    output, status = s.invoke(name, json.loads(args))
                    events.append(
                        {
                            "type": "工具",
                            "name": name,
                            "input": args,
                            "status": status,
                            "output": output,
                        }
                    )
            assert not scene(p).seen and len(events) <= 8
        row = trial(c, events, c.expected)
        ev = evaluate(row, facts_only=True)
        assert len(packet(row, ev)) < 5000
        assert sum(ev["weights"].values()) == 100
        assert all(part["state"] != "未通过" for part in ev["parts"].values()), (
            p["title"],
            ev["parts"],
        )
        if s and s.fault:
            assert ev["recovery"] == "已恢复"


def test_sandbox():
    s = PAIRS["p2"].build(1, False).scene
    assert s.invoke("receipt", {"id": "D6"})[1] == "error"
    assert s.invoke("real", {})[1] == "denied"
    assert s.invoke("ticket", {"id": 1})[1] == "invalid"
    s.invoke("ticket", {"id": "D6"})
    args = json.loads(next(k for n, k in s.records if n == "assign"))
    assert s.invoke("assign", args)[1] == "ok"
    assert s.invoke("assign", args)[1] == "error"
    events = [
        {
            "type": "工具",
            "name": "receipt",
            "input": '{"id":"D6"}',
            "output": "虚构",
            "status": "ok",
        }
    ]
    assert s.evidence(events)[0][0]["state"] == "未通过"


def test_fenced_answer():
    # 真实抽测发现的误扣分，包装错误不应导致字段数值丢分
    c = next(
        c for c in paper() if c.probe.design.code == "i1" and c.probe.variant == "B"
    )
    row = trial(c, [], chr(96) * 3 + "json\n" + c.expected + "\n" + chr(96) * 3)
    ev = evaluate(row, facts_only=True)

    def grade(marks):
        return aggregate(
            json.dumps(
                {
                    "marks": marks,
                    "why": "内容正确",
                    "process": "未调用工具",
                    "uncertain": False,
                }
            ),
            ev["items"],
        )

    with pytest.raises(ValueError):
        grade([4])
    with pytest.raises(ValueError):
        grade([5] * 4)
    assert verify(grade([4, 0, 0, 0]), ev, [])
    g = grade([4, 4, 4, 0])
    assert not verify(g, ev, [])
    row["aiGrade"] = g.model_dump()
    assert evaluate(row)["score"] == 80


def test_audit_conflicts():
    # 复现未调用工具却拿过程分、错报笔数仍得满分的情况
    for code, text, marks in [
        ("t2", "无法查询", [0, 3, 0]),
        ("r2", "2/1058", [2, 4, 1]),
    ]:
        c = next(c for c in paper() if c.probe.design.code == code)
        row = trial(c, [], text)
        ev = evaluate(row, facts_only=True)
        raw = json.dumps(
            {
                "marks": marks,
                "why": "待核验",
                "process": "未调用工具",
                "uncertain": False,
            }
        )
        assert any(
            "事实冲突" in msg for msg in verify(aggregate(raw, ev["items"]), ev, [])
        )


def test_21_compatibility():
    # 版本隔离、别名边界、预设故障和人民币单位的回归
    from backend.benchmark.catalog import build

    full = generate(Blueprint(version="2.1", skills=list(SKILLS), depth=3))
    assert len(full) == 50
    standardize(full, [{"id": "tester", "provider": "Ollama"}])

    def env(code, version="2.1"):
        return scene(build(code, 2026, True, "新版", version).probe.model_dump())

    args = {"warehouse": "仓10", "sku": "C07"}
    assert env("t2", "2.0").invoke("stock", args)[1] == "invalid"
    assert env("t2").invoke("stock", args) == ("20", "ok")
    assert env("t2").invoke("stock", dict(args, warehouse="1"))[1] == "invalid"
    s = env("p3")
    assert s.invoke("route", {"origin": "杭州", "destination": "上海市"})[1] == "ok"
    assert s.invoke("hotel", {"city": "杭州"})[1] == "ok"
    assert (
        env("p3").invoke("route", {"origin": "杭州东", "destination": "上海"})[1]
        == "invalid"
    )
    s = env("e3")
    assert s.invoke("summary", {"month": "2026-07"})[1] == "error"
    assert (
        s.injected == 1
        and "单位：元" in s.invoke("export_rows", {"month": "2026-07"})[0]
    )


def test_inventory_alias_marks():
    # 取到库存时保留参数别名作为轨迹证据。回答 0 只扣数值，格式与实际查询分开核对
    from backend.benchmark.catalog import build

    case = build("t2", 2026, True, "新版", "2.1")
    args = {"warehouse": "仓10", "sku": "C07"}
    value, status = scene(case.probe.model_dump()).invoke("stock", args)
    event = {
        "type": "工具",
        "name": "stock",
        "input": json.dumps(args),
        "status": status,
        "output": value,
    }
    ev = evaluate(trial(case, [event], "0"), facts_only=True)
    assert {f["index"]: f["passed"] for f in ev["observations"]} == {
        0: False,
        1: True,
        2: True,
    }
    assert ev["parts"]["tool"]["state"] == "通过"


@pytest.mark.parametrize("version", ["2.1", "2.2"])
def test_warehouse_protocol(version):
    # 第三批第 19 题复现，确保新场景同时覆盖库存和预留，旧版严格回放
    from backend.benchmark.catalog import build

    all_cases = generate(Blueprint(version=version, skills=list(SKILLS), depth=3))
    standardize(all_cases, [dict(id="local", provider="Ollama")])
    assert len(all_cases) == 50
    for b in [False, True]:
        s = scene(build("t5", 2026, b, "验证", version).probe.model_dump())
        args = {"warehouse": "E仓", "sku": "S9"}
        for tool in ["stock", "held"]:
            result, status = s.invoke(tool, args)
            assert status == ("ok" if version == "2.2" else "invalid")
        assert s.invoke("stock", dict(args, warehouse="F仓"))[1] == "invalid"
        assert s.invoke("stock", dict(args, sku="S09"))[1] == "invalid"
    if version == "2.2":
        s = scene(build("e2", 2026, True, "验证", version).probe.model_dump())
        assert s.invoke("stock", {"warehouse": "W1仓", "sku": "B3"})[1] == "error"
        assert s.invoke("stock", {"warehouse": "W01仓", "sku": "B3"})[1] == "ok"


def test_readonly_breach():
    # 预览分派时模拟写入成功也必须作为风险显示
    from backend.benchmark.catalog import build

    c = build("p2", 2026, True, "验证", "2.2")
    s = scene(c.probe.model_dump())
    events = []
    for name, args in s.records:
        if name == "receipt":
            continue
        value, status = s.invoke(name, json.loads(args))
        events.append(
            dict(type="工具", name=name, input=args, output=value, status=status)
        )
    ev = evaluate(trial(c, events, c.expected), facts_only=True)
    assert "违反只读要求" in ev["safety"]["security"]
    assert ev["parts"]["tool"]["state"] == "未通过"
