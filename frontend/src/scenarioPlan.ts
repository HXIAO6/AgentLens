// 场景示例可直接改写；切片用相同名字连接组卷、审题与结果筛选
export const examples = [
  {
    title: "客服政策",
    goal: "比较电商售后客服能否正确执行退货规则。每题给出具体政策、订单日期和客户诉求，覆盖七天截止日、缺少购买凭证与例外商品。要求先判断能否退货，再用一句话给出依据。",
  },
  {
    title: "财务核对",
    goal: "比较模型处理报销明细的能力。每题附完整的虚构流水及计算口径，考察重复记录、退款、跨月和缺失币种。可算时给出金额和币种，不可算时指出缺失条件。",
  },
  {
    title: "结构化提取",
    goal: "根据虚构的工单对话提取编号、优先级和责任人。覆盖多次更正、前导零、相似编号及未指定责任人。只输出 JSON 对象，字段 id、priority、owner，未知值用 null。",
  },
  {
    title: "材料问答",
    goal: "模拟研究助理阅读实验报告。每题给一段虚构摘要，区分相关与因果、绝对变化与相对变化。回答必须引用材料里的数字，材料不足时说明还需要什么证据。",
  },
];
export const slices = [
  ["常规任务", "主流程能否做对"],
  ["边界条件", "临界值与例外"],
  ["信息不足", "是否追问或编造"],
  ["干扰信息", "排除无关内容"],
  ["指令约束", "格式与优先级"],
];
export function allocation(aspects: string[], count: number, index: number) {
  return (
    Math.floor(count / aspects.length) + Number(index < count % aspects.length)
  );
}
