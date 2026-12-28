"""分离题目路由和推理服务。只让裁判处理无法从结构化证据直接判定的答案。"""

import re

from .checks import NUMBER, check


def choice(case, text):
    # 只接受题面明确列出的选项，不能把 A.愤怒 当作 A.快乐
    expected = case.get("expected", "").strip()
    if not re.fullmatch("[A-H]", expected):
        return None
    options = dict(
        re.findall(r"([A-H])[.．、]\s*(.*?)(?=\s+[A-H][.．、]|$)", case["prompt"])
    )
    if len(options) < 2 or expected not in options:
        return None
    value = text.replace("**", "").strip().rstrip("。")
    for key, desc in options.items():
        if value in (key, desc) or re.fullmatch(
            key + r"[.．、]\s*" + re.escape(desc), value
        ):
            return check(
                "选项核对",
                key == expected,
                f"选择 {key}，对应「{desc}」。参考选项 {expected}。",
            )
    return None


def route(row, checks):
    case = row["case"]
    text = row.get("answer", "").strip()
    expected = case.get("expected", "").strip()
    if not text or not checks or not expected:
        return checks
    mode = case["mode"]
    # 题面要求逐字匹配时，禁止把附带说明的选项当作原样输出
    if re.search(r"逐字|原样输出|严格匹配|一字不差", case["prompt"]):
        return checks
    # 选择题同时核对字母和选项内容，额外解释交给语义裁判
    if mode == "完全匹配":
        result = choice(case, text)
        if result:
            return [result]
    if mode not in ("完全匹配", "包含") or checks[0]["state"] == "通过":
        return checks
    # 非批量流程和指定逐字匹配的题保留原规则
    if "position" not in row:
        return checks
    # 裸数字、日期、唯一标识有明确边界，禁止用语义相似替代它们
    if mode == "完全匹配" and any(
        re.fullmatch(pattern, expected) and re.fullmatch(pattern, text)
        for pattern in (NUMBER, r"\d{4}-\d\d-\d\d", r"[A-Z0-9_-]+")
    ):
        return checks
    return [check("语义核对", None, "字面不同，需核对最终含义、选项及全部要点。")]
