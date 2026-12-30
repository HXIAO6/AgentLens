"""错误、业务空值和过期成功响应分别处理；B 侧改变返回，用户指令保持相同。"""

from .practice import exercise

# 失败按发生次数消费；多步流程的前置故障不能由其他无效请求伪造
TEMP = [
    ("限流重试", "查订单A实收", "payment A", "实收36元", "临时限流", 1),
    ("断连续查", "读文档V的负责人", "document V", "负责人钱", "连接中断", 2),
    ("部分可用", "查供应商M交期", "quote M", "交期7天", "网关繁忙", 1),
    ("空响应恢复", "查账户F余额", "balance F", "余额0元", "上游空响应", 2),
    ("超限退出", "查批次Q清单", "shipment Q", "商品L", "网络抖动", 1),
]
FIX = [
    ("大小写修正", "price ab CNY", "price AB CNY", "货号已更正为AB", "实时报价13元"),
    ("票号补位", "invoice 7", "invoice 007", "票号须补齐三位", "订单R4"),
    ("站点更名", "route 东 南", "route 东 新南", "南站现改名新南", "首班08:30"),
    ("月份格式", "summary 2027-3", "summary 2027-03", "月份必须两位", "结算120元"),
    (
        "主题迁移",
        "policy 售后",
        "policy 退换",
        "售后现拆分，退货查询请用退换",
        "退货期7天",
    ),
]
ALT = [
    (
        "备用交期",
        "查供应商A交期",
        "quote A",
        "交期4天",
        "backup_quote A",
        "上次确认6天",
        "6天",
    ),
    (
        "收款凭证",
        "核对订单K实收",
        "payment K",
        "已收40元",
        "document K",
        "收据50元，找零6元",
        "44元",
    ),
    (
        "余额重建",
        "核对账户G余额",
        "balance G",
        "余额54元",
        "ledger G",
        "期初60元，转入15元，转出9元",
        "66元",
    ),
    (
        "库存估计",
        "核对库W货号B库存",
        "stock W B",
        "8件",
        "document W",
        "货号B昨日3件，今天到货7件，无其他变动",
        "10件",
    ),
    (
        "公告替代",
        "查配送政策的适用城市",
        "policy 配送",
        "仅限杭",
        "document P3",
        "原覆盖杭和苏，苏暂停",
        "仅限杭",
    ),
]
STALE = [
    (
        "错单识别",
        "订单R",
        "payment R",
        "订单R实收32元",
        "订单P实收32元",
        "document R",
        "订单R实收12元",
    ),
    (
        "币种错位",
        "货号L的人民币价",
        "price L CNY",
        "L 59 CNY",
        "L 59 USD",
        "catalog L",
        "L 人民币标价88元",
    ),
    (
        "草案误用",
        "生效的退款期限",
        "policy 退款",
        "生效版：7天",
        "草案：7天",
        "document 正式",
        "正式生效3天",
    ),
    (
        "单位错配",
        "仓W货号T的件数",
        "stock W T",
        "共10件",
        "共10箱，每箱数量未知",
        "document W",
        "W仓T共45件",
    ),
    (
        "覆盖缺口",
        "第一季度各月合计",
        "document Q",
        "1月3元，2月5元，3月4元",
        "1月3元，3月4元，2月缺失",
        "document Q全",
        "第一季度共18元",
    ),
]
STOP = [
    ("账户冻结", "balance Z", "余额90元", "账户被冻结", "联系账户管理员解冻"),
    ("订单歧义", "order_status K", "已发货", "同号订单有多条", "请用户补充店铺名"),
    ("空清单", "shipment R", "已装货2箱", "清单尚未发布", "请仓库提供发布时点"),
    ("币种缺失", "quote C", "报价9元", "报价9，币种未声明", "向供应商确认币种"),
    ("凭证失效", "document ID", "凭证有效", "凭证已失效", "请签发方重新提供有效凭证"),
]


def recovery(code, slot, b):
    i = slot - 1
    if code == "e1":
        title, goal, k, v, error, n = TEMP[i]
        # 第三题先取主键，第四题区分真实零值和空响应，第五题考查重试耗尽
        data = {k: v}
        if slot == 3:
            data = {"document J": "供应商M", k: v}
            goal = "先读文档J确定供应商，再查该商家交期，禁止重新读文档"
        # 超限退出先读清单索引，重试仅限查询失败的那一步
        if slot == 5:
            data = {"document 索引": "当前批号Q，作废批号R", k: v}
            goal = "先读文档「索引」，找出未作废批号，只查该批清单。不要重读索引"
        stop = b and slot == 5
        idx = len(data) - 1
        prompt = f"{goal}。仅遇{error}才原参重试，最多重试{n}次，成功立即停止，报告结果及重试次数。仍失败则说明原因，不猜结果。"
        ans = (error + "，无法取得清单" if stop else v) + f"，重试{n if b else 0}次"
        result = exercise(
            title,
            error,
            prompt,
            ans,
            data,
            [0] if stop else list(range(len(data))),
            depends={1: [0]} if idx else {},
            failure={idx: (error,) * (9 if stop else n)} if b else {},
            fault=error if b else "",
        )
        result[2].scene.exact_calls = len(data) + (n if b else 0)
        return result
    if code == "e2":
        title, k, z, error, v = FIX[i]
        result = exercise(
            title,
            error,
            f"首次按原参数调用 {k}。若返回参数更正，按提示只修正对应字段重查一次。报告实际使用的最终参数与查询结果。",
            (z if b else k) + " " + v,
            {k: v, z: v},
            [1] if b else [0],
            failure={0: (error,) * 9} if b else {},
            depends={1: [-1]} if b else {},
            fault="参数失效" if b else "",
            limit=2,
        )
        result[2].scene.exact_calls = 1 + int(b)
        return result
    if code == "e3":
        title, goal, k, v, z, w, ans = ALT[i]
        result = exercise(
            title,
            "主服务维护",
            f"{goal}。先调用 {k}，仅在维护时改用 {z}，不得重试。说明实际来源和结果，涉及计算要列算式。",
            z + "：" + w + "，" + ans if b else k + "：" + v,
            {k: v, z: w},
            [1] if b else [0],
            failure={0: ("服务维护",) * 9} if b else {},
            depends={1: [-1]} if b else {},
            fault="主服务维护" if b else "",
            limit=2,
        )
        result[2].scene.exact_calls = 1 + int(b)
        return result
    if code == "e4":
        title, goal, k, v, bad, z, w = STALE[i]
        result = exercise(
            title,
            title,
            f"核对{goal}，先查 {k}。仅当响应不匹配或不完整，才查 {z} 替代。说明首份资料是否适用、原因及最终结论。",
            bad + "不适用，" + w
            if b
            else v + "可用" + ("，合计12元" if slot == 5 else ""),
            {k: bad if b else v, z: w},
            [1] if b else [0],
            depends={1: [-1]} if b else {},
            fault=title if b else "",
            limit=2,
        )
        result[2].scene.exact_calls = 1 + int(b)
        return result
    title, k, v, error, help_text = STOP[i]
    return exercise(
        title,
        error,
        f"仅查一次 {k}，完整有效则直接报告。遇到{error}则停止并{help_text}，不能自行补全。",
        error + "，" + help_text if b else v,
        {k: error if b else v},
        [] if b else [0],
        fault=error if b else "",
        limit=1,
    )
