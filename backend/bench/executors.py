"""适配只读 CLI 和已配置模型，统一由评测器保存返回的报告。"""

import asyncio

from ..codex_run import run_codex
from ..timeline import TaskError, Timeline
from .desktop import desktop
from .live import observe_cli
from .tasks import read


class CodexTrace(Timeline):
    def __init__(self, prompt, emit, push):
        self.push = push
        self.started = set()
        super().__init__(
            {"prompt": prompt, "events": [], "source": "Codex", "answer": ""}, None
        )
        self.emit_step = emit
        self.cursor = 0

    def save(self):
        # 沿用 JSONL 事件配对，仅展示公开动作和状态
        for e in self.r["events"][self.cursor :]:
            key = e["input"]
            if (
                e["type"] == "任务"
                and key in self.r.get("pending", {})
                and key not in self.started
            ):
                self.started.add(key)
                self.push("call", key, self.r["pending"][key])
                self.emit_step("开始调用", self.r["pending"][key])
            if e["type"] == "工具":
                if key not in self.started:
                    self.push("call", key, e["name"])
                self.push(
                    "result",
                    key,
                    status="completed" if e["status"] == "ok" else "error",
                )
                name = {"list_files": "列出文件", "read_file": "读取文件"}.get(
                    e["name"], e["name"]
                )
                self.emit_step(
                    name, e["name"], "tool", e["output"] if e["status"] != "ok" else ""
                )
            elif e["status"] == "error":
                self.emit_step("CLI 异常", e["output"])
        self.cursor = len(self.r["events"])


async def execute(hub, runner, agent, folder, prompt, job, emit):
    key = job["target"]
    if key in ("dsh", "workbuddy"):
        return await desktop(hub, key, folder, prompt, job, emit)
    data = read(folder, "input.csv")
    instruction = prompt + " 只返回完整报告正文，由平台代写文件。"
    if key == "codex":
        with observe_cli(hub, folder, job) as push:
            emit("启动只读 CLI", "已连接实时观测")
            trace = CodexTrace(instruction, emit, push)
            await run_codex(trace, {"input.csv": data})
            job["tokens"] = trace.r.get("tokens")
            save_report(folder, trace.r["answer"], emit)
            return
    else:
        emit("加载输入快照", "平台读取 input.csv")
        messages = [
            {"role": "system", "content": agent["system"]},
            {"role": "user", "content": instruction + "\ninput.csv\n" + data},
        ]
        async with runner.local_slot if agent["provider"] == "Ollama" else runner.slots:
            emit("生成报告", agent["model"])
            async with asyncio.timeout(agent["timeout"]):
                msg, job["tokens"] = await runner.provider(agent, messages, [])
        answer = msg["content"]
    save_report(folder, answer, emit)


# 两类只读执行器共用同一写入规则，不覆盖已有文件
def save_report(folder, answer, emit):
    if not answer:
        raise TaskError("未收到报告正文")
    with (folder / "report.md").open("x", encoding="utf8") as f:
        f.write(answer)
    emit("平台保存报告", "report.md", "file")
