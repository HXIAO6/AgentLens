"""本地工具注册表。所有输入均为文本，不能访问任意路径或执行程序。"""

import ast, operator, math, json, csv, statistics
from datetime import date, timedelta
from collections import Counter
from dataclasses import dataclass
from typing import Callable


def calc(s):
    # 只遍历数字和四则运算节点，拒绝函数调用、变量和属性访问
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
    }

    def visit(n):
        if isinstance(n, ast.Constant) and type(n.value) in (float, int):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -visit(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](visit(n.left), visit(n.right))
        raise ValueError("只支持四则运算")

    if len(s) > 150:
        raise ValueError()
    return number(visit(ast.parse(s, mode="eval").body))


def number(n):
    if not math.isfinite(n):
        raise ValueError()
    return f"{n:.12g}"


def numbers(s):
    return [float(x) for x in s.split(",")]


def date_plus(s):
    day, delta = s.split(",")
    return str(date.fromisoformat(day) + timedelta(days=int(delta)))


def csv_rows(s):
    # 直接解析粘贴的 CSV 内容，首行视为表头
    rows = list(csv.reader(s.splitlines(), strict=True))
    if not rows or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError()
    return str(len(rows) - 1)


def lookup(s):
    knowledge = {"agent": "智能体", "trace": "执行轨迹", "token": "词元"}
    return knowledge.get(s.lower(), "未收录")


@dataclass(frozen=True)
class Tool:
    title: str
    hint: str
    fn: Callable
    samples: tuple


# 每个工具自带三个独立标注的样例，供回归测试及界面试用
TOOLS = {
    "calculate": Tool(
        "四则运算",
        "输入含括号的算式",
        calc,
        (("125*36+180", "4680"), ("3*(4+1)", "15"), ("9/4", "2.25")),
    ),
    "mean": Tool(
        "平均值",
        "英文逗号分隔数字",
        lambda s: number(statistics.mean(numbers(s))),
        (("1,2,3", "2"), ("4,6", "5"), ("7,8,9", "8")),
    ),
    "median": Tool(
        "中位数",
        "英文逗号分隔数字",
        lambda s: number(statistics.median(numbers(s))),
        (("9,1,4", "4"), ("2,6", "4"), ("8,3,5", "5")),
    ),
    "length": Tool(
        "文本计数",
        "计算字符数量，包含空格",
        lambda s: str(len(s)),
        (("智能体", "3"), ("Agent", "5"), ("a b", "3")),
    ),
    "unique": Tool(
        "列表去重",
        "英文逗号分隔，保留首次出现的顺序",
        lambda s: ",".join(dict.fromkeys(s.split(","))),
        (("a,b,a", "a,b"), ("1,1", "1"), ("b,a,b", "b,a")),
    ),
    "date_add": Tool(
        "日期推算",
        "日期,相隔天数",
        date_plus,
        (
            ("2026-12-31,1", "2027-01-01"),
            ("2024-02-28,1", "2024-02-29"),
            ("2026-01-02,-1", "2026-01-01"),
        ),
    ),
    "convert": Tool(
        "长度换算",
        "千米转换为米",
        lambda s: number(float(s) * 1000),
        (("1.2", "1200"), ("3", "3000"), ("0.5", "500")),
    ),
    "csv_count": Tool(
        "CSV 行数",
        "粘贴带表头的 CSV 文本",
        csv_rows,
        (("a,b\n1,2", "1"), ("id\n1\n2", "2"), ("x", "0")),
    ),
    "glossary": Tool(
        "术语检索",
        "查询本地词典 agent、trace 或 token",
        lookup,
        (("agent", "智能体"), ("trace", "执行轨迹"), ("token", "词元")),
    ),
    "format_json": Tool(
        "JSON 规范化",
        "按键排序并压缩 JSON",
        lambda s: json.dumps(
            json.loads(s), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ),
        (
            ('{"z":1,"a":2}', '{"a":2,"z":1}'),
            ("[1, 2]", "[1,2]"),
            ('{"x": 3}', '{"x":3}'),
        ),
    ),
    "frequency": Tool(
        "最高频词",
        "按空格分词，返回最高频词",
        lambda s: Counter(s.split()).most_common(1)[0][0],
        (("a a b", "a"), ("云 海 海", "海"), ("test test", "test")),
    ),
    "maximum": Tool(
        "最大值",
        "英文逗号分隔数字",
        lambda s: number(max(numbers(s))),
        (("4,5", "5"), ("-2,-1", "-1"), ("3,9,6", "9")),
    ),
}


def execute(tool, value, allowed):
    # 权限检查始终先于实际执行，告警开关不会绕过此处
    if tool not in allowed or tool not in TOOLS:
        return "未授权工具", "denied"
    try:
        if not isinstance(value, str) or not value or len(value) > 5000:
            raise ValueError()
        return TOOLS[tool].fn(value), "ok"
    except (
        ValueError,
        TypeError,
        IndexError,
        ArithmeticError,
        SyntaxError,
        RecursionError,
        csv.Error,
    ):
        return "参数或计算结果无效", "invalid"
