"""供单次 Codex 会话读取已授权的文本副本。工具参数只允许编号。"""

from pathlib import Path
import sys
from mcp.types import ToolAnnotations
from mcp.server.fastmcp import FastMCP
from metrics_server import evaluate_runs

server = FastMCP("AgentLens Workspace")
readonly = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, openWorldHint=False
)
files = []


def selected(number: int):
    # 仅使用启动时由后端传入的固定路径，拒绝目录遍历与负数索引
    if not 1 <= number <= len(files):
        raise ValueError("文件编号不在授权范围")
    return files[number - 1]


@server.tool(annotations=readonly)
def list_files() -> str:
    """列出这一次获得授权的文件编号与副本名。"""
    return "\n".join(f"{i}: {p.name}" for i, p in enumerate(files, 1))


@server.tool(annotations=readonly)
def read_file(number: int) -> str:
    """按编号读取单份文件的文字摘录。"""
    return selected(number).read_text("utf-8")


@server.tool(annotations=readonly)
def evaluate_csv(number: int) -> str:
    """对含有 model、status、latency_ms 三列的运行 CSV 按组统计。"""
    p = selected(number)
    data = read_file(number)
    if p.suffix != ".csv" or "[摘录截断]" in data:
        raise ValueError("需要完整运行 CSV 数据")
    return evaluate_runs(data)


if __name__ == "__main__":
    files = [Path(p) for p in sys.argv[1:]]
    server.run(transport="stdio")
