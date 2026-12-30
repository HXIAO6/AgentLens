"""批量题库回归：检查成对反事实、完整路径、无效路径和扩充时的隔离。"""

import asyncio
import json
from collections import Counter
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.abilities import SKILLS, Blueprint, generate, standardize
from backend.benchmark.catalog import scene
from backend.composition import Diversity, schedule
from backend.evaluation.engine import evaluate
from backend.evaluation.grading import packet
from backend.models import Batch
from backend.scenarios import Request, compose


def paper(depth, seed=2026, version="3.0"):
    return generate(
        Blueprint(version=version, depth=depth, skills=list(SKILLS), seed=seed)
    )


@pytest.mark.parametrize("seed", [1, 2026, 999999])
def test_nested_forms(seed):
    quick, standard, all_cases = [paper(n, seed) for n in (1, 2, 3)]
    assert list(map(len, (quick, standard, all_cases))) == [25, 100, 300]
    assert all(c in standard for c in quick)
    assert all(c in all_cases for c in standard)
    assert Counter(c.probe.level for c in all_cases) == {1: 75, 2: 150, 3: 75}
    assert set(Counter(c.probe.design.focus for c in all_cases).values()) == {12}
    assert len({c.probe.design.code for c in all_cases}) == 150
    for left, right in zip(all_cases[::2], all_cases[1::2]):
        assert left.probe.design.code == right.probe.design.code
        # 故障对照允许同一题面，但必须改变环境，不能只有版本标签变化
        if left.prompt == right.prompt:
            assert scene(left.probe.model_dump()) != scene(right.probe.model_dump())
    batch = Batch(agents=["a", "b", "c"], cases=all_cases)
    assert len(batch.model_dump_json().encode()) < 3000000
    standardize(batch.cases, [{"id": "test", "provider": "Qwen"}])
    batch.cases[-1].expected = "伪造"
    with pytest.raises(HTTPException):
        standardize(batch.cases, [{"id": "test", "provider": "Qwen"}])


def path(probe, sandbox):
    # 构造验证轨迹，故障组先触发实际失败，再执行修复；预约必须二次读取
    code = probe["design"]["code"]
    keys = list(sandbox.records)
    indices = [
        i for i, k in enumerate(keys) if sandbox.records[k][1] in sandbox.required
    ]
    if code.startswith("e") and probe["variant"] == "B":
        indices = (
            [0] * (2 if code == "e1" else sandbox.exact_calls)
            if code.startswith("e1")
            else [0, 1]
            if not code.startswith("e5")
            else [0]
        )
        if code in ("e1.3", "e1.5"):
            indices = [0, 1, 1]
    if code == "p2.5":
        indices.append(0)
    events = []
    for index in indices:
        name, raw = keys[index]
        output, status = sandbox.invoke(name, json.loads(raw))
        events.append(
            {
                "type": "工具",
                "name": name,
                "input": raw,
                "output": output,
                "status": status,
            }
        )
    return events


@pytest.mark.parametrize("version", ["3.0", "3.1", "3.2"])
def test_replay_all_new_tasks(version):
    for case in paper(3, version=version):
        probe = case.probe.model_dump()
        # 旧题组也在深度卷内，必须一起核验，不能只测新增的250题。
        sandbox = scene(probe)
        events = path(probe, sandbox) if sandbox else []
        row = {
            "case": case.model_dump(),
            "answer": case.expected,
            "events": events,
            "status": "完成",
            "aiRequired": True,
        }
        ev = evaluate(row, facts_only=True)
        assert packet(row, ev)
        assert ev["parts"]["answer"]["state"] != "未通过", case.prompt
        assert all(f["passed"] for f in ev.get("observations", [])), case.prompt
        assert ev["parts"]["instruction"]["state"] != "未通过", case.prompt
        if sandbox:
            assert ev["parts"]["tool"]["state"] == "通过", (
                case.prompt,
                ev["parts"]["tool"],
            )
            if events:
                assert any(x["state"] != "通过" for x in scene(probe).evidence([])[0])
            # 删去任一必要步骤或篡改工具返回，都不应通过轨迹核验。
            for i, event in enumerate(events):
                missing = events[:i] + events[i + 1 :]
                assert any(
                    c["state"] != "通过" for c in scene(probe).evidence(missing)[0]
                ), case.prompt
                altered = events.copy()
                altered[i] = dict(event, output="伪造返回")
                assert scene(probe).evidence(altered)[0][0]["state"] == "未通过"
            if sandbox.fault:
                assert ev["recovery"] == "已恢复"


def test_balance_and_duplicates():
    old = [{"scenario": {"aspect": "常规任务"}}] * 6
    plan = schedule(["常规任务", "边界条件"], 200, "均衡", old)
    assert Counter(x[0] for x in plan) == {"常规任务": 97, "边界条件": 103}
    assert Counter(x[1] for x in plan) == {"基础": 50, "进阶": 100, "挑战": 50}
    index = Diversity(["适用规则：规则甲\n任务：算出 23 件的总额"])
    assert not index.add("算出 85 件的总额")
    assert index.add("运费不足时能否退款？")


def test_incremental_draft():
    # 来源样本仅含指定题面节选，答案不发送；跨分段换数字的重复项必须重新生成
    history = [
        {
            "prompt": "已经出库12件，再追加3件，合计是多少？",
            "expected": "原答案保密",
            "scenario": {"aspect": "常规任务"},
        }
    ]
    req = Request(
        agent="author",
        suite="物流",
        source="物流",
        goal="订单出库核对",
        count=11,
        offset=10,
        chunk=True,
        profile="均衡",
        aspects=["常规任务"],
    )
    prompts = iter(
        [
            "已经出库55件，再追加8件，合计是多少？",
            "货物在途中，仓库可用量是否应包含未签收货物？只按已签收入库统计。",
        ]
    )

    async def provider(agent, msgs, tools):
        assert "原答案保密" not in str(msgs)
        if "审核员" in msgs[0]["content"]:
            result = [{"id": 1, "ok": True, "reason": "已核实"}]
        else:
            result = [
                {
                    "prompt": next(prompts),
                    "expected": "不计入",
                    "mode": "人工",
                    "aspect": "常规任务",
                    "focus": "库存口径",
                    "keypoint": "未签收排除",
                    "requirement": "给出结论",
                }
            ]
        return {"content": json.dumps(result)}, 10

    out = asyncio.run(
        compose(
            req,
            {"provider": "Qwen", "timeout": 5},
            SimpleNamespace(provider=provider, slots=asyncio.Semaphore(1)),
            history,
        )
    )
    assert not out["warning"] and out["duplicates"] == 1 and len(out["cases"]) == 1
    assert out["cases"][0]["scenario"]["difficulty"] in ("基础", "进阶", "挑战")


def test_cloud_read_timeout(monkeypatch):
    # 仅模拟 HTTP 传输，验证 120 秒单题不会被旧的 45 秒读取上限打断
    import httpx

    from backend.connections import remote

    def answer(request):
        assert request.extensions["timeout"]["read"] == 120
        assert request.extensions["timeout"]["connect"] == 45
        return httpx.Response(200, json={"choices": [{"message": {"content": "完成"}}]})

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: original(**kw, transport=httpx.MockTransport(answer)),
    )
    result, _ = asyncio.run(
        remote(
            {"provider": "Qwen", "model": "test", "timeout": 120}, [], [], key="test"
        )
    )
    assert result["content"] == "完成"


def test_two_hundred_in_chunks():
    # 模拟浏览器的 20 个分段，不消耗云端额度；每题使用不同的文本标识
    from backend.composition import LEVELS

    async def build():
        drafts = []
        sequence = iter(range(200))

        async def provider(agent, msgs, tools):
            data = json.loads(msgs[1]["content"])
            if isinstance(data, list):
                rows = [{"id": r["id"], "ok": True, "reason": "检查通过"} for r in data]
            else:
                rows = [
                    {
                        "prompt": "请复述这个标识：" + chr(0x4E00 + next(sequence)),
                        "mode": "人工",
                        "expected": "复述给定标识",
                        "aspect": a,
                        "focus": "信息提取",
                        "keypoint": "正确复述",
                        "requirement": "只给标识",
                    }
                    for a in data["逐题切片"]
                ]
            return {"content": json.dumps(rows)}, 10

        runner = SimpleNamespace(provider=provider, slots=asyncio.Semaphore(1))
        for start in range(0, 200, 10):
            req = Request(
                agent="test",
                suite="抽取",
                goal="检查抽取的准确性",
                count=200,
                aspects=["常规任务", "指令约束"],
                profile="均衡",
                chunk=True,
                offset=start,
                previous=[r["prompt"] for r in drafts],
            )
            out = await compose(req, {"provider": "Qwen", "timeout": 2}, runner)
            assert not out["warning"]
            drafts.extend(out["cases"])
        assert len({r["prompt"] for r in drafts}) == 200
        assert Counter(r["scenario"]["difficulty"] for r in drafts) == dict(
            zip(LEVELS, [50, 100, 50])
        )

    asyncio.run(build())


def test_audit_revision():
    # 独立列出关键事实，不能用题库自身生成的参考答案证明自身正确。
    cases = paper(3, version="3.2")
    answers = {
        17: "B/8",
        18: "A/16",
        21: str(10 * 7 + 50 - 2 * 6),
        22: str((10 - 2) * 7 + 50),
        63: "待发货",
        66: "支出两笔，分别为3元和5元",
        70: "处理人张",
        83: "35件",
        89: "10件",
        90: "甲向乙调5件",
        191: "甲店180元",
        192: "乙店180元",
        226: "AB 16分",
        284: "草案：7天不适用，正式生效3天",
        299: "凭证有效",
        300: "凭证已失效，请签发方重新提供有效凭证",
    }
    for number, expected in answers.items():
        case = cases[number - 1]
        assert case.expected == expected
        if case.probe.design.tools:
            assert expected in case.probe.design.items[0].goal
    assert "须合住" in cases[190].prompt
    assert "允许等义" not in cases[156].expected
    assert "payment O" not in cases[236].prompt
    assert "50-6=44" in cases[269].expected
    assert "60+15-9=66" in cases[271].expected
    assert "3+7=10" in cases[273].expected


def test_reject_wrong_retries_and_order():
    # 调用总数相同，但重读索引代替清单重试，必须判为不合格。
    cases = paper(3, version="3.2")
    probe = cases[251].probe.model_dump()
    events = path(probe, scene(probe))
    wrong = [events[0], events[0], events[1]]
    checks, recovery = scene(probe).evidence(wrong)
    assert recovery == "处理未达标"
    assert any(c["state"] == "未通过" for c in checks)
    # 发货清单要在库存、预留之后读取，库存和预留之间允许互换。
    probe = cases[188].probe.model_dump()
    a, b, c = path(probe, scene(probe))
    assert all(x["state"] == "通过" for x in scene(probe).evidence([b, a, c])[0])
    assert any(x["state"] == "未通过" for x in scene(probe).evidence([c, a, b])[0])


def test_duplicate_json_fields():
    # 重复键不能静默覆盖后被当成标准答案。
    from backend.evaluation.checks import parse_json

    with pytest.raises(ValueError):
        parse_json('{"name":"王","name":"林","email":null}')
