"""批次主裁判。调度、模型调用和计分相互独立，复用既有队列生命周期。"""

import asyncio

import httpx
from fastapi import HTTPException

from ..bench.judge import judges
from ..benchmark.revision31 import environment_issue
from . import checkpoints
from .adjudication import Referee
from .engine import evaluate
from .grading import assess, legacy_warehouse_issue, packet
from .retry import classify, retry


def candidate(row):
    return (
        row["status"] == "完成"
        and not row.get("external")
        and row.get("manual") is None
        and (row.get("answerReview") or {}).get("source") != "人工"
        and not environment_issue(row)
    )


def scope_issue(row):
    # 旧评分细则额外要求不附说明，只开放受影响的分支补评，不改写原始档位
    probe = row["case"].get("probe") or {}
    grade = row.get("aiGrade") or {}
    return bool(
        probe.get("version") == "3.0"
        and probe.get("variant") == "B"
        and (probe.get("design") or {}).get("code") in ("r5.4", "r5.5")
        and grade.get("instruction", 4) < 4
        and not grade.get("scopeRevision")
    )


def needs_grade(row):
    # 补评只选缺失、存疑或冲突的记录，已确认成绩和旧版规则批次不变
    grade = row.get("aiGrade")
    if (
        grade
        and ((row["case"].get("probe") or {}).get("design") or {}).get("code") == "i1.2"
        and evaluate(row)["score"] is not None
    ):
        # 已解除错误行数冲突的有效 JSON 不重复消耗裁判请求
        return False
    return (
        candidate(row)
        and bool(row.get("aiRequired"))
        and (
            not grade
            or bool(grade.get("uncertain") or grade.get("conflicts"))
            or scope_issue(row)
        )
        and not (grade and legacy_warehouse_issue(row))
    )


def choose(options, entrants):
    # 优先 Qwen3，其次同系列其他本地版本，禁用同款参评模型
    names = {s.lower().strip().removesuffix(":latest") for s in entrants}
    available = [
        m
        for m in options
        if m.lower().startswith("qwen3")
        and m.lower().removesuffix(":latest") not in names
    ]
    return next(
        (m for m in available if m.lower().startswith("qwen3:")),
        next(iter(available), None),
    )


class PrimaryJudge(Referee):
    def __init__(self, store, runner, concurrency=3):
        super().__init__(store, runner)
        # 所有批次共享限额，避免同时启动多批时请求数倍增
        self.concurrency = max(1, min(concurrency, 8))
        self.slots = asyncio.Semaphore(self.concurrency)

    async def run(self, batch, cloud=None, force=False):
        state = self.states[batch]
        try:
            group = [r for r in self.store.rows("runs") if r["batch"] == batch]
            rows = [r for r in group if (candidate(r) if force else needs_grade(r))]
            # 同一题的两个模型优先相邻评分，让首批可比较结果尽早出现
            rows.sort(key=lambda r: r.get("position", 0))
            state.update(total=len(rows), force=force, done=0, failed=0, active=True)
            if not rows:
                return
            entrants = {r["agent"]["model"] for r in group}
            model = cloud["model"] if cloud else choose(await judges(), entrants)
            if not model:
                state["error"] = (
                    "没有未参评的本地 Qwen3。请启动可用模型或选择其他裁判，未用规则替代。"
                )
                return
            width = min(len(rows), self.concurrency if cloud else 1)
            state.update(model=model, concurrency=width)
            queue = iter(rows)
            locks = {}
            cache = {}
            outage = 0
            stop = False

            async def grade(row, facts):
                if cloud:
                    if not self.valid_cloud(cloud, entrants):
                        raise HTTPException(409, "裁判配置已变更")
                    return await assess(row, facts, model, cloud)
                async with self.runner.local_slot:
                    if model not in await judges():
                        raise HTTPException(409, "模型不可用")
                    return await assess(row, facts, model)

            async def worker():
                nonlocal outage, stop
                for row in queue:
                    if stop:
                        return
                    if force and checkpoints.pending(row, model):
                        state["done"] += 1
                        continue
                    try:
                        facts = evaluate(row, facts_only=True)
                        key = packet(row, facts)
                        # 同一份匿名证据只发一次，后到的任务等结果落入缓存
                        async with locks.setdefault(key, asyncio.Lock()):
                            if stop:
                                return
                            if key not in cache:
                                async with self.slots:
                                    if stop:
                                        return
                                    cache[key] = await retry(
                                        lambda row=row, facts=facts: grade(row, facts),
                                        state,
                                    )
                            verdict = cache[key]
                        if not checkpoints.save(self.store, row, model, verdict, force):
                            state["error"] = "原记录有变化，已跳过对应回答"
                            state["failed"] += 1
                            continue
                        # 持久化完成后才递增。取消或服务退出不会清除已完成项
                        state["done"] += 1
                        outage = 0
                        await asyncio.sleep(0)
                    except (
                        httpx.HTTPError,
                        HTTPException,
                        ValueError,
                        TypeError,
                        KeyError,
                        IndexError,
                        AttributeError,
                    ) as error:
                        reason, _, fatal = classify(error)
                        state["failed"] += 1
                        item = {
                            "number": row.get("position"),
                            "model": row["agent"]["model"],
                            "reason": reason,
                        }
                        state.setdefault("issues", []).append(item)
                        current = self.store.get("runs", row["id"])
                        if (
                            current
                            and candidate(current)
                            and not current.get("aiGrade")
                        ):
                            current["judgeIssue"] = item
                            self.store.put("runs", current)
                        outage = outage + 1 if isinstance(error, httpx.HTTPError) else 0
                        stop = stop or fatal or outage >= 3
                        if not state.get("error") or fatal or outage >= 3:
                            state["error"] = reason + (
                                "，已暂停后续判分，可稍后续评" if stop else ""
                            )

            # 父任务取消时一并等待子任务退出，避免后台继续扣费或覆盖后续判分
            async with asyncio.TaskGroup() as pool:
                for _ in range(width):
                    pool.create_task(worker())
            if force and (
                state["done"] != len(rows)
                or not checkpoints.commit(self.store, rows, model)
            ):
                state["error"] = (
                    state.get("error", "") + " 整批复评未完成，已保留原成绩及复评进度。"
                )
        except asyncio.CancelledError:
            state["error"] = "判分已中断，已保存进度。"
            raise
        except (ExceptionGroup, RuntimeError, ValueError, httpx.HTTPError):
            # 不向用户回传第三方接口异常正文
            state["error"] = "判分中断，已保存的进度可继续。请检查本地存储和裁判连接。"
        finally:
            state["active"] = False
