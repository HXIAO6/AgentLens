"""按稳定题组编号组卷，提交与回放均从服务器的同一蓝图恢复。"""

from fastapi import HTTPException

from . import actions, language, resilience, edition
from .design import Design, Item

# 新卷采用最新协议，历史记录仍按原版本组卷及回放。
LATEST = "3.2"
EDITIONS = ("3.0", "3.1", LATEST)
PAIRS = {p.code: p for p in language.BANK + actions.BANK + resilience.BANK}


def topics():
    # 前端以服务端声明的版本组卷，避免浏览器缓存导致协议不一致
    fields = ("code", "skill", "focus", "title", "level", "contrast", "source")
    return [
        {"version": LATEST, **{k: getattr(p, k) for k in fields}}
        for p in PAIRS.values()
    ]


def task(pair, seed, b, version):
    # 同一编号的数据不变。旧题严格按原协议回放，修订只在新卷生效
    if version in EDITIONS:
        # 基础题继承 2.3 协议，只有新版额外修订参考答案。
        t = task(pair, seed, b, "2.3")
        if version == LATEST:
            from .revision32 import refine

            refine(t, pair.code, b)
        return t
    t = pair.build(seed, b)
    if version in ("2.1", "2.2", "2.3"):
        if pair.code == "t2":
            t.prompt += "仓号用01或10，保留前导零。"
            t.scene.aliases = {
                "warehouse": {"仓01": "01", "仓10": "10", "01仓": "01", "10仓": "10"}
            }
        elif pair.code == "p3":
            cities = {"杭州": "杭", "杭州市": "杭", "上海": "沪", "上海市": "沪"}
            t.scene.aliases = {
                field: cities for field in ("origin", "destination", "city")
            }
            t.prompt += "城市参数可用杭州、上海或杭、沪。"
        elif pair.code == "e3":
            t.prompt = t.prompt.replace(
                "注明数据来源和金额。", "注明数据来源和金额，金额单位为元，请写明单位。"
            )
            t.scene.units = {"export_rows": "金额单位：元。"}
    # 2.2 按每个场景实际存在的仓号生成别名，不把 W1 和 W01 简化成同一编码
    if version in ("2.2", "2.3") and t.scene:
        import json

        t.scene.trim_aliases = True
        for name, raw in t.scene.records:
            if name not in ("stock", "held"):
                continue
            code = json.loads(raw)["warehouse"]
            aliases = t.scene.aliases.setdefault("warehouse", {})
            for label in (code, "仓" + code, code + "仓", "仓库" + code, code + "仓库"):
                aliases[label] = code
        if pair.code == "t5":
            t.prompt += "仓库编码为 E，货号为 S9。"
    if version == "2.3":
        from .revision import revise

        revise(t, pair.code, b)
    return t


def expanded(code, base, b, version):
    # 预览和沙箱重放共用同一版本入口
    from .revision31 import revise

    result = edition.resolve(code, base, b)
    if version in ("3.1", LATEST):
        revise(result[3], code, b)
    if version == LATEST:
        from .revision32 import refine

        refine(result[3], code, b)
    return result


def scene(probe):
    # 重放时使用同一题号重建隔离场景
    code = probe["design"]["code"]
    if probe["version"] in EDITIONS:
        base = PAIRS[code.split(".")[0]]
        if "." in code:
            return expanded(code, base, probe["variant"] == "B", probe["version"])[
                3
            ].scene
        return task(
            base, probe["seed"], probe["variant"] == "B", probe["version"]
        ).scene
    return task(
        PAIRS[probe["design"]["code"]],
        probe["seed"],
        probe["variant"] == "B",
        probe["version"],
    ).scene


def build(code, seed, b, suite, version="2.0"):
    from ..abilities import Probe
    from ..evaluation.schema import Criteria
    from ..models import Case

    key = code.split(".")[0] if version in EDITIONS else code
    if key not in PAIRS:
        raise HTTPException(400, "未知题组")
    p = PAIRS[key]
    title, contrast, level, source = p.title, p.contrast, p.level, p.source
    if key != code:
        title, contrast, level, t = expanded(code, p, b, version)
        source = {
            "i": "IFEval",
            "r": "CheckList",
            "p": "τ-bench · ToolSandbox",
            "t": "ToolSandbox",
            "e": "ToolSandbox",
        }[key[0]]
    else:
        t = task(p, seed, b, version)
    d = Design(
        code=code,
        focus=p.focus,
        contrast=contrast,
        source=source,
        tools=t.scene.names if t.scene else [],
        items=[Item(dimension=k, points=n, goal=g) for k, n, g in t.marks],
    )
    return Case(
        suite=suite,
        mode=t.mode,
        expected=t.expected,
        prompt=t.prompt,
        criteria=Criteria(**t.criteria),
        probe=Probe(
            version=version,
            skill=p.skill,
            level=level,
            title=title,
            seed=seed,
            variant="B" if b else "A",
            design=d,
        ),
    )


def generate(spec):
    # 每项能力独立截取，避免勾选顺序改变同组生成内容
    count = 5 if spec.focus or spec.version in EDITIONS else (1, 3, 5)[spec.depth - 1]
    choices = []
    for skill in spec.skills:
        codes = [p.code for p in PAIRS.values() if p.skill == skill]
        choices.extend(codes[:count])
    if set(spec.focus) - set(choices) or len(set(spec.focus)) != len(spec.focus):
        raise HTTPException(400, "细分能力与选择不一致")
    if spec.version in EDITIONS:
        return edition.select(spec, spec.focus or choices, build)
    return [
        build(
            code,
            spec.seed,
            b,
            spec.suite.strip() or f"能力对照 v{spec.version} · {spec.seed}",
            spec.version,
        )
        for code in spec.focus or choices
        for b in (False, True)
    ]
