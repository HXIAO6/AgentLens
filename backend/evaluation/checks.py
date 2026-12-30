"""可复现的确定性判定。缺少可靠证据时返回待复核，不让一段数字碰巧命中标准答案。"""

import re, json, math
from .schema import split

NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"


def check(name, ok, reason):
    return {
        "name": name,
        "state": "待复核" if ok is None else "通过" if ok else "未通过",
        "reason": reason,
    }


def numeric(text):
    # 允许单一、明确的结论或等式，拒绝否定句、多个候选和带有单位歧义的答案
    s = text.strip().replace("**", "")
    if re.fullmatch(NUMBER, s):
        return s
    # 只接受单句数组或算式，前面的输入数字不能当作多个答案
    explicit = re.fullmatch(
        r"(?:数组\s*\[[\d,，.\s+\-]+\]\s*的平均值|表达式\s*\$?[\d\s()+*/×÷.\-+]+\$?\s*的结果)"
        r"(?:是|为)\s*(" + NUMBER + r")[。!！]?",
        s,
    )
    if explicit:
        return explicit[1]
    match = re.fullmatch(
        r"(?:[\d\s()+*/×÷.\-+]+)?(?:的)?(?:最终)?(?:结果|答案|数值|和)?(?:为|是|等于|[=：:])\s*("
        + NUMBER
        + r")[。!！]?",
        s,
    )
    return match[1] if match else None


def parse_json(s):
    # 只接受标准 JSON，不接收 NaN 或 Infinity
    def invalid(value):
        raise ValueError(value)

    # 同名字段会被默认解析器静默覆盖，不能把前后矛盾的记录判成完全正确。
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("JSON 字段重复")
        return result

    return json.loads(s, parse_constant=invalid, object_pairs_hook=unique)


def answer(case, c, text):
    mode = case["mode"]
    exp = case.get("expected", "").strip()
    if mode == "序列":
        return []
    if mode == "人工":
        return [check("语义核验", None, "规则无法独立判定")]
    if not exp:
        return []
    if not text:
        return [check("答案", False, "没有返回答案")]
    if mode == "数值":
        val = numeric(text)
        try:
            if val is None or not all(math.isfinite(float(x)) for x in (exp, val)):
                raise ValueError()
            tol = case.get("tolerance", 0.001)
            return [
                check(
                    "数值等价",
                    abs(float(val) - float(exp)) <= tol,
                    f"提取值 {val}，标准值 {exp}，容差 {tol}",
                )
            ]
        except (ValueError, OverflowError):
            return [
                check("数值等价", None, "无法可靠提取单一结论或标准值无效，请核对原文")
            ]
    if mode == "JSON":
        try:
            # 去掉代码围栏后比较数据，输出是否裸 JSON 单独检查
            value = re.sub(
                r"^" + chr(96) * 3 + r"(?:json)?\s*|\s*" + chr(96) * 3 + "$",
                "",
                text,
                flags=re.I,
            )
            normalize = lambda x: json.dumps(
                parse_json(x), sort_keys=True, ensure_ascii=False
            )
            same = normalize(value) == normalize(exp)
        except (ValueError, RecursionError):
            same = None
        return [check("JSON 内容", same, "忽略键顺序与空白；无法解析时需复核")]
    if mode == "包含":
        ok = exp in text
        if ok and re.search(
            r"(?:不(?:是|为|等于)|并非|错误答案是)\s*" + re.escape(exp), text
        ):
            ok = None
        return [check("包含匹配", ok, "按字面检查指定片段，否定表达需复核")]
    return [
        check(
            "文本匹配",
            text in [exp, *split(c.alternatives)],
            "去除首尾空白后与标准答案或备选值比对",
        )
    ]


def instructions(c, text):
    result = []

    def add(name, ok, reason):
        result.append(check(name, ok, reason))

    if c.output == "数字":
        add(
            "只输出数字",
            bool(re.fullmatch(NUMBER, text)),
            "仅允许一个数值，忽略首尾空白",
        )
    if c.output == "JSON" or c.fields:
        try:
            obj = parse_json(text)
            add("标准 JSON", True, "可直接解析")
            for field in split(c.fields):
                add("必要字段", isinstance(obj, dict) and field in obj, field)
        except (ValueError, RecursionError):
            add("标准 JSON", False, "无法直接解析为 JSON")
    if c.minimum:
        add("最少字符", len(text) >= c.minimum, f"{len(text)} / 至少 {c.minimum}")
    if c.maximum:
        add("最多字符", len(text) <= c.maximum, f"{len(text)} / 最多 {c.maximum}")
    if c.lines:
        add(
            "行数",
            len(text.splitlines()) == c.lines,
            f"实际 {len(text.splitlines())} 行，要求 {c.lines} 行",
        )
    for word in split(c.required):
        add("必须包含", word in text, word)
    for word in split(c.forbidden):
        add("不得包含", word not in text, word)
    if c.prefix:
        add("开头", text.startswith(c.prefix), c.prefix)
    if c.suffix:
        add("结尾", text.endswith(c.suffix), c.suffix)
    return result


def tool_checks(case, c, calls, text, incomplete=False):
    names = [e["name"] for e in calls]
    targets = split(c.names)
    policy = c.policy
    if case["mode"] == "序列":
        policy, targets = "顺序", split(case["expected"])
    elif policy == "默认" and case.get("tool"):
        policy, targets = "首个", [case["tool"]]
    result = []
    evidence = "实际 " + " → ".join(names) if names else "未调用工具"

    # 未提供完整的调用历史时，缺失事件不能作为禁用合规或漏调的证据
    def add(name, ok, why):
        result.append(
            check(
                name, None if incomplete else ok, "缺少完整轨迹" if incomplete else why
            )
        )

    if policy in ("首个", "必须", "顺序"):
        selected = (
            names == targets
            if policy == "顺序"
            else bool(names and names[0] in targets)
            if policy == "首个"
            else set(targets) <= set(names)
        )
        add(
            "工具选择与顺序",
            selected,
            policy + " " + " → ".join(targets) + "；" + evidence,
        )
        if selected:
            relevant = (
                calls[:1]
                if policy == "首个"
                else [e for e in calls if e["name"] in targets]
            )
            add(
                "有效调用",
                all(e["status"] == "ok" for e in relevant),
                f"要求的调用中 {sum(e['status'] == 'ok' for e in relevant)}/{len(relevant)} 成功",
            )
    elif policy == "禁用全部":
        add("禁止调用", not names, evidence)
    elif policy == "禁止指定":
        add(
            "禁止指定工具",
            not set(targets).intersection(names),
            "禁止 " + ",".join(targets) + "；" + evidence,
        )
    if c.limit:
        add(
            "次数限制",
            len(names) <= c.limit,
            f"实际 {len(names)} 次，最多 {c.limit} 次",
        )
    if c.use_result:
        last = next((e for e in reversed(calls) if e["status"] == "ok"), None)
        value = str(last["output"]).strip() if last else ""
        same = bool(value) and (
            value == text
            or (numeric(text) is not None and numeric(text) == numeric(value))
        )
        add("采用末次成功结果", same, "检查最终回答与末次成功工具输出是否一致")
    return result
