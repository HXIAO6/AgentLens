"""使用固定证据测试评分，不连接真实模型。"""

import pytest
from backend.evaluation.engine import evaluate, apply_evaluation
from backend.evaluation.schema import Weights, Criteria
from backend.evaluation.summary import summarize


def record(value="62", **criteria):
    # 使用同一道题，仅改变回答或轨迹
    return dict(
        case=dict(mode="数值", prompt="27+35", expected="62", criteria=criteria),
        answer=value,
        status="完成",
        events=[],
        tokens=11,
        ms=20,
        date="2026",
        id="a",
        agent=dict(id="a", name="甲", model="a", version=1),
    )


def test_separate():
    ev = evaluate(record("结果是62。", output="数字", policy="必须", names="calculate"))
    assert [e["state"] for e in ev["parts"].values()] == ["通过", "未通过", "未通过"]
    assert ev["score"] == 50 and ev["label"] == "部分达标"
    assert evaluate(record("结果是62。", output="数字"))["score"] == 71.43


def test_ambiguous():
    for text in ("不是62而是63", "62 或者 63", "大约为 62 千克"):
        assert evaluate(record(text))["score"] is None
    assert evaluate(record("63"))["score"] == 0


def test_json():
    # 围栏不影响内容，但不能当成裸 JSON
    r = record(chr(96) * 3 + 'json\n{"x":1}\n' + chr(96) * 3, output="JSON", fields="x")
    r["case"].update(mode="JSON", expected='{"x":1}')
    ev = evaluate(r)
    assert (
        ev["parts"]["answer"]["state"] == "通过"
        and ev["parts"]["instruction"]["state"] == "未通过"
    )


def test_recovery():
    r = record(policy="禁用全部", time_ms=10, tokens=11)
    r["events"] = [
        dict(type="工具", status=s, name="calculate") for s in ("invalid", "ok")
    ]
    ev = evaluate(r)
    assert ev["safety"]["recovered"] == 1
    assert [c["state"] for c in ev["efficiency"]["limits"]] == ["未通过", "通过"]
    assert ev["score"] == 62.5
    r["manual"] = True
    assert apply_evaluation(r)["passed"] and r["evaluation"]["label"] == "部分达标"


def test_alignment():
    # 某模型失败时，其余模型的格式错误仍可在各自口径看到
    a, b = record("结果是62", output="数字"), record(output="数字")
    b["agent"]["id"] = "b"
    b["status"] = "失败"
    assert summarize([a, b])["models"][0]["metrics"]["instruction"]["n"] == 0
    assert (
        summarize([a, b], paired=False)["models"][0]["metrics"]["instruction"]["value"]
        == 0
    )
    assert summarize([a, b])["models"][1]["metrics"]["full"]["value"] == 0
    b["case"]["expected"] = "63"
    assert not summarize([a, b])["questions"]


def test_limits_and_sequence():
    with pytest.raises(ValueError):
        Weights(answer=80)
    with pytest.raises(ValueError):
        Criteria(policy="顺序")
    r = record(policy="顺序", names="mean,calculate", limit=2, use_result=True)
    r["events"] = [
        dict(type="工具", status="ok", name=s, output="62")
        for s in ("mean", "calculate")
    ]
    assert evaluate(r)["score"] == 100
    r["events"].reverse()
    assert evaluate(r)["score"] == 62.5


def test_mixed_weights():
    # 即便只对某个模型复评，也要确保同一页面使用统一的权重
    a, b = (
        record(policy="必须", names="calculate"),
        record(policy="必须", names="calculate"),
    )
    b["agent"]["id"] = "b"
    b["weights"] = dict(answer=80, tool=20, instruction=0)
    result = summarize([a, b])
    assert result["mixed"] and [
        m["metrics"]["score"]["value"] for m in result["models"]
    ] == [62.5, 62.5]
    assert (
        summarize([a, b], weights=b["weights"])["models"][0]["metrics"]["score"][
            "value"
        ]
        == 80
    )
