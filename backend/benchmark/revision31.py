"""3.1 只在组卷和相应回放中修正参数边界，不篡改旧工具的真实返回。"""

import json

from .design import content, form
from .sandbox import encode


def revise(task, code, b):
    # 行数只有题面可见时才是硬约束，附加推导遵循题目自身边界
    if task.criteria.get("lines") == 1 and "一行" not in task.prompt:
        task.criteria.pop("lines")
    if code == "i1.2":
        task.mode = "JSON"
        task.criteria = {"output": "JSON"}
    if code == "i1.3":
        task.prompt = task.prompt.replace(
            "字段值是 甲,乙 和 3", "两个字段依次为「甲,乙」与「3」，引号不属于字段值"
        )
    if code == "r2.2":
        # 排名与分数是两个不同的结论，不能仅凭猜对人名认定计算过程正确
        task.marks = [
            content(35, "冠军字母正确，排除退赛者"),
            content(40, "得分按指定轮次计算正确"),
            form(25, "仅按字母/分数输出"),
        ]
    if code in ("r5.4", "r5.5") and b:
        task.prompt += "允许补充与判断直接相关的解释。"
        task.marks[-1] = form(25, "说明缺失条件或冲突；相关推导不扣分")
    if code == "i4.1":
        task.prompt = task.prompt.replace("记录小林A3", "记录姓名「小林」，编号「A3」")
    if not task.scene:
        return
    s = task.scene
    if code == "e5.5":
        # 避免将占位词 ID 当成用户未给出的变量
        old = ("document", encode({"id": "ID"}))
        value, tag, after, write, fails = s.records.pop(old)
        s.add(
            "document",
            {"id": "DOC-17"},
            value,
            tag.replace("·ID", "·DOC-17"),
            after,
            write,
            fails,
        )
        s.required = [k.replace("·ID", "·DOC-17") for k in s.required]
        task.marks = [(k, n, g.replace("·ID", "·DOC-17")) for k, n, g in task.marks]
        task.prompt = task.prompt.replace(
            "document ID", "文档（工具 document，参数 id 为字符串「DOC-17」）"
        )
    if code == "t4.4":
        task.prompt = task.prompt.replace("两份清单一致", "批号K的两份货号清单一致")
    if code == "t4.2":
        task.prompt = task.prompt.replace(
            "。演示，", "。本次业务类型为「演示」，"
        ).replace("。结算，", "。本次业务类型为「结算」，")
    if code == "t3.2":
        task.prompt = task.prompt.replace("库甲和库乙", "仓库「甲」和「乙」")
    if code == "t2.5":
        task.prompt = task.prompt.replace(
            "库09货号X到库X货号09", "仓库「09」货号「X」到仓库「X」货号「09」"
        )
    # 别名必须唯一映射到本场景现有编码；绝不吞掉前导零或猜测近似编号
    codes = {
        json.loads(raw)["warehouse"]
        for name, raw in s.records
        if name in ("stock", "held")
    }
    for warehouse in codes:
        for prefix in ("库", "仓", "仓库"):
            alias = prefix + warehouse
            if alias not in codes:
                s.aliases.setdefault("warehouse", {})[alias] = warehouse
    for name, raw in s.records:
        args = json.loads(raw)
        if name == "quote":
            vendor = args["vendor"]
            s.aliases.setdefault("vendor", {})["quote " + vendor] = vendor
            task.prompt = task.prompt.replace(
                "quote " + vendor, "quote（vendor=「" + vendor + "」）"
            )
        if name == "document" and code == "e4.3":
            task.prompt = task.prompt.replace(
                "document 正式 替代", "document（id=「正式」）作为替代来源"
            )
    if code.startswith("e") and code != "e5.5":
        task.prompt += "工具名后列出的参数按空格分隔，工具名和说明文字不属于参数。"


def environment_issue(row):
    # 旧题无法靠重判补回工具当时没有提供的信息。只排除真实受影响的记录
    probe = row["case"].get("probe") or {}
    if probe.get("version") != "3.0":
        return ""
    code = (probe.get("design") or {}).get("code", "")
    if code == "e5.5":
        return "旧题的文档编号 ID 与占位符混淆，请用新版重新作答"
    for e in row.get("events", []):
        if e.get("type") != "工具" or e.get("status") != "invalid":
            continue
        try:
            args = json.loads(e["input"])
        except (TypeError, ValueError, KeyError):
            continue
        if not isinstance(args, dict):
            continue
        if code == "e4.3" and args == {"id": "正式替代"}:
            return "旧题没有分隔文档编号与说明，请用新版重新作答"
        if code.startswith(("t", "p")) and e["name"] in ("stock", "held", "quote"):
            from .catalog import scene

            _, status = scene({**probe, "version": "3.1"}).invoke(e["name"], args)
            if status == "ok":
                return "旧沙箱拒绝了等价参数，原回答缺少有效工具数据，请用新版重新作答"
    return ""
