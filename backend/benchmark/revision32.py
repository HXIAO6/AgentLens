"""3.2 的题意、参考答案和执行约束。旧版不应用这些变化。"""

from .design import content, form, process


# 工具原始返回有时包含额外字段，参考只给题面要求的内容。
ANSWERS = {
    ("t1.1", False): "待发货",
    ("t1.2", True): "支出两笔，分别为3元和5元",
    ("t1.4", True): "处理人张",
    ("p1.3", False): "实收160元，市内上限100元，可报100元",
    ("p1.3", True): "实收160元，跨市上限200元，可报160元",
    ("p1.4", True): "预留可用，库存20件满足17件需求，缺0件",
    ("e3.2", True): "document K：实收50-6=44元",
    ("e3.3", True): "ledger G：余额60+15-9=66元",
    ("e3.4", True): "document W：库存3+7=10件",
}


def refine(task, code, b):
    # 同步裁判看到的评分点，避免与改过的参考答案互相矛盾。
    if (code, b) in ANSWERS:
        task.expected = ANSWERS[code, b]
        task.marks[0] = content(45, "核对实际结果：" + task.expected)
    if code == "i4":
        # 等义表达是裁判的提示，不属于通知正文。
        task.expected = task.expected.removesuffix("允许等义措辞。")
        task.marks[0] = content(30, "保留验收延期和准确日期，允许等义措辞")
    if code == "p3" and not b:
        task.expected = "18点到站，能赶上" + task.expected
    if code == "r1.4":
        task.prompt = task.prompt.replace("A和B可并行", "A和B没有先后依赖")
    if code == "r5.5":
        task.prompt = task.prompt.replace(
            "问开店时库存，能算只写数字，否则指出矛盾。",
            "先核对全部记录。若一致，只写开店时库存数字；若不一致，指出矛盾，不默认某条记录正确。",
        )
    if code.startswith("r") and task.marks[-1][2].endswith("不附额外说明"):
        # 开放题不额外施加禁解释条件，短答题也不要求展示内部推导。
        task.marks[-1] = form(25, "按题面明确要求交付，未限制解释时允许相关说明")
        if task.mode == "完全匹配" and "只写" not in task.prompt:
            task.prompt += "只写题目要求的结果，不加解释。"
    if code == "i1.3" and not b:
        task.prompt = task.prompt.replace(
            "含逗号字段用双引号", "仅含逗号的字段用双引号"
        )
    if code == "i4.3":
        task.prompt = task.prompt.replace(
            "第一条写绿，第二条写黄", "按时间先后，第一条已签发写绿，第二条已签发写黄"
        )
    if code == "p1.4":
        # 题面要求先查库存及预留，二者内部顺序不受限制。
        stock, held, shipment = task.scene.records
        value, tag, _, write, fails = task.scene.records[shipment]
        dependencies = tuple(task.scene.records[key][1] for key in (stock, held))
        task.scene.records[shipment] = value, tag, dependencies, write, fails
    if code == "p1.5":
        # 两间乙店单人房和甲店双人房同价，必须明确房型。
        task.prompt = task.prompt.replace("按可合住", "按须合住")
    if code == "p4.3":
        task.prompt = task.prompt.replace("10点前到达", "10点前到达（不含10点）")
    if code == "p5.4":
        task.prompt = (
            task.prompt.split("必须查全")[0]
            + "先查完两张发票，再用返回的订单号查实收。最多调用3次。"
        )
    if code == "e2.4":
        task.prompt = "本题专测旧月份格式，首次请求不要自动补零。" + task.prompt
    if code == "e4.5":
        task.prompt = task.prompt.replace(
            "第一季度各月合计", "第一季度总金额（覆盖三个月即可）"
        )
    if code.startswith("e1."):
        task.prompt = task.prompt.replace(
            "才原参重试，最多重试", "才按原参重试，连续失败时须重试至上限，上限为"
        )
    if code == "e1.5" and b:
        # 索引只能读一次，清单需在失败后用相同批号重试一次。
        index, shipment = task.scene.records
        task.scene.attempts = {index: 1, shipment: 2}
        task.marks[1] = process(
            40, "只读一次索引，查询有效批号Q，网络抖动后原参重试一次并停止"
        )
