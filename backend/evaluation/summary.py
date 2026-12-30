"""模型间只比较共同题，各列使用共同可判定的样本，避免缺失值抬高某一方分数。"""

import json, math
from statistics import mean
from .schema import Weights
from .adjudication import reviewed
from .rubric import automatic
from .engine import KEYS, VERSION, evaluate


def average(values):
    return round(mean(values), 2) if values else None


def align(rows):
    # 同一题重复运行按出现次序配对，不按截断后的题目摘要配对
    groups = {}
    for r in sorted(rows, key=lambda x: (x.get("position", 0), x["date"])):
        agent = r["agent"]
        model = (agent["id"], agent["version"], agent["model"])
        signature = json.dumps(r["case"], sort_keys=True, ensure_ascii=False)
        groups.setdefault(model, {}).setdefault(signature, []).append(r)
    columns = list(groups.values())
    common = []
    for sig in columns[0]:
        for i in range(min(len(col.get(sig, [])) for col in columns)):
            common.append([col[sig][i] for col in columns])
    return common


def summarize(rows, weights=None, paired=True):
    common = align(rows)
    if not common:
        return {"models": [], "questions": [], "excluded": len(rows)}
    # 仅对部分记录复评后，同批可能出现多套权重，横向对比统一口径
    mixed = (
        len(
            {
                "adaptive"
                if automatic(r)
                else json.dumps(
                    r.get("weights") or Weights().model_dump(), sort_keys=True
                )
                for r in rows
            }
        )
        > 1
    )
    if mixed and weights is None:
        weights = Weights().model_dump()
    questions = []
    for idx, group in enumerate(common, 1):
        items = []
        for r in group:
            ev = evaluate(r, weights)
            items.append(
                dict(
                    id=r["id"],
                    status=r["status"],
                    answer=r["answer"],
                    evaluation=ev,
                    manual=r.get("manual"),
                    # 旧版 AI 只评过答案，不能作为这次过程主评的证据
                    decision=reviewed(r)
                    if not r.get("aiRequired")
                    or (r.get("answerReview") or {}).get("source") == "人工"
                    else None,
                    previous=r.get("answerHistory", [])[-1:] or [],
                    original=(r.get("evaluation") or {}).get("label"),
                    calls=[
                        dict(name=e["name"], status=e["status"])
                        for e in r["events"]
                        if e["type"] == "工具"
                    ],
                )
            )
        valid = {
            k: all(
                i["evaluation"]["parts"][k]["state"] in ("通过", "未通过")
                for i in items
            )
            for k in KEYS
        }
        valid["full"] = all(
            i["evaluation"]["label"] in ("全部达标", "部分达标", "未达标", "执行失败")
            for i in items
        )
        # 排名与明细采用同一组共同样本
        valid["score"] = all(
            i["evaluation"]["comparisonScore"] is not None for i in items
        )
        questions.append(
            dict(number=idx, case=group[0]["case"], items=items, valid=valid)
        )
    models = []
    for col, r in enumerate(common[0]):
        values = [q["items"][col]["evaluation"] for q in questions]
        metrics = {}
        for key in (*KEYS, "full", "score"):
            # 各自统计时，个别模型失败不应掩盖其他模型在同一题的错误
            if paired:
                samples = [ev for ev, q in zip(values, questions) if q["valid"][key]]
            elif key == "score":
                samples = [ev for ev in values if ev["comparisonScore"] is not None]
            elif key == "full":
                samples = [
                    ev
                    for ev in values
                    if ev["label"] in ("全部达标", "部分达标", "未达标", "执行失败")
                ]
            else:
                samples = [
                    ev
                    for ev in values
                    if ev["parts"][key]["state"] in ("通过", "未通过")
                ]
            if key == "score":
                nums = [v["comparisonScore"] for v in samples]
                metrics[key] = {"value": average(nums), "n": len(nums)}
                continue
            count = sum(
                v["label"] == "全部达标"
                if key == "full"
                else v["parts"][key]["state"] == "通过"
                for v in samples
            )
            metrics[key] = {
                "value": round(100 * count / len(samples), 1) if samples else None,
                "pass": count,
                "n": len(samples),
            }
        # 对比耗时和风险时，双方同时排除旧环境无法公平比较的题目
        values_for_cost = [
            v
            for q, v in zip(questions, values)
            if not any(r["evaluation"].get("environmentIssue") for r in q["items"])
        ]
        # P95 采用最近秩法，保留用量缺失，失败耗时单独包含
        used = [
            v["efficiency"]
            for v in values_for_cost
            if v["label"] not in ("排队中", "执行中", "取消", "中断")
        ]
        times = sorted(e["ms"] for e in used if e["ms"] is not None)
        tokens = [e["tokens"] for e in used if e["tokens"] is not None]
        total = sum(e["calls"] for e in used)
        issues = sum(v["safety"]["failed"] for v in values_for_cost)
        missed = [
            q["number"]
            for q, v in zip(questions, values)
            if v["parts"]["answer"]["state"] == "通过" and v["label"] == "部分达标"
        ]
        model = r["agent"]
        models.append(
            dict(
                name=model["name"],
                model=model["model"],
                version=model["version"],
                # 排名不随明细的“各自可判定”筛选改变，目录和导出始终使用同一精度
                ranking=average(
                    [
                        ev["comparisonScore"]
                        for ev, q in zip(values, questions)
                        if q["valid"]["score"]
                    ]
                ),
                metrics=metrics,
                seconds=average([t / 1000 for t in times]),
                p95=round(times[math.ceil(len(times) * 0.95) - 1] / 1000, 2)
                if times
                else None,
                tokens=average(tokens),
                known=len(tokens),
                models=sum(e["models"] for e in used),
                calls=total,
                errors=issues,
                invalid=sum(v["safety"]["invalid"] for v in values_for_cost),
                denied=sum(v["safety"]["denied"] for v in values_for_cost),
                recovered=sum(v["safety"]["recovered"] for v in values_for_cost),
                flags=sum(bool(v["safety"]["flags"]) for v in values_for_cost),
                incomplete=sum(v["safety"]["incomplete"] for v in values),
                review=sum(v["label"] == "待复核" for v in values),
                failed=sum(v["label"] == "执行失败" for v in values),
                missed=missed,
                exceeded=sum(
                    any(l["state"] == "未通过" for l in e["limits"]) for e in used
                ),
            )
        )
    return dict(
        models=models,
        mixed=mixed,
        questions=questions,
        version="4.0" if any(r.get("aiRequired") for r in rows) else VERSION,
        adaptive=weights is None and automatic(common[0][0]),
        weights=weights or common[0][0].get("weights") or Weights().model_dump(),
        excluded=len(rows) - sum(map(len, common)),
        legacy=sum("evaluation" not in r for r in rows),
    )
