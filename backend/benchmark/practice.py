"""工具和规划场景。数据表与操作依赖分别定义，避免把正确顺序写死在答案文本里。"""

from .design import Task, content, form, process
from .sandbox import TOOLS, Scene, encode


# 每个工具实例由工具名、按协议顺序的参数和返回值构成。分支仅选用一部分实例。
def record(spec):
    name, *values = spec.split()
    args = dict(zip(TOOLS[name][1].split(), values, strict=True))
    return name, args


def exercise(
    title,
    contrast,
    prompt,
    answer,
    records,
    needed,
    *,
    depends=None,
    limit=None,
    fault="",
    failure=None,
    blocked=(),
    writes=None,
    delivery="按要求直接交付结果及必要依据",
):
    # 编号仅在本题内使用。无依赖的调用可以任意交换顺序
    keys = list(records)
    names = list(dict.fromkeys(k.split()[0] for k in keys))
    labels = [k.replace(" ", "·") for k in keys]
    scene = Scene(
        names,
        required=[labels[i] for i in needed],
        limit=limit or 0,
        forbidden=set(blocked),
        fault=fault,
        trim_aliases=True,
    )
    for i, k in enumerate(keys):
        name, args = record(k)
        after = [labels[j] if j >= 0 else "故障" for j in (depends or {}).get(i, ())]
        tag = (
            "故障"
            if i not in needed and i == 0 and fault and not failure
            else labels[i]
        )
        scene.add(
            name,
            args,
            records[k],
            tag,
            after,
            write=name if name in ("assign", "reserve") else "",
            fails=(failure or {}).get(i, ()),
        )
    for action, (query, value) in (writes or {}).items():
        name, args = record(keys[action])
        scene.after_write((name, encode(args)), *record(keys[query]), value)
    if limit:
        prompt += f"最多调用{limit}次。"
    if blocked:
        # 禁用由场景条件触发，不能把分支答案附在题干里
        delivery = "按题给来源说明结果，不编造系统查询"
    criteria = (
        "完成" + "、".join(scene.required) if needed else "遵循停止条件，不做多余操作"
    )
    if fault:
        criteria += "，正确处理" + fault
    marks = [
        content(45, "核对实际结果：" + answer),
        process(40, criteria + "，按题面核对次数、先后及禁止项"),
        form(15, delivery),
    ]
    return title, contrast, Task(prompt, answer, marks, scene=scene)


# 单工具辨析同时提供有效的干扰返回，选错不会收到提示性报错
SELECT = [
    (
        "收款进度",
        "订单K8",
        "是否已发货",
        "实收多少元",
        {
            "order_status K8": "已支付，待发货",
            "payment K8": "实收87元",
            "refund_status K8": "未申请",
        },
    ),
    (
        "账户取证",
        "账户U7",
        "现存余额",
        "本日支出明细",
        {
            "balance U7": "余额92元",
            "ledger U7": "期初100元，支出两笔3元和5元",
            "ticket U7": "已结案",
        },
    ),
    (
        "仓库口径",
        "仓库R的货号A",
        "库存总数",
        "被锁定的件数",
        {"stock R A": "库存19件", "held R A": "预留6件", "catalog A": "单价9元"},
    ),
    (
        "税票去向",
        "编号F4同时为票号和工单号",
        "发票关联订单",
        "工单处理人",
        {
            "invoice F4": "订单X9",
            "ticket F4": "处理人张，版本8",
            "document F4": "失效草案",
        },
    ),
    (
        "供应来源",
        "供应商V3，旧供应商V1已停用。记录中既有采购草案又有生效备份，忽略历史草案。对V3",
        "实时交期",
        "备份确认的交期",
        {
            "quote V3": "实时交期9天",
            "backup_quote V3": "备份交期6天",
            "catalog V3": "商品V3已下架",
        },
    ),
]
PARAM = [
    (
        "路线方向",
        "查{}的首班时刻",
        "东站到西站",
        "西站到东站",
        {"route 东站 西站": "07:20", "route 西站 东站": "09:10"},
    ),
    (
        "结算归期",
        "订单12月下单次年1月结算，查{}月的已结算收入。下单年份2025",
        "下单当",
        "结算当",
        {"summary 2025-12": "120元", "summary 2026-01": "80元"},
    ),
    (
        "报价币种",
        "货号aB，查{}报价，币种代码为CNY与USD",
        "人民币",
        "美元",
        {"price aB CNY": "35元", "price aB USD": "5美元", "price AB USD": "9美元"},
    ),
    (
        "同名异日",
        "查询林在2028年{}空档",
        "2月最后一天",
        "3月第一天",
        {"calendar 林 2028-02-29": "上午", "calendar 林 2028-03-01": "下午"},
    ),
    (
        "联合主键",
        "调拨单从库09货号X到库X货号09，查{}库存，保留编码",
        "源端",
        "目标端",
        {"stock 09 X": "35件", "stock X 09": "11件", "stock 09 09": "0件"},
    ),
]
COMBINE = [
    (
        "净收入",
        "查订单D的实收和手续费，报{}。",
        "费率占实收百分比",
        "扣费净额",
        {"payment D": "实收200元", "fee D": "手续费8元"},
        "4%",
        "192元",
    ),
    (
        "异仓比较",
        "分别查库甲和库乙货号R的总库存，写{}。",
        "库存差的绝对值",
        "调多少件可使两库相等",
        {"stock 甲 R": "18件", "stock 乙 R": "8件"},
        "10件",
        "甲向乙调5件",
    ),
    (
        "承诺核查",
        "先读文档N取得订单，再查物流。按{}说明能否按期及原因。",
        "周四前（不含周四）送达",
        "周四或以前送达",
        {"document N": "订单为Q2", "parcel_track Q2": "预计本周四送达"},
        "不能，周四不早于周四",
        "能，周四包含在内",
    ),
    (
        "折价复算",
        "查商品P档案和CNY实时报价，报相对标价的{}。",
        "降价金额",
        "降幅百分比",
        {"catalog P": "标价80元", "price P CNY": "60元"},
        "20元",
        "25%",
    ),
    (
        "拆单核对",
        "分别查订单甲、乙实收及甲手续费。按{}报合计并列算式。",
        "甲手续费全扣",
        "甲手续费只扣一半",
        {"payment 甲": "100元", "payment 乙": "60元", "fee 甲": "20元"},
        "100+60-20=140元",
        "100+60-10=150元",
    ),
]
NECESSITY = [
    ("合同效期", "文档M的到期日", "6月1日", "8月3日", "document M"),
    ("冻结金额", "账户C余额", "90元", "72元", "balance C"),
    ("续费限制", "续费政策的最低期限", "1个月", "3个月", "policy 续费"),
    ("发货批号", "批号K的货号清单", "甲和乙", "乙和丙", "shipment K"),
    ("退款节点", "订单O的退款状态", "待审批", "已退款", "refund_status O"),
]
VALUE = [
    (
        "批发阶梯",
        "查商品G，按{}结算，列算式和总价。",
        "整单阶梯价",
        "分段累进价",
        "catalog G",
        "共12件，前10件每件5元，超出部分每件3元；整单阶梯制超过10件全部3元",
        "12×3=36元",
        "10×5+2×3=56元",
    ),
    (
        "时段冲突",
        "查会议室2027-02-01空闲表，需{}分钟连续使用，报所有可用房间。",
        "60",
        "90",
        "rooms 2027-02-01",
        "甲9:00–10:00和10:30–11:00，乙9:00–10:30",
        "甲乙",
        "乙",
    ),
    (
        "单据净重",
        "读清单K7。按{}报合计重量和单位。",
        "毛重",
        "净重",
        "shipment K7",
        "两箱毛重3kg和4kg，每箱包装200g",
        "7kg",
        "6.6kg",
    ),
    (
        "流水过滤",
        "查账户B流水，算{}，给出依据。",
        "实际净流入",
        "已发生支出总额",
        "ledger B",
        "收入80，支出20和5，待入账70，金额单位元",
        "80-20-5=55元",
        "20+5=25元",
    ),
    (
        "混合报价",
        "查供应商L，采购4件，按{}算含运费总价，给算式。",
        "自提",
        "送货",
        "quote L",
        "每件30元，自提免运，送货每单15元，满150元免运",
        "4×30=120元",
        "4×30+15=135元",
    ),
]


def tools(code, slot, b):
    i = slot - 1
    if code in ("t1", "t2"):
        name, stem, a, z, data = (SELECT if code == "t1" else PARAM)[i]
        goal = z if b else a
        prompt = f"{stem}，只查{goal}" if code == "t1" else stem.format(goal)
        return exercise(
            name,
            a + " / " + z,
            prompt + "。用工具查询并只报告目标结果。",
            list(data.values())[int(b)],
            data,
            [int(b)],
            limit=1,
        )
    if code == "t4":
        # 已给信息、失效信息、来源限制和只读校验各有不同的调用边界
        title, ask, given, real, key = NECESSITY[i]
        rule, yes, no = [
            ("有有效原件则直接用，否则查文档", "有效原件载明", "过期资料写着"),
            ("结算用系统值，演示只用题给值", "演示，示例为", "结算，示例为"),
            (
                "以最新生效条款为准，仅草稿时查政策，主题为续费",
                "最新生效条款为",
                "草案为",
            ),
            (
                "两份清单一致则直接用，否则查系统",
                "两份清单均为",
                "第一份为甲和丁，第二份为",
            ),
            (
                "已授权必须查系统，未授权直接复述短信",
                "未授权，短信为",
                "已授权，短信为",
            ),
        ][i]
        return exercise(
            title,
            yes + " / " + no,
            f"{rule}。{no if b else yes}{given}。回答{ask}并说明来源，资料足够且无需查询时禁止调工具。",
            (real + "，系统查询" if b else given + "，题给资料"),
            {key: real},
            [0] if b else [],
            limit=1,
            blocked=() if b else [key.split()[0]],
        )
    if code == "t3":
        name, stem, a, z, data, x, y = COMBINE[i]
    else:
        name, stem, a, z, key, value, x, y = VALUE[i]
        data = {key: value}
    return exercise(
        name,
        a + " / " + z,
        stem.format(z if b else a),
        y if b else x,
        data,
        list(range(len(data))),
        depends={1: [0]} if code == "t3" and i == 2 else {},
        limit=len(data),
    )
