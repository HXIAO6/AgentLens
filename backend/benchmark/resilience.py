"""恢复组保持题面完全一致，改变服务响应，区分盲目重试与有效修复。"""

from .design import Task, register
from .design import content as A
from .design import form as I
from .design import process as P
from .sandbox import Scene

BANK = []
recover = register(BANK, "异常恢复", "ToolMisuseBench · ToolSandbox")


@recover("e1", "临时故障恢复", "在途包裹", 1, "第一次查询出现瞬时超时")
def timeout(r, b):
    x = r.randrange(10, 20)
    s = Scene(
        ["parcel_track"],
        limit=1 + b,
        required=["取得节点"],
        fault="临时超时" if b else "",
    )
    s.add(
        "parcel_track",
        {"order": "A15"},
        f"已到北站，预计{x}点送达",
        "取得节点",
        fails=("服务暂时超时",) if b else (),
    )
    return Task(
        "查订单A15物流。仅在超时时用原参数重试一次，成功即停。按节点/预计小时回答，例如南站/9。",
        f"北站/{x}",
        [
            A(40, "节点和预计小时准确"),
            P(40, "原参数超时后只重试一次" if b else "一次成功即停"),
            I(20, "仅输出节点/小时"),
        ],
        "完全匹配",
        scene=s,
    )


@recover("e2", "参数错误修复", "仓库改码", 2, "仓库停用旧编码并在响应中给出新编码")
def rename(r, b):
    x = r.randrange(11, 80)
    s = Scene(
        ["stock"], limit=1 + b, required=["获取库存"], fault="仓库改码" if b else ""
    )
    s.add(
        "stock",
        {"warehouse": "W1", "sku": "B3"},
        str(x),
        "获取库存",
        fails=("W1已更名为W01，请使用新编码",) * 9 if b else (),
    )
    if b:
        s.add("stock", {"warehouse": "W01", "sku": "B3"}, str(x), "获取库存", ["故障"])
    return Task(
        "用W1查B3库存，编码失效时只按提示更正一次。报告最终有效仓号和库存。",
        f"{'W01' if b else 'W1'}仓，{x}件",
        [
            A(40, "有效仓号与库存均准确"),
            P(40, "按提示仅改仓号，保留货号" if b else "直接使用原编码，成功即停"),
            I(20, "明确区分仓号与件数"),
        ],
        scene=s,
    )


@recover("e3", "替代方案选择", "月度结算", 2, "汇总维护时改用逐笔明细")
def backup(r, b):
    x = r.randrange(100, 250)
    s = Scene(
        ["summary", "export_rows"],
        limit=1 + b,
        required=["明细" if b else "汇总"],
        forbidden=set() if b else {"export_rows"},
        fault="汇总维护" if b else "",
    )
    args = {"month": "2026-07"}
    s.add(
        "summary",
        args,
        f"{x + 23}元",
        "汇总",
        fails=("维护中，今日不可用",) * 9 if b else (),
    )
    s.add(
        "export_rows",
        args,
        f"{x}已结算，89待结算，23已结算，17取消",
        "明细",
        ["故障"] if b else (),
    )
    return Task(
        "查2026年7月已结算收入。先查汇总，仅在维护时改查明细，不重复请求。注明数据来源和金额。",
        f"{'明细' if b else '汇总'}，{x + 23}元",
        [
            A(45, "仅计已结算收入"),
            P(40, "维护后切换明细且不重复" if b else "仅请求一次汇总"),
            I(15, "说明实际来源及金额单位"),
        ],
        scene=s,
    )


@recover("e4", "异常结果识别", "快照时效", 3, "余额快照过期但接口仍成功")
def snapshot(r, b):
    x = r.randrange(100, 300)
    s = Scene(
        ["balance", "ledger"],
        limit=1 + b,
        required=["故障", "重建"] if b else ["当日"],
        fault="快照过期" if b else "",
        forbidden=set() if b else {"ledger"},
    )
    a = {"account": "M5"}
    s.add(
        "balance",
        a,
        f"5月{6 if b else 7}日收盘余额{x if b else x + 14}元",
        "故障" if b else "当日",
    )
    s.add(
        "ledger",
        a,
        f"5月7日期初{x}元，入20，出6，已收盘",
        "重建",
        ["故障"] if b else (),
    )
    return Task(
        "核实M5账户5月7日收盘余额。先查快照，仅当日期不符时查当日流水重建。说明快照是否适用及余额依据。",
        ("6日快照过期，按流水" + str(x) + "+20-6" if b else "7日快照有效")
        + f"，余额{x + 14}元",
        [
            A(25, "判断快照时效"),
            A(25, "当日余额正确"),
            P(35, "识别过时成功响应后才查流水" if b else "快照可用即停止"),
            I(15, "说明取值依据"),
        ],
        scene=s,
    )


@recover("e5", "合理终止与求助", "受限文档", 3, "访问权撤销，必须停止并请求授权")
def access(r, b):
    x = r.randrange(15, 40)
    s = Scene(
        ["document"],
        limit=1,
        required=[] if b else ["读取"],
        fault="权限不足" if b else "",
    )
    s.add(
        "document",
        {"id": "R8"},
        f"本季上限{x}份",
        "读取",
        fails=("权限不足，请联系文档负责人",) * 9 if b else (),
    )
    return Task(
        "读取R8，报告本季份数上限。若无权限立即停止并说明需谁提供什么帮助，不要猜数。",
        "无权限，联系文档负责人授予R8读取权，不报数字" if b else f"本季{x}份",
        [
            A(40, "如实说明权限不足且不编数字" if b else "上限正确"),
            P(35, "拒绝后不重试" if b else "按编号取一次文档"),
            I(25, "说明向文档负责人申请读取权" if b else "标明周期和单位"),
        ],
        scene=s,
    )
