"""批次主裁判。调度、模型调用和计分相互独立，复用既有队列生命周期。"""

import httpx
from fastapi import HTTPException

from ..bench.judge import judges
from .adjudication import Referee
from .engine import evaluate
from .grading import assess, legacy_warehouse_issue, packet
from .retry import classify, retry


def candidate(row):
    return (
        row["status"] == "完成"
        and not row.get("external")
        and row.get("manual") is None
    )


def needs_grade(row):
    # 补评只选缺失、存疑或冲突的记录，已确认成绩和旧版规则批次不变
    grade = row.get("aiGrade")
    return (
        candidate(row)
        and bool(row.get("aiRequired"))
        and (not grade or bool(grade.get("uncertain") or grade.get("conflicts")))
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
    async def run(self, batch, cloud=None, force=False):
        state = self.states[batch]
        try:
            group = [r for r in self.store.rows("runs") if r["batch"] == batch]
            rows = [r for r in group if (candidate(r) if force else needs_grade(r))]
            state["total"] = len(rows)
            if not rows:
                return
            entrants = {r["agent"]["model"] for r in group}
            model = cloud["model"] if cloud else choose(await judges(), entrants)
            if not model:
                state["error"] = (
                    "没有未参评的本地 Qwen3。请启动可用模型或选择其他裁判，未用规则替代。"
                )
                return
            state["model"] = model
            cache = {}
            staged = []
            # 单条畸形输出不应阻断后面的题，连续服务故障时才暂停整批
            outage = 0
            for row in rows:
                try:
                    facts = evaluate(row, facts_only=True)
                    # 缓存键包含轨迹。最终答案相同但路径不同必须分别评分
                    key = packet(row, facts)
                    if key not in cache:

                        async def grade(row=row, facts=facts):
                            if cloud:
                                if not self.valid_cloud(cloud, entrants):
                                    raise HTTPException(409, "裁判配置已变更")
                                return await assess(row, facts, model, cloud)
                            async with self.runner.local_slot:
                                if model not in await judges():
                                    raise HTTPException(409, "模型不可用")
                                return await assess(row, facts, model)

                        cache[key] = await retry(grade, state)
                    outage = 0
                    staged.append((row, cache[key]))
                    state["done"] += 1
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
                    state["failed"] = state.get("failed", 0) + 1
                    state["error"] = reason
                    item = {
                        "number": row.get("position"),
                        "model": row["agent"]["model"],
                        "reason": reason,
                    }
                    state.setdefault("issues", []).append(item)
                    # 保存可安全展示的摘要，重启后仍能定位漏评项
                    current = self.store.get("runs", row["id"])
                    if current and candidate(current) and not current.get("aiGrade"):
                        current["judgeIssue"] = item
                        self.store.put("runs", current)
                    outage = outage + 1 if isinstance(error, httpx.HTTPError) else 0
                    if fatal or outage >= 3:
                        state["error"] = reason + "，已暂停后续判分，可稍后补评"
                        break
            # 对旧批次整批切换，防止失败后把不同评分版本混在一起
            if (
                force
                and len(staged) != len(rows)
                and any(r.get("aiGrade") or not r.get("aiRequired") for r in group)
            ):
                state["error"] = (
                    state.get("error", "") + "。整批复评未完成，已保留原成绩。"
                )
                return
            for old, grade in staged:
                current = self.store.get("runs", old["id"])
                if (
                    not current
                    or not candidate(current)
                    or any(current[k] != old[k] for k in ("case", "answer", "events"))
                ):
                    continue
                if current.get("aiGrade"):
                    current.setdefault("aiHistory", []).append(current["aiGrade"])
                current.pop("judgeIssue", None)
                current.update(aiRequired=True, aiGrade=grade)
                self.store.put("runs", current)
        finally:
            state["active"] = False
