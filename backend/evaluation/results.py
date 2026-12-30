"""统一结果目录。仅读取历史快照，不重新执行被测模型或智能体。"""

from collections import defaultdict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StrictBool

from ..analysis import clean
from ..models import now
from .adjudication import cloud_target
from .primary import candidate, needs_grade, scope_issue
from .checkpoints import pending as has_checkpoint
from .fixed import MODEL
from ..benchmark.revision31 import environment_issue
from .engine import evaluate
from .rubric import automatic
from .summary import align, average, summarize


class BatchRemoval(BaseModel):
    # 只接受用户明确确认的批次编号及对应记录数
    confirm: StrictBool
    items: dict[str, int] = Field(min_length=1)


class Manual(BaseModel):
    passed: StrictBool
    reason: str = Field(min_length=1, max_length=500)


def rows_for(store, key):
    rows = [r for r in store.rows("runs") if r["batch"] == key]
    if not rows:
        raise HTTPException(404, "找不到该批次")
    return rows


def card(rows, names, states):
    first = rows[0]
    key = first["batch"]
    pending = sum(r["status"] in ("排队中", "执行中") for r in rows)
    state = states.get(key, {})
    models = list(dict.fromkeys(r["agent"]["model"] for r in rows))
    # 目录和详情复用同一份对齐和评分结果
    summary = summarize(rows)
    group = summary["questions"]
    common = []
    reviews = failed = judged = waiting = 0
    for q in group:
        line = q["items"]
        values = [r["evaluation"] for r in line]
        waiting += sum(v["label"] == "等待裁判" for v in values)
        reviews += sum(v["label"] == "待复核" for v in values)
        judged += sum(bool(r.get("decision")) for r in line)
        failed += sum(v["label"] == "执行失败" for v in values)
        if q["valid"]["score"]:
            common.append([v["comparisonScore"] for v in values])
    scores = []
    if common:
        for m in summary["models"]:
            scores.append(
                {
                    "name": m["model"]
                    if sum(x["model"] == m["model"] for x in summary["models"]) == 1
                    else m["name"],
                    "score": m["ranking"],
                }
            )
    return {
        "id": key,
        "kind": 3
        if first["case"].get("probe") and not first.get("custom_dataset")
        else 13,
        "name": names.get(key)
        or first.get("batch_name")
        or first["case"].get("suite")
        or first["agent"]["name"],
        "created": max(r["date"] for r in rows),
        "models": models,
        "count": len(rows),
        "questions": len(group),
        "common": len(common),
        "repairCount": sum(
            any(item["evaluation"].get("environmentIssue") for item in q["items"])
            for q in group
        ),
        "scores": scores,
        "pending": pending,
        "review": reviews,
        "judged": judged,
        "failed": failed,
        "judge": state,
        "ai": any(r.get("aiRequired") for r in rows),
        "waiting": waiting,
        "status": "执行中"
        if pending
        else "判分中"
        if state.get("active")
        else "等待裁判"
        if waiting
        else "部分未计分"
        if reviews
        else "有异常"
        if failed
        else "已完成",
    }


def task_card(b):
    jobs = b["jobs"]
    # 行为评估展示观测覆盖度，不把运行结束或耗时当成验收分。
    if b.get("passive"):
        return dict(
            id="task-" + b["id"],
            kind=14,
            passive=True,
            name=b["name"],
            created=b["created"],
            models=[j["name"] for j in jobs],
            count=len(jobs),
            questions=1,
            common=0,
            scores=[],
            pending=sum(j["status"] in ("等待", "执行中") for j in jobs),
            review=0,
            observed=sum(bool(j.get("observation")) for j in jobs),
            failed=sum(bool(j.get("error")) for j in jobs),
            status=b["status"],
        )
    by = defaultdict(dict)
    for j in jobs:
        by[j["target"]][j["case"]] = j
    shared = [
        key
        for key in b["tasks"]
        if all(
            key in data
            and data[key].get("score") is not None
            and not data[key].get("error")
            and data[key]["status"] == "完成"
            for data in by.values()
        )
    ]
    scores = [
        {
            "name": next(iter(data.values()))["name"],
            "score": average([data[k]["score"] for k in shared]),
        }
        for data in by.values()
    ]
    return {
        "id": "task-" + b["id"],
        "kind": 14,
        "name": b["name"],
        "created": b["created"],
        "models": [m["name"] for m in scores],
        "count": len(jobs),
        "questions": len(b["tasks"]),
        "common": len(shared),
        "scores": scores if shared else [],
        "pending": sum(j["status"] in ("等待", "执行中", "盲评中") for j in jobs),
        "review": 0,
        "failed": sum(bool(j.get("error")) for j in jobs),
        "status": b["status"],
    }


def is_result(row):
    # 永久删除与结果目录采用同一范围，避免误删演示、导入日志和观测记录
    return (
        row["source"] != "演示"
        and not row.get("external")
        and (
            "position" in row or row["case"].get("expected") or row["case"].get("tool")
        )
    )


def routes(store, referee):
    router = APIRouter(prefix="/api/results")

    @router.get("")
    def index():
        groups = defaultdict(list)
        names = {b["id"]: b["name"] for b in store.rows("batch_names")}
        for r in store.rows("runs"):
            # 单独导入的日志、演示和非评测工作流仍从运行明细访问
            if is_result(r):
                groups[r["batch"]].append(r)
        cards = [card(items, names, referee.states) for items in groups.values()]
        cards.extend(task_card(b) for b in store.rows("bench"))
        hidden = {v["id"] for v in store.rows("removed_results")}
        return sorted(
            [{**c, "hidden": c["id"] in hidden} for c in cards],
            key=lambda c: c["created"],
            reverse=True,
        )

    @router.post("/{key}/visibility")
    async def visibility(key: str, hidden: bool):
        # 旧回收站仅允许恢复，已有条目不自动清理
        if hidden:
            raise HTTPException(409, "请刷新页面后使用永久删除")
        store.remove("removed_results", key)
        return True

    @router.post("/delete-selected")
    async def erase_many(body: BatchRemoval):
        # 统一校验后才写库，避免部分批次被删除
        if not body.confirm:
            raise HTTPException(400, "请确认永久删除")
        groups = {key: set() for key in body.items}
        for row in store.rows("runs"):
            key = row["batch"]
            if key not in groups or key.startswith("task-") or not is_result(row):
                continue
            if row["status"] in ("排队中", "执行中"):
                raise HTTPException(409, "所选批次仍在运行，未删除任何记录")
            groups[key].add(row["id"])
        for key, count in body.items.items():
            if key.startswith("task-"):
                b = store.get("bench", key[5:])
                if (
                    not b
                    or b["status"] == "运行中"
                    or any(
                        j.get("status") in ("等待", "执行中", "盲评中")
                        for j in b["jobs"]
                    )
                ):
                    raise HTTPException(409, "任务批次不存在或尚未结束")
                size = len(b["jobs"])
            else:
                if (
                    not groups[key]
                    or key in referee.jobs
                    or referee.states.get(key, {}).get("active")
                ):
                    raise HTTPException(409, "请确认批次存在且判分已结束")
                size = len(groups[key])
            if size != count:
                raise HTTPException(409, "批次已变化，请刷新后重新确认")
        store.erase_results(groups)
        for key in groups:
            referee.states.pop(key, None)
        return {"deleted": len(groups)}

    @router.post("/{key}/delete")
    async def erase(key: str, count: int, confirm: bool):
        # 单批操作与批量操作共用检查及事务
        await erase_many(BatchRemoval(confirm=confirm, items={key: count}))
        return True

    @router.post("/{key}/pause")
    async def pause(key: str):
        # 只取消该批在途任务，已经提交的判分不回滚
        import asyncio

        job = referee.jobs.get(key)
        if job:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            referee.states[key]["active"] = False
        return True

    @router.get("/{key}/review")
    async def progress(key: str):
        rows = rows_for(store, key)
        return {
            "active": False,
            # 优先展示当前进度，服务重启后读取留存的失败原因
            "issues": [
                r["judgeIssue"]
                for r in rows
                if r.get("judgeIssue") and not r.get("aiGrade")
            ],
            **referee.states.get(key, {}),
            # 前端显示的可补评数量与实际调度范围保持一致
            "available": sum(needs_grade(r) for r in rows),
            "pausable": True,
            "saved": sum(bool(r.get("aiGrade")) for r in rows),
            "scopeReview": sum(scope_issue(r) for r in rows),
            "blocked": sorted(
                {r.get("position", 0) for r in rows if environment_issue(r)}
            ),
            "staged": sum(1 for r in rows if has_checkpoint(r, MODEL) and candidate(r)),
            "autoReview": True,
            "repeatable": sum(candidate(r) for r in rows),
        }

    @router.post("/{key}/review")
    async def review(key: str, judge_id: str = "", force: bool = False):
        rows = rows_for(store, key)
        if any(r["status"] in ("排队中", "执行中") for r in rows):
            raise HTTPException(409, "请等待评测结束")
        cloud = cloud_target(store, judge_id, {r["agent"]["model"] for r in rows})
        if not cloud:
            raise HTTPException(400, "请确认使用固定裁判模型复评")
        # 历史批次也走完整的答案、过程和指令评审
        if key in referee.jobs:
            raise HTTPException(409, "本批次正在判分，请勿重复提交")
        if not force and any(has_checkpoint(r, MODEL) for r in rows):
            raise HTTPException(409, "当前有未发布的整批复评，请先继续整批复评")
        referee.start(key, cloud, force)
        return True

    @router.post("/answer/{rid}")
    async def manual(rid: str, body: Manual):
        row = store.get("runs", rid)
        if (
            not row
            or row["status"] != "完成"
            or row.get("external")
            # 不为纯工具序列或已整体裁决的记录新增答案维度
            or row["case"]["mode"] == "序列"
            or row.get("manual") is not None
            or not body.reason.strip()
        ):
            raise HTTPException(400, "请核对记录并填写判分依据")
        if row.get("answerReview"):
            row.setdefault("answerHistory", []).append(row["answerReview"])
        row["answerReview"] = {
            "source": "人工",
            "passed": body.passed,
            "reason": clean(body.reason.strip()),
            "date": now(),
        }
        store.put("runs", row)
        return evaluate(row)

    @router.get("/{key}/repeat")
    def repeat(key: str, repair: bool = False):
        # 只返回重跑参数，创建新批次仍经过原有接口的权限和容量检查
        if key.startswith("task-"):
            raise HTTPException(409, "行为评估仅观测，请新建任务对比")
        rows = rows_for(store, key)
        common = align(rows)
        if not common or sum(map(len, common)) != len(rows):
            raise HTTPException(409, "批次题目不完整，请重新选题")
        cases = [g[0]["case"] for g in common]
        if repair:
            # 任一模型受旧环境影响，所有模型都在同一新版场景中重新作答
            from ..benchmark.catalog import LATEST, build

            cases = []
            for pair in common:
                if not any(environment_issue(r) for r in pair):
                    continue
                p = pair[0]["case"]["probe"]
                cases.append(
                    build(
                        p["design"]["code"],
                        p["seed"],
                        p["variant"] == "B",
                        f"题库修订 v{LATEST}",
                        LATEST,
                    ).model_dump()
                )
            if not cases:
                raise HTTPException(409, "没有需要修复的旧题")
        return {
            "scoring": "adaptive" if automatic(rows[0]) else "fixed",
            "custom_dataset": rows[0].get("custom_dataset", False),
            "agents": [r["agent"]["id"] for r in common[0]],
            "cases": cases,
            "weights": rows[0].get("weights") or {},
        }

    return router
