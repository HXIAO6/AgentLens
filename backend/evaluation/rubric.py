"""题型只取自题面与约束，不能根据某个模型答得好坏改变配分。"""

from .schema import Weights

# 先确定主要能力，再按本题实际适用的维度归一化。原始比例属于产品默认值。
PROFILES = {
    "理解与推理": (80, 0, 20),
    "工具调用": (40, 45, 15),
    "指令遵循": (55, 0, 45),
    "任务规划": (45, 40, 15),
    "异常恢复": (40, 45, 15),
    "结构化输出": (65, 0, 35),
    "数值计算": (80, 0, 20),
    "语义理解": (85, 0, 15),
}


def automatic(row):
    # 老批次保留非默认的自定义权重，单次工作流继续使用原有策略
    if "scoring" in row:
        return row["scoring"] == "adaptive"
    return (
        "position" in row
        and (row.get("weights") or Weights().model_dump()) == Weights().model_dump()
    )


def rubric(row, parts, override):
    case = row["case"]
    if override is not None or not automatic(row):
        return "固定权重", Weights.model_validate(
            override or row.get("weights") or {}
        ).model_dump()
    # 同一维度内可有多个独立评分点
    design = (case.get("probe") or {}).get("design")
    if case.get("scenario"):
        from ..scenarios import criteria

        design = {
            "items": criteria(case["scenario"]),
            "focus": case["scenario"]["focus"],
        }
    if design:
        return design["focus"], {
            k: sum(i["points"] for i in design["items"] if i["dimension"] == k)
            for k in parts
        }
    kind = (case.get("probe") or {}).get("skill")
    if kind not in PROFILES:
        if parts["tool"]["state"] != "不适用":
            kind = "工具调用"
        elif (
            case["mode"] == "JSON"
            or (case.get("criteria") or {}).get("output") == "JSON"
        ):
            kind = "结构化输出"
        elif case["mode"] == "数值":
            kind = "数值计算"
        else:
            kind = "语义理解"
    a, t, i = PROFILES[kind]
    # 即使原题型通常不使用工具，显式的工具约束仍参与计分
    if not t and parts["tool"]["state"] != "不适用":
        a, t = a - 15, 15
    return kind, {"answer": a, "tool": t, "instruction": i}


def effective(weights, applicable):
    total = sum(weights[k] for k in applicable)
    return {
        k: round(100 * v / total, 2) if k in applicable and total else 0
        for k, v in weights.items()
    }
