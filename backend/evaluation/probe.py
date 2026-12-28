"""标准题库的执行轨迹核验，与通用问答判分分离。"""

from ..abilities import FAULT, normalized
from .checks import check


def trace_checks(probe, calls, events, existing):
    route = probe["route"]
    recovery = probe["skill"] == "异常恢复" and probe["variant"] == "B"
    matched = len(calls) == len(route) and all(
        e["name"] == name and normalized(name, e["input"]) == value
        for e, (name, value) in zip(calls, route)
    )
    # 同一模型消息中的并行调用不能证明使用了上一步结果
    turn = 0
    turns = set()
    for e in events:
        if e["type"] == "模型":
            turn += 1
        elif e["type"] == "工具" and turn:
            turns.add(turn)
    sequential = len(route) == 1 or len(turns) == len(route)
    valid = matched and all(e["status"] == "ok" for e in calls[int(recovery) :])
    outcome = None
    if recovery:
        injected = bool(
            calls and calls[0]["status"] == "error" and calls[0]["output"] == FAULT
        )
        valid = valid and injected and sequential
        outcome = "已恢复" if valid else "重试未达标" if injected else "未触发超时"
    checks = [
        check(
            "工具与参数", matched, "预期 " + " → ".join(f"{k}({v})" for k, v in route)
        )
    ]
    if len(route) > 1:
        checks.append(check("分轮执行", sequential, "依赖步骤必须在收到前次返回后发起"))
    checks.append(
        check(
            "超时重试" if recovery else "执行成功", valid, outcome or "各步调用均须成功"
        )
    )
    checks.extend(item for item in existing if item["name"] == "采用末次成功结果")
    return checks, outcome
