"""用固定答案验证三类结果，不连接用户的模型或数据库。"""

from backend.evaluation.adjudication import Verdict, eligible, validate
from backend.evaluation.engine import evaluate
from backend.evaluation.results import card, task_card


def sample(text):
    # 纯数字是额外的指令约束，判对答案后也不能自动满足格式
    return {
        "case": {
            "mode": "数值",
            "prompt": "求平均值",
            "expected": "25",
            "criteria": {"output": "数字"},
        },
        "agent": {"model": "甲", "id": "a", "version": 1, "name": "甲"},
        # 目录和分析现在共享逐条记录的编号
        "id": "case-a",
        "batch": "b",
        "date": "2026",
        "answer": text,
        "events": [],
        "status": "完成",
    }


def test_quoted_number():
    r = sample("先得到 26，最后结果是 25。")
    assert eligible(r)
    for quote in ("不存在", "26", "25"):
        v = Verdict(
            outcome="正确" if quote != "26" else "错误",
            quote=quote,
            reason="核对最后结果",
        )
        result = validate(r, v, "qwen")
        assert result["passed"] is (True if quote == "25" else None)
    r["answerReview"] = result
    assert evaluate(r)["label"] == "部分达标"
    assert not eligible(r)
    assert card([r], {}, {})["common"] == 1


def test_numeric_after_abstention():
    # 旧裁判没有结论时，明确的单句可交给新规则，多解仍然保留
    for text in (
        "数组 [10, 20, 30, 40] 的平均值是 25。",
        "表达式 $(15 + 35) / 2$ 的结果是 **25**。",
    ):
        r = sample(text)
        r["answerReview"] = {"source": "本地 Qwen", "passed": None, "reason": "不确定"}
        assert evaluate(r)["label"] == "部分达标"
        r["answer"] += "也可能是 26"
        assert card([r], {}, {})["common"] == 0


def test_reference_conflict():
    r = sample("2023-11-05")
    r["case"].update(
        prompt="如果今天是2023年10月5日，那么下个月同一天是哪一天？",
        mode="完全匹配",
        expected="2024-11-05",
    )
    assert not eligible(r)
    assert card([r], {}, {})["review"] == 1
    r["answerReview"] = {"source": "人工", "passed": True, "reason": "核对日历"}
    assert evaluate(r)["parts"]["answer"]["state"] == "通过"


def test_task_comparison():
    # 一方出错时不能让另一方凭单边成绩胜出
    jobs = [
        {"target": x, "case": "a", "status": "完成", "score": 100, "name": x}
        for x in ("A", "B")
    ]
    b = {
        "jobs": jobs,
        "tasks": {"a": {}},
        "name": "比较",
        "created": "2026",
        "id": "1",
        "status": "完成",
    }
    assert task_card(b)["common"] == 1
    jobs[0]["error"] = "失败"
    assert task_card(b)["scores"] == []
