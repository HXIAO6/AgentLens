"""异步任务执行器。模型、存储和评估均由独立模块实现。"""

import json, asyncio, time
import httpx
from .extensions import invoke_tool
from .ollama import complete_local, definitions, LocalError
from .analysis import clean, analyze
from .abilities import FAULT, normalized
from .evaluation.engine import apply_evaluation
from .store import Store
from . import writer

from .connections import remote, KEYS, PROVIDERS, secret


async def complete(agent, messages, tools):
    # 专用出题账号仅用于无工具的出题和审题
    if agent.get("id") == writer.ID:
        return await writer.send(agent, messages)
    if agent["provider"] == "Ollama":
        return await complete_local(agent, messages, tools)
    return await remote(
        agent, messages, definitions(tools, agent.get("lab", False)) if tools else []
    )


class Runner:
    def __init__(self, store: Store, provider=complete):
        self.store = store
        self.provider = provider
        self.jobs = {}
        self.slots = asyncio.Semaphore(2)
        # 本机只并行加载一个模型，避免多模型争抢显存
        self.local_slot = asyncio.Semaphore(1)

    def submit(self, r, workflow=None):
        self.store.put("runs", r)
        job = asyncio.create_task(workflow or self.run(r))
        self.jobs[r["id"]] = job
        job.add_done_callback(lambda _: self.jobs.pop(r["id"], None))

    async def run(self, r):
        a = r["agent"]
        started = time.monotonic()

        def event(kind, name, value, result, status="ok", duration=0):
            # 每个步骤单独提交，刷新页面后也能还原进度
            r["events"].append(
                clean(
                    dict(
                        type=kind,
                        name=name,
                        input=str(value)[:5000],
                        output=str(result)[:5000],
                        status=status,
                        ms=round(duration * 1000, 2),
                    )
                )
            )
            r["ms"] = round((time.monotonic() - started) * 1000, 2)
            self.store.put("runs", r)

        probe = r["case"].get("probe")

        # 每次执行创建新场景，工具即使越界也不能回退到真实执行器
        from .benchmark.catalog import scene
        from .benchmark.sandbox import encode

        lab = a.get("lab", False)
        sandbox = scene(probe) if lab else None

        async def call(name, value):
            if sum(e["type"] == "工具" for e in r["events"]) >= a["steps"]:
                raise ValueError("达到工具调用上限")
            start = time.monotonic()
            if lab:
                result, state = (
                    sandbox.invoke(name, value) if sandbox else ("本题无工具", "denied")
                )
                event(
                    "工具", name, encode(value), result, state, time.monotonic() - start
                )
                return result, state
            # 只在恢复题 B 的第一次正确请求上模拟暂时故障，不实际触发工具副作用
            if (
                probe
                and probe["skill"] == "异常恢复"
                and probe["variant"] == "B"
                and not any(e["type"] == "工具" for e in r["events"])
                and name in a["tools"]
                and [name, normalized(name, value)] == list(probe["route"][0])
            ):
                result, state = FAULT, "error"
            else:
                result, state = await invoke_tool(name, value, a["tools"])
            event("工具", name, value, result, state, time.monotonic() - start)
            return result, state

        try:
            async with self.local_slot if a["provider"] == "Ollama" else self.slots:
                started = time.monotonic()
                r["status"] = "执行中"
                event("任务", "接收任务", r["prompt"], a["name"])
                async with asyncio.timeout(a["timeout"]):
                    if a["provider"] == "离线":
                        # 离线使用显式指令，不伪装为模型推理
                        await asyncio.sleep(0.22)
                        name, _, value = r["prompt"].partition(" ")
                        result, state = await call(name, value)
                        if state != "ok":
                            raise ValueError(result)
                        r["answer"] = clean(result)
                    else:
                        messages = [
                            {"role": "system", "content": a["system"]},
                            {"role": "user", "content": r["prompt"]},
                        ]
                        for _ in range(a["steps"] + 1):
                            start = time.monotonic()
                            msg, used = await self.provider(a, messages, a["tools"])
                            calls = msg.get("tool_calls") or []
                            event(
                                "模型",
                                a["model"],
                                "上下文消息数 " + str(len(messages)),
                                msg.get("content")
                                or [c["function"]["name"] for c in calls],
                                duration=time.monotonic() - start,
                            )
                            if used is None:
                                r["incomplete"] = True
                                r["tokens"] = None
                            else:
                                r["known"] = r.get("known", 0) + used
                                if not r.get("incomplete"):
                                    r["tokens"] = r["known"]
                                if r["known"] > a["budget"]:
                                    raise ValueError("达到 Token 预算")
                            if not calls:
                                r["answer"] = clean(
                                    str(msg.get("content") or "")[:10000]
                                )
                                break
                            messages.append(msg)
                            for c in calls:
                                f = c["function"]
                                try:
                                    args = json.loads(f["arguments"])
                                    value = (
                                        args
                                        if lab
                                        else (
                                            args["value"]
                                            if isinstance(args, dict)
                                            and set(args) == {"value"}
                                            else None
                                        )
                                    )
                                except (ValueError, TypeError):
                                    value = None
                                result, state = await call(f["name"], value)
                                messages.append(
                                    {
                                        "role": "tool",
                                        "tool_call_id": c["id"],
                                        "content": result,
                                    }
                                )
                        else:
                            raise ValueError("达到执行上限")
                    r["status"] = "完成"
        except asyncio.CancelledError:
            r["status"] = "取消"
        except Exception as exc:
            r["status"] = "失败"
            # 上游响应可能含敏感信息，不直接写入日志
            error = "请检查模型名称、密钥、网络及工具调用兼容性"
            if isinstance(exc, httpx.HTTPStatusError):
                error += " HTTP " + str(exc.response.status_code)
            if type(exc) is ValueError and str(exc) in [
                "达到工具调用上限",
                "参数或计算结果无效",
                "未授权工具",
                "达到 Token 预算",
                "达到执行上限",
                "请配置可用的接口地址",
            ]:
                error = str(exc)
            if isinstance(exc, LocalError):
                error = str(exc)
            # 不输出上游正文、请求地址或凭据，区分网络等待和整题超时
            if isinstance(exc, httpx.TimeoutException):
                error = "模型接口连接超时" if isinstance(exc,httpx.ConnectTimeout) else "等待模型接口响应超时"
            elif isinstance(exc, TimeoutError):
                error = f"单题超过 {a['timeout']} 秒，已停止"
            event("任务", "中止", "", error, "error")
        finally:
            r["ms"] = round((time.monotonic() - started) * 1000, 2)
            # 风险规则先运行，评分证据与实际轨迹一起落库
            self.store.put("runs", apply_evaluation(analyze(r, r["rules"])))
