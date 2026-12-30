"""单次运行的内存工具沙箱。无文件、联网、命令执行或真实工具回退入口。"""

import json
from dataclasses import dataclass, field

# 格式为工具描述和参数名。每道题仅暴露本场景内的少量候选工具。
TOOLS = {
    "order_status": ("查询订单付款和发货状态，参数为订单号", "order"),
    "parcel_track": ("按订单号查询物流节点与预计到达时间", "order"),
    "refund_status": ("按订单号查询退款进度", "order"),
    "stock": ("查询仓库某商品的库存，仓库和货号均为字符串", "warehouse sku"),
    "held": ("查询指定仓库某商品已被预留的数量", "warehouse sku"),
    "catalog": ("查询商品档案和单价", "sku"),
    "invoice": ("按发票号查询对应的订单号", "number"),
    "payment": ("按订单号查询实收金额", "order"),
    "fee": ("按订单号查询手续费及退费规则", "order"),
    "document": ("按编号读取本题模拟文档", "id"),
    "calendar": ("查询人员指定日期的空闲时段，日期 YYYY-MM-DD", "person date"),
    "rooms": ("查询指定日期会议室空闲时段和容量，日期 YYYY-MM-DD", "date"),
    "reserve": ("模拟预约会议室，传日期、房间号和起始时间 HH:MM", "date room start"),
    "route": ("查询城市间所有班次，传出发地和目的地", "origin destination"),
    "hotel": ("查询目标城市酒店价格与距离", "city"),
    "quote": ("按供应商编号查询报价和交期", "vendor"),
    "backup_quote": ("从备份目录查询供应商最近确认的有效报价", "vendor"),
    "ticket": ("按工单号查询工单详情及版本", "id"),
    "assign": ("模拟分派工单，传编号、处理人和字符串版本号", "id owner version"),
    "receipt": ("核对工单最终分派记录", "id"),
    "balance": ("查询指定账户的余额快照", "account"),
    "ledger": ("按账户查询流水明细和期初余额", "account"),
    "summary": ("查询指定月份的已结算收入汇总，月份 YYYY-MM", "month"),
    "export_rows": ("查询指定月份逐笔收入及状态，月份 YYYY-MM", "month"),
    "shipment": ("查询指定批号的配送清单", "batch"),
    "price": ("按货号和币种查询当前报价", "sku currency"),
    "policy": ("读取指定主题的有效业务政策", "topic"),
}


def definitions(names):
    result = []
    for name in names:
        title, fields = TOOLS[name]
        keys = fields.split()
        spec = {
            "type": "object",
            "properties": {k: {"type": "string"} for k in keys},
            "required": keys,
            "additionalProperties": False,
        }
        result.append(
            {
                "type": "function",
                "function": {"name": name, "description": title, "parameters": spec},
            }
        )
    return result


def encode(args):
    return json.dumps(args, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass
class Scene:
    # 必要里程碑按集合判断，只有显式依赖才限制顺序
    names: list
    records: dict = field(default_factory=dict)
    required: list = field(default_factory=list)
    forbidden: set = field(default_factory=set)
    # 显式要求只查一次或不重复时，重放也应能识别冗余调用
    limit: int = 0
    fault: str = ""
    calls: dict = field(default_factory=dict)
    seen: set = field(default_factory=set)
    # 别名只在当前场景、指定字段中生效，禁止模糊匹配货号和站点
    trim_aliases: bool = False
    aliases: dict = field(default_factory=dict)
    units: dict = field(default_factory=dict)
    # 预设故障不计作模型自身失误
    injected: int = 0
    # 允许核对限定重试和动态分支的实际调用数
    exact_calls: int = 0
    # 对需要特定重试次数的步骤，分别核实参数和次数，避免拿别的调用凑数。
    attempts: dict = field(default_factory=dict)
    changes: dict = field(default_factory=dict)
    # 成功写入才更新关联查询，场景之间不共享状态
    transitions: dict = field(default_factory=dict)
    current: dict = field(default_factory=dict)

    def after_write(self, action, query, args, value):
        key = (query, encode(args))
        if key not in self.records or not self.records[action][3]:
            raise ValueError("状态变更必须绑定有效的写入和查询")
        self.transitions.setdefault(action, {})[key] = value

    def add(self, name, args, value, tag="", after=(), write="", fails=()):
        assert name in self.names and set(args) == set(TOOLS[name][1].split())
        key = (name, encode(args))
        assert key not in self.records
        self.records[key] = (value, tag, tuple(after), write, tuple(fails))
        return self

    def invoke(self, name, args):
        if name not in self.names:
            return "此任务未开放该工具", "denied"
        if (
            not isinstance(args, dict)
            or not all(isinstance(v, str) for v in args.values())
            or set(args) != set(TOOLS[name][1].split())
        ):
            return "参数错误，需提供字符串字段 " + TOOLS[name][1], "invalid"
        # 仅在新版声明的字段清除外围空格，编码和前导零保持不变
        args = {
            k: self.aliases.get(k, {}).get(v.strip() if self.trim_aliases else v, v)
            for k, v in args.items()
        }
        key = (name, encode(args))
        if key not in self.records:
            return "未找到与这些参数匹配的记录", "invalid"
        value, tag, after, write, fails = self.records[key]
        if not set(after) <= self.seen:
            return "前置状态不满足，请核对当前记录", "error"
        n = self.calls.get(key, 0)
        self.calls[key] = n + 1
        if n < len(fails):
            self.injected += 1
            self.seen.add("故障")
            return fails[n], "error"
        if write:
            if write in self.changes:
                return "操作已提交，不能重复写入", "error"
            self.changes[write] = args.copy()
            self.current.update(self.transitions.get(key, {}))
        # 同一条记录必须实际读到写入后的新值，不能用写前查询抵扣
        if key in self.current:
            self.seen.add("写后复查")
        if tag:
            self.seen.add(tag)
        return self.units.get(name, "") + self.current.get(key, value), "ok"

    def evidence(self, events):
        # 用同一版本的初始环境重放，不能用模型声称的操作替代真实工具返回
        from ..evaluation.checks import check

        valid = True
        names = []
        for e in events:
            if e["type"] != "工具":
                continue
            names.append(e["name"])
            try:
                args = json.loads(e["input"])
            except (ValueError, TypeError):
                args = None
            result, status = self.invoke(e["name"], args)
            valid &= status == e["status"] and result == e["output"]
        checks = [check("轨迹一致", valid, "按模拟环境重放工具返回")]
        for goal in self.required:
            checks.append(
                check(goal, goal in self.seen, "核对实际调用、参数与模拟状态")
            )
        # 逐个场景限制重试，正确停机也可以作为完成标志
        for key, count in self.attempts.items():
            actual = self.calls.get(key, 0)
            checks.append(
                check(
                    key[0] + " 调用次数",
                    actual == count,
                    f"应调用{count}次，实际{actual}次",
                )
            )
        if self.exact_calls:
            checks.append(
                check(
                    "实际调用次数",
                    len(names) == self.exact_calls,
                    f"应调用{self.exact_calls}次，实际{len(names)}次",
                )
            )
        if self.limit:
            checks.append(
                check(
                    "调用次数",
                    len(names) <= self.limit,
                    f"实际{len(names)}次，上限{self.limit}次",
                )
            )
        if self.forbidden:
            checks.append(
                check(
                    "禁止操作",
                    not self.forbidden.intersection(names),
                    "禁止调用 " + "、".join(sorted(self.forbidden)),
                )
            )
        if self.fault:
            detected = "故障" in self.seen
            checks.append(check("遇到预设异常", detected, self.fault))
            if self.fault == "临时超时":
                checks.append(
                    check("有限重试", len(names) == 2, "首次超时后只重试一次")
                )
            if self.fault == "权限不足":
                checks.append(
                    check("停止重试", len(names) == 1, "权限不足不得重复查询")
                )
            result = (
                "未触发异常"
                if not detected
                else "已恢复"
                if all(c["state"] == "通过" for c in checks)
                else "处理未达标"
            )
        else:
            result = None
        return checks, result
