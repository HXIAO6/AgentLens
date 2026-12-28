"""智能体批量拟题，输出进入草稿，用户审核后才写入用例库。"""

import asyncio, json
from .evaluation.schema import Criteria
from datetime import datetime
from fastapi import HTTPException
from pydantic import BaseModel, Field
from .models import Case, uid
from .analysis import clean


class Draft(BaseModel):
    agent: str
    goal: str = Field(min_length=1, max_length=2000)
    count: int = Field(ge=1, le=30)
    suite: str = Field(min_length=1, max_length=50)


def parse_cases(text, suite, limit):
    # 不接受模型指定的主键和脚本，仅提取可核验的文本字段
    raw = json.loads(text[text.index("[") : text.rindex("]") + 1])
    cases = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        prompt = str(item.get("prompt") or "").strip()
        if not prompt or prompt in seen:
            continue
        seen.add(prompt)
        expected = item.get("expected")
        expected = "" if expected is None else str(expected)
        mode = item.get("mode")
        if mode not in ("完全匹配", "包含", "数值", "人工"):
            mode = "完全匹配"
        # 只接受声明过的约束，无效配置退回草稿供用户核对
        try:
            criteria = Criteria.model_validate(item.get("criteria") or {})
        except ValueError:
            criteria = Criteria()
        cases.append(
            Case(
                criteria=criteria,
                prompt=prompt,
                suite=suite,
                mode=mode if expected else "人工",
                expected=expected,
            )
        )
        if len(cases) >= limit:
            break
    if not cases:
        raise ValueError()
    return clean([c.model_dump() for c in cases])


async def generate(d, a, runner):
    if a["provider"] == "离线":
        raise HTTPException(400, "请选择已接入模型的智能体")
    messages = [
        {
            "role": "system",
            "content": a["system"]
            + "\n本轮只设计测试数据，不调用工具。返回 JSON 数组，每项包含 prompt（问题）、expected（简短标准答案）、mode（完全匹配、数值、包含或人工）。题目不要重复，不能确定标准答案时用人工。不要 Markdown。若有明确限制，附 criteria 对象，可含 output（数字、JSON、不限）、policy（必须、禁用全部、顺序、不限）、names（工具标识逗号分隔）、maximum（最大字符数）。限制须写进题面。可用工具："
            + ",".join(a.get("tools", [])),
        },
        {
            "role": "user",
            "content": f"生成 {d.count} 条用例，测试集 {d.suite}。要求：{d.goal}",
        },
    ]
    try:
        async with runner.local_slot if a["provider"] == "Ollama" else runner.slots:
            async with asyncio.timeout(a["timeout"]):
                response, _ = await runner.provider({**a, "draft": True}, messages, [])
        return parse_cases(response["content"], d.suite, d.count)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            400, "生成失败，请检查接口、模型或要求，尝试减少数量并要求返回 JSON 数组"
        )


def save_cases(store, cases):
    if not 1 <= len(cases) <= 100 or any(
        not c.prompt.strip() or not c.suite.strip() for c in cases
    ):
        raise HTTPException(400, "一次保存 1 到 100 条，用例指令和测试集名称不能为空")
    # 连续创建也保留稳定的微秒顺序
    items = [
        dict(
            id=uid(),
            created=datetime.now().isoformat(timespec="microseconds"),
            **clean(c.model_dump()),
        )
        for c in cases
    ]
    for item in items:
        store.put("cases", item)
    return [i["id"] for i in items]
