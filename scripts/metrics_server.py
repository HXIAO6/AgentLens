"""独立标准输入输出 MCP 服务。只处理传入的 CSV 内容，不访问文件系统。"""

from mcp.server.fastmcp import FastMCP
import csv, io, json, statistics, math

server = FastMCP("AgentLens Metrics")


@server.tool()
def evaluate_runs(csv_text: str) -> str:
    """按 model 分组，从 status、latency_ms 计算通过率和成功行平均耗时。"""
    groups = {}
    for row in csv.DictReader(io.StringIO(csv_text)):
        name = row["model"]
        ms = float(row["latency_ms"])
        if not math.isfinite(ms) or ms < 0:
            raise ValueError("耗时必须为非负数")
        values = groups.setdefault(name, [])
        values.append(ms if row["status"] == "ok" else None)
    if not groups:
        raise ValueError("没有运行数据")
    result = {}
    for name, values in groups.items():
        ok = [v for v in values if v is not None]
        result[name] = dict(
            total=len(values),
            passed=len(ok),
            pass_pct=round(100 * len(ok) / len(values), 3),
            success_ms=round(statistics.mean(ok), 3) if ok else None,
        )
    return json.dumps(result, ensure_ascii=False)


@server.tool()
def count_terms(text: str, term: str) -> str:
    """计算文本中指定词的非重叠出现次数，不区分英文大小写。"""
    if not term.strip():
        raise ValueError("关键词不能为空")
    return str(text.casefold().count(term.casefold()))


if __name__ == "__main__":
    server.run(transport="stdio")
