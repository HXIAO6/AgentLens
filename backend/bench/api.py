"""批次串行调度。单项失败保留证据，裁判故障不影响文件验收。"""

import asyncio
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..analysis import clean
from ..codex_run import binary
from ..connections import credentials
from ..models import now, uid
from ..timeline import TaskError
from . import TASK_TITLE, judge, tasks, windows
from .executors import execute


class Selection(BaseModel):
    name: str = Field(default="", max_length=60)
    cases: list[str] = Field(min_length=1, max_length=8)
    targets: list[str] = Field(min_length=1, max_length=6)
    judge: str = ""
    desktop: bool = False


class Bench:
    def __init__(self, hub, runner):
        self.hub, self.runner, self.db = hub, runner, hub.store
        self.worker = None
        self.active = ""

    def options(self):
        items = [
            {
                "id": "codex",
                "name": "Codex",
                "mode": "只读 CLI",
                "enabled": bool(binary()),
            }
        ]
        for key in windows.APPS:
            src = self.hub.registry.sources.get(key)
            items.append(
                {
                    "id": key,
                    "name": src.name if src else key,
                    "mode": "桌面派发",
                    "enabled": bool(src and src.detected and windows.ready(key)),
                }
            )
        for a in self.db.rows("agents"):
            try:
                if a["provider"] == "离线":
                    continue
                enabled = a["provider"] == "Ollama" or bool(credentials(a))
            except HTTPException:
                enabled = False
            items.append(
                {
                    "id": a["id"],
                    "name": a["name"],
                    "mode": a["model"] + " · 平台读写",
                    "enabled": enabled,
                }
            )
        return items

    def save(self, b):
        self.db.put("bench", b)

    def finish(self, b, status):
        for j in b["jobs"]:
            if j["status"] in ("等待", "执行中", "盲评中"):
                j["status"] = status
        b.update(status=status, ended=now())
        self.save(b)

    def recover(self):
        # 重启后不重新发送外部任务，避免重复计费或操作
        for b in self.db.rows("bench"):
            if b["status"] == "运行中":
                self.finish(b, "中断")

    async def close(self):
        if self.worker and not self.worker.done():
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)

    async def run(self, b, agents):
        try:
            for j in b["jobs"]:
                await self.one(b, j, agents.get(j["target"]))
            self.finish(
                b, "完成" if all(j["status"] == "完成" for j in b["jobs"]) else "有异常"
            )
        except asyncio.CancelledError:
            self.finish(b, "已停止")
        except Exception:
            self.finish(b, "中断")
            raise

    async def one(self, b, j, agent):
        start = time.monotonic()

        def emit(name, detail="", kind="stage", error=""):
            elapsed = round(time.monotonic() - start, 1)
            j["steps"].append(
                clean(
                    {
                        "name": name,
                        "detail": detail,
                        "kind": kind,
                        "error": error,
                        "at": elapsed,
                    }
                )
            )
            self.save(b)

        j["status"] = "执行中"
        task = b["tasks"][j["case"]]
        folder = tasks.ROOT / b["id"] / j["id"]
        j["folder"] = str(folder)
        try:
            tasks.prepare(folder, task)
            emit("准备独立工作区", "input.csv")
            async with asyncio.timeout(210):
                await execute(
                    self.hub,
                    self.runner,
                    agent,
                    folder,
                    task["goal"] + tasks.FORMAT,
                    j,
                    emit,
                )
        except Exception as e:  # noqa: BLE001 - 第三方客户端异常要隔离到单项，不能中断整批
            j["error"] = (
                str(e)
                if isinstance(e, TaskError)
                else (
                    "执行超时"
                    if isinstance(e, TimeoutError)
                    else "派发或执行失败，请检查客户端和模型连接 · " + type(e).__name__
                )
            )
            emit("未正常结束", error=j["error"])
        j["seconds"] = round(time.monotonic() - start, 1)
        j.update(tasks.check(folder, task))
        # 派发故障且无报告不参与平均分，避免把环境失败当成能力不足
        if j.get("error") and not j["report"]:
            j.update(score=None, checks=[])
            emit("无可验收报告", "此项不计入平均分")
        else:
            emit("报告验收", str(j["score"]) + " / 100")
        if b["judge"] and j["report"]:
            j["status"] = "盲评中"
            emit("独立盲评", b["judge"])
            try:
                async with self.runner.local_slot:
                    j["opinion"] = await judge.review(b["judge"], task, j["report"])
                emit("盲评完成")
            except Exception:  # noqa: BLE001 - 裁判是可选插件，错误不改变验收结果
                j["judgeError"] = "裁判未返回有效评分，保留客观分"
                emit("盲评不可用", error=j["judgeError"])
        j["status"] = "异常" if j.get("error") else "完成"
        self.save(b)

    def routes(self):
        router = APIRouter(prefix="/api/bench")

        @router.get("")
        async def index():
            history = sorted(
                self.db.rows("bench"), key=lambda b: b["created"], reverse=True
            )
            return {
                "targets": self.options(),
                "judges": await judge.judges(),
                "cases": [dict(id=k, **t) for k, t in tasks.TASKS.items()],
                "format": tasks.FORMAT,
                "history": [
                    {k: b[k] for k in ["id", "created", "name", "status"]}
                    for b in history
                ],
            }

        @router.get("/{key}")
        async def get(key: str):
            row = self.db.get("bench", key)
            if not row:
                raise HTTPException(404, "批次不存在")
            return row

        @router.post("")
        async def start(s: Selection):
            if s.judge and s.judge not in await judge.judges():
                raise HTTPException(400, "请选择本机可用的 Qwen")
            if self.worker and not self.worker.done():
                raise HTTPException(409, "已有批次在运行")
            available = {o["id"]: o for o in self.options() if o["enabled"]}
            if (
                any(len(set(v)) != len(v) for v in [s.targets, s.cases])
                or set(s.cases) - tasks.TASKS.keys()
                or set(s.targets) - available.keys()
            ):
                raise HTTPException(400, "任务或智能体重复、不可用，请刷新")
            if set(s.targets) & windows.APPS.keys() and not s.desktop:
                raise HTTPException(400, "请确认允许桌面派发")
            agents = {key: self.db.get("agents", key) for key in s.targets}
            created = now()
            b = {
                "id": uid(),
                "name": clean(s.name.strip())
                or TASK_TITLE + " · " + created[5:16].replace("T", " "),
                "created": created,
                "judge": s.judge,
                "status": "运行中",
                "tasks": {k: tasks.TASKS[k] for k in s.cases},
                "format": tasks.FORMAT,
                "jobs": [
                    {
                        "id": uid(),
                        "case": k,
                        "title": tasks.TASKS[k]["name"],
                        "target": t,
                        "name": available[t]["name"],
                        "mode": available[t]["mode"],
                        "steps": [],
                        "status": "等待",
                    }
                    for k in s.cases
                    for t in s.targets
                ],
            }
            self.active = b["id"]
            self.save(b)
            self.worker = asyncio.create_task(self.run(b, agents))
            return b["id"]

        @router.post("/{key}/stop")
        async def stop(key: str):
            if self.active != key:
                raise HTTPException(409, "该批次未在运行")
            await self.close()
            return True

        return router
