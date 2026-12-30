"""场景配额、扩充及近似重复检查。规划阶段不调用任何模型。"""

import re
import unicodedata
from collections import Counter

LEVELS = ("基础", "进阶", "挑战")
RATIOS = {"均衡": (1, 2, 1), "入门": (6, 3, 1), "高难": (1, 3, 6)}
GUIDANCE = {
    "基础": "一个明确判断或提取步骤，不设置无关陷阱",
    "进阶": "组合两种约束或关联两条材料，需排除无关信息",
    "挑战": "跨记录依赖、规则优先级或例外冲突，给足推导所需依据",
}
ANGLES = (
    "正向判断",
    "逆向核验",
    "比较可行方案",
    "纠正错误结论",
    "状态变化",
    "筛选例外",
    "归纳证据",
    "处理更正",
    "约束取舍",
    "核对前后差异",
)


def schedule(aspects, count, profile, existing):
    # 平衡扩充后的切片覆盖，优先补齐薄弱项；难度使用累计最大缺额，避免每批重新取整
    counts = Counter((r.get("scenario") or {}).get("aspect") for r in existing)
    allocated = Counter()
    per_slice = Counter()
    weights = RATIOS[profile]
    slots = []
    for i in range(count):
        aspect = min(aspects, key=lambda x: (counts[x], aspects.index(x)))
        level = max(
            range(3),
            key=lambda j: (
                (i + 1) * weights[j] - allocated[j] * sum(weights),
                -per_slice[aspect, j],
            ),
        )
        slots.append(
            (
                aspect,
                LEVELS[level],
                ANGLES[(counts[aspect] + aspects.index(aspect)) % len(ANGLES)],
            )
        )
        allocated[level] += 1
        per_slice[aspect, level] += 1
        counts[aspect] += 1
    return slots


def body(text):
    # 只比较任务部分；共享的业务制度不能导致全套试题被认定为重复
    return (
        text.partition("\n任务：")[2]
        if text.startswith("适用规则：") and "\n任务：" in text
        else text
    )


def signature(text):
    folded = unicodedata.normalize("NFKC", body(text)).casefold()
    return re.sub(r"\d+(?:\.\d+)?", "#", re.sub(r"\s+", "", folded))


class Diversity:
    # 数字替换、符号与空格规整后相同的题拦截；长文本另做字符三元组相似度检测
    def __init__(self, questions):
        self.known = {}
        for text in questions:
            self.add(text, check=False)

    def add(self, text, check=True):
        key = signature(text)
        if key in self.known:
            return False
        grams = {key[i : i + 3] for i in range(len(key) - 2)}
        if check and len(grams) >= 24:
            for prior in self.known.values():
                if min(len(grams), len(prior)) >= 0.85 * max(
                    len(grams), len(prior)
                ) and len(grams & prior) >= 0.92 * max(len(grams), len(prior)):
                    return False
        self.known[key] = grams
        return True


def preview(plan):
    return {
        "aspects": dict(Counter(x[0] for x in plan)),
        "levels": dict(Counter(x[1] for x in plan)),
    }
