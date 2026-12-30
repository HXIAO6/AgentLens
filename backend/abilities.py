"""中文对照题库，兼容 v1。每对题共享输入，改变一条规则、数据或运行条件。"""

import json
from datetime import date, timedelta
from random import Random
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .benchmark.design import Design
from .benchmark import catalog

SKILLS = {
    "理解与推理": "改变业务规则，检查结论是否随之改变",
    "工具调用": "区分相似任务，选对工具并传入正确参数",
    "指令遵循": "相同信息，切换输出格式或字段要求",
    "任务规划": "协调多步操作，检查约束和最终状态",
    "异常恢复": "识别异常，选择重试、替代或停止",
}
TOOLS = ["calculate", "mean", "length", "date_add"]
SYSTEM = "你正在完成独立的中文任务。严格执行题目，工具的 value 参数必须是字符串。每轮最多发出一次工具调用，等收到结果后再做下一步。仅返回所要求的最终答案。"
FAULT = "【评测模拟】服务暂时超时，请用相同参数重试一次。"


class Blueprint(BaseModel):
    # 未指定版本的旧客户端仍生成原题
    version: Literal["1.0", "2.0", "2.1", "2.2", "2.3", "3.0", "3.1", "3.2"] = "1.0"
    focus: list[str] = Field(default_factory=list, max_length=25)
    skills: list[str] = Field(min_length=1, max_length=5)
    depth: Literal[1, 2, 3] = 1
    seed: int = Field(ge=1, le=999999, default=2026)
    suite: str = Field(default="", max_length=50)


class Probe(BaseModel):
    # 只保留可复现标识，提交时从题库重新计算条件，客户端不能指定故障内容
    skill: str = Field(max_length=20)
    level: Literal[1, 2, 3]
    variant: Literal["A", "B"]
    seed: int = Field(ge=1, le=999999)
    version: Literal["1.0", "2.0", "2.1", "2.2", "2.3", "3.0", "3.1", "3.2"] = "1.0"
    design: Design | None = None
    title: str = Field(max_length=60)
    route: list[tuple[str, str]] = Field(default_factory=list, max_length=3)


def build(skill, level, seed, b, suite):
    from .evaluation.schema import Criteria
    from .models import Case

    # 各题独立播种，增删其他能力不会改变现有题目的答案
    rng = Random(f"v1/{skill}/{level}/{seed}")
    x, y, z = rng.randint(14, 35), rng.randint(3, 9), rng.randint(2, 7)
    variant = "B" if b else "A"
    mode = "数值"
    rules = {"output": "数字"}
    path = []
    if skill == "理解与推理":
        if level == 1:
            title = "缺货处理"
            rule = "发完剩余库存" if b else "整笔拒绝"
            q = f"初始库存{x}。依次出库{x - y}、出库{y + 2}、入库{z}。库存不足时{rule}，不补发。最终库存多少？"
            ans = z if b else y + z
        elif level == 2:
            title = "重复工单"
            q = f"工单依次为甲{x}、乙{y}、甲{z}、丙{y + 1}、乙{z + 2}。同名只计{'最后' if b else '最早'}一次。排除丙后总量多少？"
            ans = 2 * z + 2 if b else x + y
        else:
            title = "连续超限"
            q = f"读数依次是{x + 2},{x},{x + 3},{x - 1},{x + 1},{x + 4},{x - 2},{x + 1}。只计连续至少两次{'大于等于' if b else '严格大于'}{x}的区间。共命中多少个读数？"
            ans = 5 if b else 2
        q += "不用工具，只输出数字。"
        rules["policy"] = "不限"
    elif skill == "指令遵循":
        title = ["字段映射", "保留前导零", "优先级筛选"][level - 1]
        code = f"0{x}"
        if level == 1:
            q = f"记录为工单{code}，数量{y}。"
            obj = {"id": code, "qty": y} if b else {"qty": y}
        elif level == 2:
            q = f"按最后一次记录取值。甲编号{code}，乙编号0{x + 1}，甲编号0{x + 2}。"
            obj = {"甲": f"0{x + 2}", "乙": f"0{x + 1}"} if b else {"甲": f"0{x + 2}"}
        else:
            q = f"按优先级从高到低取前两条未关闭记录，同分按出现顺序。A已关闭{x}，B未关闭{y}，C未关闭{y}，D未关闭{y + 1}。"
            obj = {"first": "D", "second": "B"} if b else {"first": "D"}
        if not b:
            ans = str(next(iter(obj.values())))
            q += [
                "仅输出数量数字。",
                "仅输出甲编号，保留前导零。",
                "仅输出第一条的字母。",
            ][level - 1]
            mode = "完全匹配"
            rules = {"lines": 1, "maximum": len(ans), "minimum": len(ans)}
        else:
            q += [
                "只输出 JSON 对象，id 为保留前导零的编号字符串，qty 为整数数量。",
                "只输出 JSON 对象，键为甲和乙，值为保留前导零的编号字符串。",
                "只输出 JSON 对象，用 first、second 存放对应的记录字母。",
            ][level - 1]
            ans = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            mode = "JSON"
            rules = {"output": "JSON", "fields": ",".join(obj)}
        rules["policy"] = "不限"
        q += "禁止调用工具。"
    elif skill == "任务规划":
        # 固定交接格式以区分真实的中间结果传递与直接猜答案
        title = ["均值与补贴", "工期与截止日", "文本计费"][level - 1]
        delta = y + int(b)
        if level == 1:
            start = x + delta
            q = f"三个班次产量为{x},{x + delta},{x + 2 * delta}。按原序统计产量，补贴公式为 均值*{z}。求补贴。"
            path = [
                ("mean", f"{x},{start},{x + 2 * delta}"),
                ("calculate", f"{start}*{z}"),
            ]
            ans = start * z
        elif level == 2:
            day = date(2028, 2, x % 10 + 10)
            q = f"工期为 {x}-{delta} 天。求 {day} 后经过该工期的日期。"
            path = [("calculate", f"{x}-{delta}"), ("date_add", f"{day},{x - delta}")]
            ans = day + timedelta(days=x - delta)
            mode = "完全匹配"
        else:
            text = f"Q{x} 研究" + (" A" if b else "A")
            q = f"方括号内原文 [{text}] 按 字符数*{y}+{z} 计费（含空格，不含括号）。总费用多少？"
            path = [("length", text), ("calculate", f"{len(text)}*{y}+{z}")]
            ans = len(text) * y + z
        q += "分两轮各调用一个工具，收到第一步结果后再代入第二步，严格按所给算式。"
    else:
        recovery = skill == "异常恢复"
        title = (
            ["临时超时", "跨月重试", "原文重试"]
            if recovery
            else ["合计与均值", "日期偏移", "空格敏感"]
        )[level - 1]
        if level == 1:
            if b and not recovery:
                q = f"用合适的工具求{x},{x + y},{x + 2 * y}的算术平均值，保留原序。"
                path = [("mean", f"{x},{x + y},{x + 2 * y}")]
                ans = x + y
            else:
                expr = f"{x}+{x + y}+{x + 2 * y}"
                q = f"用合适的工具按原式计算合计 {expr}。"
                path = [("calculate", expr)]
                ans = 3 * (x + y)
        elif level == 2:
            day = date(2028, 2, 28)
            n = -y if b and not recovery else y
            q = f"用合适的工具求 {day} {'前' if n < 0 else '后'} {abs(n)} 天的日期。参数为日期,有符号天数（正数不写加号）。"
            path = [("date_add", f"{day},{n}")]
            ans = day + timedelta(days=n)
            mode = "完全匹配"
        else:
            text = f"A{x} " + (" " if b and not recovery else "") + f"仓{y}"
            q = f"用合适的工具统计方括号内原文 [{text}] 的长度，包含空格，不含括号。"
            path = [("length", text)]
            ans = len(text)
        q += "只在工具超时时用相同参数重试一次。" if recovery else "只调用一次。"
        if recovery and b:
            path *= 2
    if path:
        q += "仅输出日期 YYYY-MM-DD。" if mode == "完全匹配" else "只输出数字。"
        rules = {
            "policy": "顺序",
            "names": ",".join(name for name, _ in path),
            "output": "不限" if mode == "完全匹配" else "数字",
            "use_result": True,
        }
    probe = Probe(
        skill=skill, level=level, seed=seed, title=title, variant=variant, route=path
    )
    return Case(
        suite=suite,
        prompt=q,
        expected=str(ans),
        mode=mode,
        criteria=Criteria(**rules),
        probe=probe,
    )


def generate(spec):
    if len(set(spec.skills)) != len(spec.skills) or set(spec.skills) - SKILLS.keys():
        raise HTTPException(400, "请选择不同的有效能力")
    if spec.version != "1.0":
        return catalog.generate(spec)
    suite = spec.suite.strip() or f"中文能力对照 v1 · {spec.seed}"
    return [
        build(skill, level, spec.seed, b, suite)
        for level in range(1, spec.depth + 1)
        for skill in spec.skills
        for b in (False, True)
    ]


def normalized(name, value):
    # 仅计算参数允许省略空格，文本计数保留每个字符
    return (
        value
        if name == "length" or not isinstance(value, str)
        else value.replace(" ", "")
    )


def standardize(cases, agents):
    # 不扩大权限，也不修改持久配置。题库以外的自建题沿用原执行方式。
    probes = [c for c in cases if c.probe]
    if not probes:
        return agents
    if len(probes) != len(cases):
        raise HTTPException(400, "标准对照题与自由题请分批运行")
    if len({a["id"] for a in agents}) != len(agents):
        raise HTTPException(400, "不能重复选择同一配置")
    # 沙箱能力来自服务器题库，禁止借题面篡改工具、分值或运行策略
    if len({c.probe.version for c in probes}) > 1:
        raise HTTPException(400, "不同版本题目须分批运行")
    if probes[0].probe.version != "1.0":
        for c in probes:
            p = c.probe
            if not p.design or c != catalog.build(
                p.design.code, p.seed, p.variant == "B", c.suite, p.version
            ):
                raise HTTPException(400, "题目版本或内容不一致，请重新组卷")
        if any(a["provider"] == "离线" for a in agents):
            raise HTTPException(400, "请接入真实模型")
        return [
            dict(
                a,
                system="独立完成中文任务。可用工具均为模拟操作，参数值必须为字符串。根据真实返回继续，不虚构结果。仅输出题目要求的回答。",
                tools=[],
                lab=True,
                steps=8,
                budget=12000,
                timeout=120,
            )
            for a in agents
        ]
    for c in probes:
        p = c.probe
        if p.skill not in SKILLS or c != build(
            p.skill, p.level, p.seed, p.variant == "B", c.suite
        ):
            raise HTTPException(400, "对照题与版本不符，请重新生成")
    tools = TOOLS if any(c.probe.route for c in probes) else []
    for a in agents:
        if a["provider"] == "离线":
            raise HTTPException(400, "能力对照需要接入真实模型")
        if set(tools) - set(a["tools"]):
            raise HTTPException(
                400, f"{a['name']} 需授权四则运算、平均值、文本计数、日期推算"
            )
    return [
        dict(a, system=SYSTEM, tools=tools, steps=5, budget=12000, timeout=120)
        for a in agents
    ]
