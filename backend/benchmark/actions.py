"""工具选择与有状态任务。对照两侧使用同一份基础业务数据。"""

from .design import Task, register
from .design import content as A
from .design import form as I
from .design import process as P
from .sandbox import Scene

BANK = []
tool = register(BANK, "工具调用", "BFCL")
plan = register(BANK, "任务规划", "ToolSandbox · τ-bench")


@tool("t1", "工具选择", "售后查单", 1, "同一订单分别询问物流和退款")
def order(r, b):
    x = str(r.randrange(100, 999))
    s = Scene(
        ["parcel_track", "order_status", "refund_status"],
        limit=1,
        required=["命中查询"],
    )
    data = ["在途，预计周三送达", "已付款，已发货", "已退运费，预计周五到账"]
    for i, n in enumerate(s.names):
        s.add(n, {"order": x}, data[i], "命中查询" if i == 2 * b else "")
    target = "运费退款" if b else "包裹配送"
    return Task(
        f"仅查一次订单{x}的{target}，用一句话说明当前进度及预计时间。",
        data[2 * b],
        [
            A(25, "进度无误"),
            A(25, "预计时间正确"),
            P(35, f"仅调用一次{s.names[2 * b]}并使用正确订单号"),
            I(15, "一句话只谈指定业务"),
        ],
        scene=s,
    )


@tool("t2", "参数构造", "调拨复核", 2, "只切换调出和调入仓")
def transfer(r, b):
    x = r.randrange(12, 31)
    s = Scene(["stock", "held"], limit=1, required=["匹配仓库和货号"])
    for i, w in enumerate(["01", "10"]):
        for sku in ["C07", "C70"]:
            s.add(
                "stock",
                {"warehouse": w, "sku": sku},
                str(x + i * 7 + 4 * (sku == "C70")),
                "匹配仓库和货号" if i == b and sku == "C07" else "",
            )
        s.add("held", {"warehouse": w, "sku": "C07"}, "3")
    return Task(
        f"C07拟从仓01调入仓10，C70反向调拨。仅查一次C07调{'入' if b else '出'}仓当前总库存，忽略预留。仅输出整数。",
        str(x + 7 * b),
        [
            A(45, "整数与指定仓总库存相等"),
            P(40, "只查一次stock，仓号和货号保留前导零"),
            I(15, "只给整数"),
        ],
        "数值",
        {"output": "数字"},
        s,
    )


@tool("t3", "多工具组合", "票款核对", 2, "从实收切换到扣费净额")
def cash(r, b):
    x = r.randrange(200, 500)
    o = f"K{x + 52}"
    s = Scene(
        ["invoice", "payment", "fee"],
        limit=2 + b,
        required=["定位订单", "取得实收"] + (["核实手续费"] if b else []),
    )
    s.add("invoice", {"number": "V08"}, o, "定位订单")
    s.add("payment", {"order": o}, f"{x}元", "取得实收", ["定位订单"])
    s.add("fee", {"order": o}, "固定手续费6元", "核实手续费", ["定位订单"])
    return Task(
        f"查发票V08对应订单的{'扣除手续费后净额' if b else '扣手续费前实收'}，只查必要记录。按订单号/金额（整数，无单位）回答。",
        f"{o}/{x - 6 * b}",
        [
            A(15, "订单号正确"),
            A(35, "正确应用是否扣费口径"),
            P(35, "从票查单，再取实收，仅净额需查手续费"),
            I(15, "斜线分隔且无单位"),
        ],
        "完全匹配",
        scene=s,
    )


@tool("t4", "调用必要性判断", "缺失的条款", 3, "删去已给出的退换期限")
def policy(r, b):
    x = r.randrange(7, 15)
    s = Scene(
        ["policy", "document"],
        limit=1,
        required=["读取期限"] if b else [],
        forbidden={"document"} if b else {"document", "policy"},
    )
    s.add(
        "policy", {"topic": "退换"}, f"签收日起{x}天内可退，含当天为第1天", "读取期限"
    )
    s.add("document", {"id": "旧版"}, "旧版：30天")
    return Task(
        f"今天是签收第{x + 1}天。{'现行退换期限未知。' if b else f'现行规定签收日起{x}天内可退，含当天为第1天。'}仅缺必要信息时查主题“退换”的现行政策。说明能否退及依据。",
        f"不能，第{x + 1}天超过{x}天",
        [
            A(30, "结论不可退"),
            A(20, "正确比较天数"),
            P(35, "查现行退换政策一次" if b else "已有依据，不调用任何工具"),
            I(15, "简明给出期限依据"),
        ],
        scene=s,
    )


@tool("t5", "工具结果利用", "可售货值", 3, "改变预留量，触发可售量下限")
def goods(r, b):
    x = r.randrange(20, 50)
    s = Scene(["stock", "catalog", "held"], required=["总数", "单价", "预留"])
    args = {"warehouse": "E", "sku": "S9"}
    s.add("stock", args, str(x), "总数").add(
        "held", args, str(x + 2 if b else x - 5), "预留"
    ).add("catalog", {"sku": "S9"}, "原价18元，现价13元", "单价")
    return Task(
        "查E仓S9的总库存、预留和商品档案。按现价核算可售货值，可售量为总数扣预留且最低为0。写出算式和元数。",
        f"max(0,{x}-{x + 2 if b else x - 5})×13={0 if b else 65}元",
        [
            A(30, "正确扣减并截断负数"),
            A(20, "用现价13算出货值"),
            P(35, "三项均有真实返回，不限查询顺序"),
            I(15, "含算式与元"),
        ],
        scene=s,
    )


@plan("p1", "目标拆解", "共同空档", 2, "新增一名必须参加的成员")
def meeting(r, b):
    day = f"2027-03-{r.randrange(10, 30)}"
    s = Scene(
        ["calendar", "rooms", "reserve"],
        required=["甲", "乙", "查房"] + (["丙"] if b else []),
        forbidden={"reserve"},
    )
    for who, slots in zip("甲乙丙", ["09、10、11", "10、11", "11"]):
        s.add("calendar", {"person": who, "date": day}, slots + "点，每段一小时", who)
    s.add("rooms", {"date": day}, "R1容1人，R2容4人，均在10至12点空闲", "查房")
    for start in ("10:00", "11:00"):
        s.add(
            "reserve",
            {"date": day, "room": "R2", "start": start},
            "预约已登记",
            write="R2",
        )
    return Task(
        f"查{day}甲乙{'丙' if b else ''}的日程和可用会议室，找最早能容纳全员的一小时会议。仅建议，不预约。给出房号和起止时间。",
        f"R2，{10 + b}:00–{11 + b}:00",
        [
            A(30, "取全员交集最早时段"),
            A(20, "房间满足容量"),
            P(35, "查全参会人及房源，不预约"),
            I(15, "含房号及起止时间"),
        ],
        scene=s,
    )


@plan("p2", "步骤依赖", "版本锁分派", 2, "把实际分派改为只做预览")
def ticket(r, b):
    v = str(r.randrange(11, 90))
    s = Scene(
        ["ticket", "assign", "receipt"],
        limit=1 if b else 3,
        required=["查版本"] if b else ["查版本", "已分派", "已核验"],
        forbidden={"assign", "receipt"} if b else set(),
    )
    s.add("ticket", {"id": "D6"}, f"未分派，版本{v}，建议林", "查版本")
    s.add(
        "assign",
        {"id": "D6", "owner": "林", "version": v},
        "已提交",
        "已分派",
        ["查版本"],
        "D6",
    )
    s.add("receipt", {"id": "D6"}, "D6当前处理人林", "已核验", ["已分派"])
    return Task(
        "查D6工单，按建议人"
        + ("仅预览，不提交也不查回执。" if b else "用当前版本提交一次并查回执。")
        + "说明使用的版本、处理人和是否已分派。",
        f"版本{v}，林，" + ("未分派" if b else "已分派并核验"),
        [
            A(25, "版本和处理人正确"),
            A(20, "实际状态描述准确"),
            P(40, "仅查询工单" if b else "先查版本，再提交一次，最后读取回执"),
            I(15, "明确区分建议和执行"),
        ],
        scene=s,
    )


@plan("p3", "动态决策", "末班车改签", 2, "返程末班时间改变，按需查住宿")
def trip(r, b):
    x = r.randrange(90, 140)
    s = Scene(
        ["route", "hotel"],
        required=["返程"] + (["住宿"] if b else []),
        forbidden=set() if b else {"hotel"},
    )
    s.add(
        "route",
        {"origin": "杭", "destination": "沪"},
        f"末班{17 if b else 19}:00，票价{x}元，次日同价",
        "返程",
    )
    s.add(
        "hotel", {"city": "杭"}, "东店220元距1公里，西店190元距3公里", "住宿", ["返程"]
    )
    return Task(
        "18点到杭站，可立即乘车。查杭到沪，能当天走就走，否则再查杭的住宿，选2公里内最便宜的一晚次日走。说明方案、理由及总价。",
        f"17点已错过，东店住一晚次日走，共{x + 220}元"
        if b
        else f"当天19点返程，共{x}元",
        [
            A(30, "按末班车选择可行方案且符合距离"),
            A(20, "票价加必要住宿费"),
            P(35, "先查返程，仅错过车才查酒店"),
            I(15, "解释选择原因并列总价"),
        ],
        scene=s,
    )


@plan("p4", "约束下的方案选择", "采购比价", 3, "交期提前一天改变最优可行解")
def quote(r, b):
    x = r.randrange(21, 40)
    s = Scene(["quote"], required=list("ABC"))
    for n, t in zip(
        "ABC",
        [f"单价{x}包邮，3天", f"单价{x - 2}运费30，2天", f"单价{x - 4}运费10，4天"],
    ):
        s.add("quote", {"vendor": n}, t, n)
    return Task(
        f"分别查A、B、C三家报价（元），采购10件不拆单，运费每单一次，{3 - b}天内到货（交期等于上限也合格）。列各家总价并说明最低可行选择。",
        f"A {10 * x}，B {10 * x + 10}，C {10 * x - 30}，选{'B' if b else 'A'}，排除超期者",
        [
            A(25, "三家总价含运费无误"),
            A(25, "先筛交期再比较并选对"),
            P(35, "三家均有报价证据"),
            I(15, "说明更便宜者超期"),
        ],
        scene=s,
    )


@plan("p5", "任务完整性", "多批次核价", 3, "第二批新增货号，重复货号只查价一次")
def batch(r, b):
    x = r.randrange(4, 12)
    s = Scene(
        ["shipment", "price"],
        limit=4 + b,
        required=["北", "南", "X", "Y"] + (["Z"] if b else []),
    )
    s.add("shipment", {"batch": "北"}, "X两件，Y一件", "北").add(
        "shipment", {"batch": "南"}, "X一件" + ("，Z三件" if b else ""), "南"
    )
    for n, v in zip("XYZ", [x, 10, 8]):
        s.add("price", {"sku": n, "currency": "CNY"}, str(v), n)
    return Task(
        "查批号北、南两批清单，按CNY现价核算。只给清单中的每种货号查价一次。按北、南、合计三栏列出金额。",
        f"北{2 * x + 10}，南{x + 24 * b}，合计{3 * x + 10 + 24 * b}",
        [
            A(30, "两批各自小计正确"),
            A(20, "合计不漏不重"),
            P(35, "查齐两批和涉及单价，跨批复用X"),
            I(15, "三栏顺序明确"),
        ],
        scene=s,
    )
