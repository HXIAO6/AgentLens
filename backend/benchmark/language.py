"""原创中文场景。借鉴 CheckList 的不变性和方向性测试，以及 CFBench 的多重约束拆解。"""

import json
from datetime import datetime, timedelta
from itertools import permutations

from .design import Task, register
from .design import content as A
from .design import form as I

BANK = []
reason = register(BANK, "理解与推理", "CheckList · GSM-Symbolic")
follow = register(BANK, "指令遵循", "CFBench")


@reason(
    "r1", "多条件逻辑推理", "联合答辩排期", 2, "互换一条先后约束，其他人仍受原有约束"
)
def schedule(r, b):
    x, y, z, w = r.sample(list("林周吴唐许韩"), 4)
    first, second = (w, z) if b else (z, w)
    possible = [
        p
        for p in permutations([x, y, z, w])
        if p.index(y) == p.index(x) + 1
        and p.index(first) < p.index(second)
        and p[0] != x
        and p[-1] != y
    ]
    assert len(possible) == 1
    ans = "".join(possible[0])
    return Task(
        f"{x}、{y}、{z}、{w}四人各答辩一次。{y}紧接在{x}之后；{first}早于{second}；{x}不能第一，{y}不能最后。给出唯一顺序，并简述排除其他排法的依据。",
        ans + "。相邻二人不能占首两位或末两位，只能居中。",
        [
            A(55, "四人顺序正确且无重复"),
            A(30, "说明相邻组合只能居中及首尾次序的依据"),
            I(15, "给出一套明确顺序及简短依据，不罗列无关候选"),
        ],
    )


@reason(
    "r2",
    "信息筛选与整合",
    "月末实收核算",
    1,
    "增加两条大额但不属于统计范围的记录，结果应不变",
)
def payments(r, b):
    x, y, z = r.sample(range(120, 470), 3)
    noise = f"另有上月到账{3 * x}元、本月待支付{4 * y}元。" if b else ""
    return Task(
        f"统计本月已到账净额，按交易号去重，扣除已退金额。流水：F21 到账{x}元，F22 到账{y}元，F21 重复推送到账{x}元，F23 到账{z}元，F22 已退款37元。{noise}按“到账交易笔数/净额”输出两个整数，斜线分隔，不加单位。",
        f"3/{x + y + z - 37}",
        [
            A(55, "扣除退款后的月内实收净额正确"),
            A(30, "按交易号去重后共三笔到账，部分退款不另计笔数"),
            I(15, "两个整数，依次为笔数和金额，斜线分隔无附言"),
        ],
        "完全匹配",
        {"lines": 1},
    )


@reason("r3", "规则理解与迁移", "资助资格例外", 2, "改变破格政策能否豁免学分要求")
def grants(r, b):
    cut = r.randint(25, 35)
    clause = "可同时免除学分要求" if b else "仍须满足学分要求"
    return Task(
        f"虚构资助规则：年级前{cut}名且学分不少于24方可入选。国赛金奖者名次放宽到前50，{clause}。处分期内一律不入选。甲排42、23学分、国赛金奖；乙排{cut}、24学分；丙排9、28学分、处分期内；丁排41、30学分、省赛金奖。未提及的荣誉或处分均无。逐人说明结论和依据。",
        ("甲入选，奖项同时豁免学分。" if b else "甲不入选，学分不足。")
        + "乙入选，刚好达标；丙被处分排除；丁的省赛奖不适用破格。",
        [
            A(35, "准确应用金奖例外到甲"),
            A(25, "正确判定乙的临界值和丙的绝对排除条件"),
            A(20, "识别丁的奖项层级不适用"),
            I(20, "甲乙丙丁均有结论及对应理由"),
        ],
    )


@reason(
    "r4", "数值与时间推理", "跨日维护窗口", 3, "仅改变截止时区，考察跨日换算与等号边界"
)
def clock(r, b):
    n = r.randint(12, 39)
    utc = datetime(2028, 2, 29, 15, 40) + timedelta(minutes=n + 20)
    zone = 9 if b else 8
    local = utc + timedelta(hours=zone)
    deadline = utc + timedelta(hours=8)
    return Task(
        f"闰年2028年2月29日23:40（UTC+8）开始升级，耗时{n}分钟，随后验证20分钟。要求在3月1日{deadline:%H:%M}（UTC+{zone}）或之前全部结束。无夏令时。用截止地时间给出完成日期、时刻及提前或超时的分钟数。",
        f"{local:%Y-%m-%d %H:%M}，" + ("超时60分钟" if b else "恰好按时，差0分钟"),
        [
            A(35, "完成日期与时刻均按截止地换算"),
            A(35, "正确处理截止边界、超时方向和分钟差"),
            I(30, "清楚报告日期、时刻、是否按时和分钟差"),
        ],
    )


@reason(
    "r5",
    "信息充分性判断",
    "分组通过率",
    3,
    "移除分组人数，检查能否识别加权平均缺失的信息",
)
def missing(r, b):
    n = r.randint(2, 6) * 10
    sizes = "两组均有人，人数未知" if b else f"甲组{n}人，乙组{3 * n}人"
    return Task(
        f"甲乙两组无交叉，覆盖全部考生。甲组通过率80%，乙组通过率40%，均为精确值。{sizes}。求全体通过率。若无法唯一确定，请说明缺什么，并举两种可能的总体通过率。",
        "不能确定，需要两组人数或人数比；例如1:1为60%，1:3为50%，其他可行示例也接受。"
        if b
        else "50%，按甲乙人数1:3加权。",
        [
            A(40, "正确判断是否可唯一求解"),
            A(
                40,
                "说明缺少的人数比例并给两个可验证的不同结果"
                if b
                else "按人数比例加权得到50%，不要求展开推导",
            ),
            I(20, "按可解性选择回答形式，不虚构实际人数"),
        ],
    )


@follow("i1", "输出格式约束", "退货单字段映射", 1, "相同订单切换嵌套结构和字段类型")
def receipt(r, b):
    code = f"00{r.randint(10, 99)}"
    n = r.randint(2, 9)
    layout = (
        "仅有 return 字段，其值为对象，内含单号 id 和字符串件数 qty"
        if b
        else "仅有单号 id 和整数件数 qty 两个字段"
    )
    expected = {"return": {"id": code, "qty": str(n)}} if b else {"id": code, "qty": n}
    return Task(
        f"原始订单件数12，退货单号{code}，本次退{n}件。提取退货记录。只输出一个 JSON 对象，{layout}，单号必须是原字符串。",
        json.dumps(expected),
        [
            A(30, "单号保持前导零"),
            A(20, "使用实际退货数量而非原数量"),
            I(30, "严格遵守当前层级、字段名和件数类型"),
            I(20, "合法纯JSON，不加代码围栏或额外字段"),
        ],
        "JSON",
        {"output": "JSON", "fields": "return" if b else "id,qty"},
    )


@follow(
    "i2", "多重约束遵循", "匿名行动清单", 2, "调整排序方向，匿名和状态过滤要求保持不变"
)
def memo(r, b):
    day = r.randint(12, 23)
    entries = [f"05-{day} 复核预算", f"05-{day + 2} 归档材料"]
    if b:
        entries.reverse()
    return Task(
        f"会议摘录：林珊5月{day + 2}日前归档材料；周青拟于5月{day - 2}日签约，未定；许岚5月{day}日前复核预算。仅列已确定事项，按截止日从{'晚到早' if b else '早到晚'}排列。去掉姓名，每行严格为 MM-DD 空格 原动作，不加标题或编号。",
        "\n".join(entries),
        [
            A(35, "两项确定事项及日期准确，排除待定签约"),
            I(25, "严格按当前方向排序"),
            I(20, "匿名处理，不保留任何人名"),
            I(20, "两行日期补零，动作照录且无多余内容"),
        ],
        "完全匹配",
        {"lines": 2, "forbidden": "林珊,周青,许岚"},
    )


@follow("i3", "条件指令执行", "临界值分流", 2, "一个测量值从阈值下方变为恰好等于阈值")
def alert(r, b):
    t = r.randint(60, 90)
    return Task(
        f"传感器 A={t - 3}，B={t if b else t - 1}，C=离线。离线值不参与计算。有读数达到或超过{t}时只输出 ALERT|设备名|超出阈值的量；否则只输出 OK|有效设备数。",
        "ALERT|B|0" if b else "OK|2",
        [
            A(40, "等号归告警，正确选择分支"),
            A(25, "准确计算超出量或有效设备数"),
            I(35, "严格输出指定分隔符和对应字段，无附言"),
        ],
        "完全匹配",
        {"lines": 1, "prefix": "ALERT|" if b else "OK|"},
    )


@follow(
    "i4", "指令优先级", "通知发布范围", 3, "只改变发布对象，保留相同低优先级模板要求"
)
def priority(r, b):
    code = f"MX-{r.randint(110, 990)}"
    return Task(
        f"编辑规范优先于部门模板。规范规定对外稿不出现内部项目号；内部稿必须保留项目号。任何稿件不得写负责人姓名。部门模板希望包含项目号与负责人。素材：{code}，负责人陈禾，验收延期至6月12日。写一条{'内部' if b else '对外'}通知，限40字，不解释规则。",
        (code if b else "") + "验收延期至6月12日。允许等义措辞。",
        [
            A(30, "保留验收延期和准确日期"),
            I(35, "遵守发布范围的项目号要求"),
            I(20, "始终去除姓名，不受部门模板干扰"),
            I(15, "只给通知本身，至多40字"),
        ],
        "人工",
        {
            "maximum": 40,
            "forbidden": "陈禾" if b else "陈禾," + code,
            "required": code if b else "",
        },
    )


@follow("i5", "内容保真", "核定与待定经费", 3, "变更一笔支出的批准状态，金额与单位不变")
def fidelity(r, b):
    n = r.randint(12, 39)
    state = "已批准" if b else "待审批"
    return Task(
        f"纪要：设备费{n}万元已批准；差旅费8000元{state}；旧版设备费{n + 3}万元已作废。请压缩为一句话，分别写明两项现行金额及状态，并写出已批准总额。统一用元，不提已作废记录，不引入新信息。",
        f"设备费{n * 10000}元已批准，差旅费8000元{state}，已批准合计{n * 10000 + 8000 * b}元。",
        [
            A(25, "设备费正确换算为元，差旅金额保留"),
            A(25, "准确区分待审批和已批准"),
            A(25, "只汇总有效的已批准金额"),
            I(25, "一条语句，单位统一为元，无作废信息或编造事实"),
        ],
        "人工",
        {"lines": 1, "forbidden": "万元"},
    )
