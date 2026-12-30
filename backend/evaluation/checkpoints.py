"""将判分进度绑定到原回答。初评随判随存，整批复评先暂存再统一发布。"""

import json
from hashlib import sha256


def identity(row, model):
    # 只保存输入摘要，不复制对话或认证信息。题目、回答或轨迹改变时不能沿用旧进度
    payload = [
        model,
        row["case"],
        row["answer"],
        row["events"],
        row.get("aiGrade"),
        row.get("answerReview"),
    ]
    return sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def pending(row, model):
    item = row.get("pendingGrade")
    return item and item["key"] == identity(row, model)


def publish(row, grade):
    if row.get("aiGrade"):
        row.setdefault("aiHistory", []).append(row["aiGrade"])
    row.pop("pendingGrade", None)
    row.pop("judgeIssue", None)
    row.update(aiRequired=True, aiGrade=grade)


def save(store, old, model, grade, force):
    current = store.get("runs", old["id"])
    if (
        not current
        or current.get("manual") is not None
        or current["status"] != "完成"
        or identity(current, model) != identity(old, model)
    ):
        return False
    if force:
        current["pendingGrade"] = {
            "key": identity(current, model),
            "model": model,
            "grade": grade,
        }
        current.pop("judgeIssue", None)
    else:
        publish(current, grade)
    store.put("runs", current)
    return True


def commit(store, rows, model):
    # 发布前再次检查全组，删除、人工修改及输入变化都不能被旧请求覆盖
    fresh = [store.get("runs", r["id"]) for r in rows]
    if not all(
        r and r["status"] == "完成" and r.get("manual") is None and pending(r, model)
        for r in fresh
    ):
        return False
    for row in fresh:
        publish(row, row["pendingGrade"]["grade"])
    store.publish_reviews(fresh)
    return True
