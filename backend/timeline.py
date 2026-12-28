"""执行器只提交结构化的可观测事件，持久化、耗时和脱敏由这里统一完成。"""

import time, asyncio
from .analysis import clean, analyze
from .models import now


class Timeline:
    def __init__(self, run, store):
        self.r = run
        self.store = store
        self.start = time.monotonic()
        self.times = {}

    def save(self):
        self.r["ms"] = round((time.monotonic() - self.start) * 1000)
        self.store.put("runs", self.r)

    def emit(self, kind, name, entry="", value="", state="ok", ms=0):
        events = self.r["events"]
        events.append(
            clean(
                dict(
                    type=kind,
                    name=str(name)[:140],
                    input=str(entry)[:1800],
                    output=str(value)[:3800],
                    status=state,
                    ms=ms,
                    at=now(),
                    seq=len(events) + 1,
                )
            )
        )
        self.save()

    def begin(self, name, entry=""):
        self.r["active"] = name
        self.times[name] = time.monotonic()
        self.emit("任务", "开始 · " + name, entry)

    def finish(self, kind, name, entry="", value="", state="ok"):
        self.r["active"] = ""
        self.emit(
            kind,
            name,
            entry,
            value,
            state,
            round(1000 * (time.monotonic() - self.times.pop(name, time.monotonic()))),
        )

    async def supervise(self, operation, timeout=360):
        r = self.r
        r["status"] = "执行中"
        self.emit("任务", "接收任务", r["prompt"], r["source"])
        try:
            async with asyncio.timeout(timeout):
                await operation(self)
            r["status"] = "完成"
        except asyncio.CancelledError:
            r["status"] = "取消"
            self.emit("任务", "已取消")
        except Exception as exc:
            r["status"] = "失败"
            # 只打印明确的用户提示，第三方服务错误可能含敏感配置
            message = (
                "任务超时"
                if isinstance(exc, TimeoutError)
                else (
                    str(exc)[:350]
                    if isinstance(exc, TaskError)
                    else "执行失败，检查服务或工具配置 · " + type(exc).__name__
                )
            )
            self.emit("任务", "中止", r.get("active", ""), message, "error")
        finally:
            r["active"] = ""
            self.save()
            analyze(r, r["rules"])
            self.save()


class TaskError(Exception):
    """适合展示给本地用户的错误。"""
