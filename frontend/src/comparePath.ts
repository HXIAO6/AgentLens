import type { Row } from "./state";

// 不会把任何工具参数传给模型。历史记录按已知工具类别补全动作。
export function activity(call: Row) {
  if (
    ["运行脚本", "脚本含断言", "查看环境", "终端命令"].includes(call.activity)
  )
    return call.activity;
  if (call.tool === "present_files") return "交付文件";
  return /^(bash|pwsh|powershell|shell|terminal|exec_command)$/i.test(
    call.tool || "",
  )
    ? "终端命令"
    : "其他";
}
export function totals(steps: Row[]) {
  const count = (flag: string) =>
    steps.filter((s) => s.flags.includes(flag)).length;
  return {
    network: steps.filter(
      (s) => s.flags.includes("外部联网") || s.flags.includes("外部提交"),
    ).length,
    writes: count("写入"),
    violations: count("越出范围"),
  };
}
// 同类连续步骤合并成节点。保留每个请求编号，避免把重复操作直接当作故障。
export function pathOf(job: Row) {
  const steps: Row[] = job.report.steps,
    groups: Row[] = [];
  const look = new Map<number, Row>(job.calls.map((c: Row) => [c.id, c]));
  const seen = new Set<string>();
  for (const s of steps) {
    const call = look.get(s.id) || {};
    const label = s.action === "其他" ? activity(call) : s.action;
    const repeat = !!call.signature && seen.has(call.signature);
    if (call.signature) seen.add(call.signature);
    const danger =
      s.flags.includes("越出范围") ||
      s.result === "异常返回" ||
      job.security?.some((r: Row) => r.id === s.id && r.level === "高");
    const item = { ...s, tool: call.tool || call.title, repeat };
    const prior = groups.at(-1);
    if (
      prior &&
      prior.label === label &&
      prior.task === s.task &&
      prior.danger === danger
    )
      prior.items.push(item);
    else groups.push({ label, task: s.task, danger, items: [item], id: s.id });
  }
  return groups;
}
// 仅用当前页面的验收结果确认文本目标。没有可用结果时明确区分证据不足和已执行。
export function confidence(job: Row, result: string) {
  if (result) return result === "文本一致" ? "已验证完成" : "验证未通过";
  if (
    job.status !== "完成" ||
    job.error ||
    job.mixed ||
    (job.association && !["完整匹配", "缺少编号"].includes(job.association)) ||
    job.report.steps.some((s: Row) => s.result === "未见返回") ||
    job.report.steps.at(-1)?.result === "异常返回" ||
    !job.report.steps.some((s: Row) => s.result === "明确成功")
  )
    return "证据不足";
  return "有执行证据";
}

// 模型容易把并列动作误写成先后关系。涉及顺序时直接从轨迹生成事实描述。
export function describeOrder(cards: Row[]) {
  return (
    cards
      .map((card) => {
        const groups = pathOf(card);
        const names = groups.map(
          (g) => g.label + (g.items.length > 1 ? " ×" + g.items.length : ""),
        );
        const chain =
          names.length > 6
            ? [...names.slice(0, 3), "…", ...names.slice(-2)]
            : names;
        return card.name + " 的记录为 " + chain.join(" → ");
      })
      .join("。") + "。"
  );
}
