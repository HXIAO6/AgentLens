"""原地复评不请求模型。保留上次机器结果和人工裁决记录。"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from .engine import apply_evaluation
from .schema import Weights
from .summary import summarize
from ..models import now
from ..analysis import analyze


class Selection(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=900)
    paired: bool = True
    # 固定权重评完后，可以恢复同一批次的按题型评分
    adaptive: bool = False
    weights: Weights | None = None


def routes(store, service):
    router = APIRouter(prefix="/api/evaluation")

    def select(body):
        records = [store.get("runs", key) for key in dict.fromkeys(body.ids)]
        if any(r is None for r in records) or len({r["batch"] for r in records}) != 1:
            raise HTTPException(400, "请在同一批次内选择有效记录")
        return records

    @router.post("/compare")
    def compare(body: Selection):
        return summarize(
            select(body),
            body.weights.model_dump() if body.weights else None,
            body.paired,
        )

    @router.post("/rescore")
    async def rescore(body: Selection):
        rows = select(body)
        if any(r["status"] in ("排队中", "执行中") for r in rows):
            raise HTTPException(409, "请等待本批次完成")
        for r in rows:
            r.setdefault("reviews", []).append(
                dict(
                    date=now(),
                    scoring=r.get("scoring"),
                    passed=r["passed"],
                    evaluation=r.get("evaluation"),
                    alerts=r["alerts"],
                    rules=r["rules"],
                )
            )
            if body.adaptive:
                r["scoring"] = "adaptive"
            elif body.weights:
                # 手动保存的权重优先于按题型自动选取的配比
                r["scoring"] = "fixed"
                r["weights"] = body.weights.model_dump()
            apply_evaluation(analyze(r, service.rules()))
            store.put("runs", r)
        return len(rows)

    return router
