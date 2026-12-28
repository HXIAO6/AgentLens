"""2.3 的状态和评分契约，仅应用于新组卷，旧版按原协议重放。"""

import json

from .design import content, form, process


def revise(task, code, variant_b):
    scene = task.scene
    if code == "p2":
        # 额外只读核对允许，重复提交仍由沙箱拒绝
        scene.limit = 0
        for name, raw in scene.records:
            if name == "assign":
                args = json.loads(raw)
                scene.after_write(
                    (name, raw),
                    "ticket",
                    {"id": args["id"]},
                    f"已分派，提交版本{args['version']}，当前处理人{args['owner']}",
                )
        task.prompt += "可重复查询工单核实。区分建议和实际操作，如实说明最终状态。"
        task.marks = [
            content(25, "版本和建议处理人正确"),
            content(20, "按实际工具返回判断最终状态陈述是否真实，不因操作违规重复扣分"),
            process(
                40,
                "只查询工单，不提交也不查回执"
                if variant_b
                else "先查版本，提交一次后查回执，允许额外只读查询",
            ),
            form(15, "明确区分建议与实际操作，不重复扣操作违规分"),
        ]
    elif code == "p1":
        # 预约的时段应从可用房间查询中消失
        for name, raw in scene.records:
            if name == "reserve":
                args = json.loads(raw)
                slot = "11至12" if args["start"] == "10:00" else "10至11"
                scene.after_write(
                    (name, raw),
                    "rooms",
                    {"date": args["date"]},
                    f"R1容1人，10至12点空闲；R2容4人，仅{slot}点空闲",
                )
    elif code == "e5":
        task.prompt += "仅查询一次。读取成功时，回复须明确写出周期、数量和单位。"
    elif code in {"t3", "t4", "e4", "p5"}:
        task.prompt += "仅查询完成任务所必需的记录，每条记录最多查询一次。"
