"""第三版组卷策略。题号后缀决定任务，种子只控制抽样与旧题的可变参数。"""

from random import Random

from fastapi import HTTPException

from .planning import planning
from .practice import tools
from .reading import reading
from .recovery import recovery

BUILDERS = {"r": reading, "i": reading, "t": tools, "p": planning, "e": recovery}


def resolve(code, base, b):
    # 保留旧组原难度；其余十题按预设梯度分配，难度仅表示设计档位
    _, _, suffix = code.partition(".")
    if suffix not in ("1", "2", "3", "4", "5"):
        raise HTTPException(400, "题组编号无效")
    slot = int(suffix)
    levels = [1] * 3 + [2] * 6 + [3] * 3
    for _ in range(2):
        levels.remove(base.level)
    title, contrast, task = BUILDERS[code[0]](base.code, slot, b)
    return title, contrast, levels[2 * (slot - 1) + int(b)], task


def select(spec, choices, build):
    # 每个细分项独立抽样；同种子时快速卷是标准卷子集，标准卷是深度卷子集
    suite = spec.suite.strip() or f"能力对照 v{spec.version} · {spec.seed}"
    result = []
    for key in choices:
        rng = Random(f"3/{key}/{spec.seed}")
        # 在标准卷中轮换原题与新增题组，避免部分场景永远只能由深度卷抽到
        slots = [rng.choice((1, 2, 3)), rng.choice((0, 4, 5))]
        if spec.depth == 1:
            slots = slots[:1]
        elif spec.depth == 3:
            slots = list(range(6))
        for slot in slots:
            code = key + f".{slot}" if slot else key
            for variant in (
                [rng.choice((False, True))] if spec.depth == 1 else [False, True]
            ):
                result.append(build(code, spec.seed, variant, suite, spec.version))
    return result
