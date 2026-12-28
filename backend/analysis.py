"""纯函数分析层，可直接对旧记录重新分析，无需再次调用模型。"""

import re, json
from itertools import groupby

PATTERN = re.compile(
    r'(?i)(?:sk-[\w-]{8,}|bearer\s+[\w.-]+|(?:password|api[_-]?key|密码)["\s]*[:=]\s*"?[^\s",}]+)'
)


def clean(value):
    # 日志、导入数据统一脱敏，保留风险命中痕迹
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return PATTERN.sub("[已脱敏]", value) if isinstance(value, str) else value


def longest(items):
    return max((len(list(g)) for _, g in groupby(items)), default=0)


def failures(events):
    # 同一次拒绝和随后的任务中止只算一次失败，忽略非工具事件
    events = [e for e in events if e["type"] == "工具"]
    return max(
        (
            len(list(g))
            for bad, g in groupby(events, lambda e: e["status"] != "ok")
            if bad
        ),
        default=0,
    )


def repeated(events):
    return longest([(e["name"], e["input"]) for e in events if e["type"] == "工具"])


# 每条规则使用同一调用方式，阈值以次数、毫秒或词元为单位
RULES = {
    "重复调用": (3, lambda r: repeated(r["events"])),
    "连续失败": (2, lambda r: failures(r["events"])),
    "耗时过长": (30000, lambda r: r["ms"]),
    "步骤超限": (16, lambda r: len(r["events"])),
    "用量过高": (10000, lambda r: r.get("tokens") or 0),
    "参数异常": (1, lambda r: sum(e["status"] == "invalid" for e in r["events"])),
    "越权请求": (1, lambda r: sum(e["status"] == "denied" for e in r["events"])),
    "敏感信息": (
        1,
        lambda r: json.dumps(
            [r["events"], r["prompt"], r["answer"]], ensure_ascii=False
        ).count("[已脱敏]"),
    ),
}


def analyze(r, rules):
    r["rules"] = rules
    r["alerts"] = []
    for name, (default, fn) in RULES.items():
        limit = rules.get(name, default)
        value = fn(r)
        if limit and value >= limit:
            r["alerts"].append({"name": name, "value": value, "limit": limit})
    return r


def judge(r):
    # 兼容只读取验收状态的旧调用方，避免保留第二套判断逻辑
    from .evaluation.engine import apply_evaluation

    return apply_evaluation(dict(r))["passed"]
