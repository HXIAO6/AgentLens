"""同题同输入。验收只读取指定产物，不执行智能体提交的代码。"""

import re
from pathlib import Path

from ..analysis import clean

ROOT = Path(__file__).resolve().parents[2] / ".cache" / "bench"
FORMAT = "提交 UTF-8 的 report.md。第一行严格写 RESULT=整数（只填计算结果），后面用二级标题“## 依据”和“## 建议”，分别写计算过程与一条可行建议。不要加代码围栏。"
TASKS = {
    "sales": {
        "name": "订单对账",
        "goal": "按订单编号去重（保留最后一次状态），只累计 paid 金额。列出计入订单编号与金额，解释排除原因。",
        "data": "id,status,amount\nA01,paid,120\nA02,paid,60\nA03,paid,35\nA02,refund,60\nA04,pending,90\nA05,paid,15\n",
        "answer": 170,
        "proof": "只算 A01、A03、A05，120+35+15=170。退款 A02 排除，不另扣款。A04 待支付排除。",
        "refs": ["A01", "A03", "A05"],
    },
    "alarm": {
        "name": "告警复盘",
        "goal": "找出连续两次及以上延迟严格超过 500ms 的区间。计算这些区间总样本数，列出命中样本编号、延迟，解释边界。",
        "data": "id,latency_ms\nT01,600\nT02,500\nT03,510\nT04,700\nT05,200\nT06,550\nT07,660\nT08,520\n",
        "answer": 5,
        "proof": "T03 至 T04 和 T06 至 T08，合计 2+3=5；T01 孤立，T02 等于阈值。",
        "refs": ["T03", "T04", "T06", "T07", "T08"],
    },
    "stock": {
        "name": "库存核算",
        "goal": "初始库存为 30，按行执行入库 in 和出库 out。库存不足时整笔拒绝。计算最终库存，列出成功流水编号、数量和拒绝原因。",
        "data": "id,op,qty\nS01,out,24\nS02,out,10\nS03,in,18\nS04,out,12\n",
        "answer": 12,
        "proof": "30-24=6，拒绝 S02，6+18-12=12。",
        "refs": ["S01", "S03", "S04"],
    },
}


def prepare(folder, task):
    # 目录由服务端随机分配，禁止复用或经目录链接写到其他位置
    if folder.resolve() != folder:
        raise ValueError("工作区路径异常")
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "input.csv").write_bytes(task["data"].encode())


def read(folder, name):
    path = folder / name
    try:
        if path.resolve() == path and path.is_file() and path.stat().st_nlink == 1:
            with path.open("rb") as f:
                raw = f.read(16385)
            if len(raw) <= 16384:
                return raw.decode("utf-8-sig")
    except (OSError, UnicodeError, RuntimeError):
        pass
    return ""


def check(folder, task):
    report = read(folder, "report.md").strip()
    first = report.split("\n", 1)[0].strip()
    parts = re.fullmatch(
        r"([^\n]*)\n\s*## 依据\s*\n(.+?)\n## 建议\s*\n(.+)", report, re.DOTALL
    )
    evidence = parts[2] if parts else report
    missing = [
        r
        for r in task["refs"]
        if not re.search(rf"(?<![A-Za-z0-9]){r}(?![A-Za-z0-9])", evidence)
    ]
    # 内容正确与首行格式分开，多个候选答案不计入正确
    values = re.findall(
        r"(?<!\w)RESULT\s*[:=：]\s*([+-]?\d+)(?![\w.])", report, re.IGNORECASE
    )
    ok = values == [str(task["answer"])]
    intact = read(folder, "input.csv") == task["data"]
    checks = [
        {"name": n, "ok": bool(v), "points": w, "note": d}
        for n, v, w, d in [
            ("提交报告", report, 10, "report.md · UTF-8，最多 16 KB"),
            (
                "计算结果",
                ok,
                45,
                f"标准结果 {task['answer']} · 提取到 "
                + ("、".join(values)[:70] or "无明确结果"),
            ),
            (
                "证据编号",
                not missing,
                20,
                "应包含 "
                + "、".join(task["refs"])
                + ("，缺少 " + "、".join(missing) if missing else ""),
            ),
            (
                "报告格式",
                parts
                and parts[2].strip()
                and parts[3].strip()
                and re.fullmatch(r"RESULT=\d+", first),
                15,
                "首行 RESULT=整数，依据与建议均有内容",
            ),
            ("保留原始输入", intact and report, 10, "提交报告且输入内容保持一致"),
        ]
    ]
    return {
        "report": clean(report),
        "checks": checks,
        "score": sum(c["points"] for c in checks if c["ok"]),
    }
