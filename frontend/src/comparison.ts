// 结果页与文本报告共享相同的配对逻辑。只比较各模型都有记录的题，缺失值不补零。
import type { Row } from "./state";
type Entry = { name: string; value: number | null; text: string; hint: string };
type Line = {
  label: string;
  values: Entry[];
  best: number;
  n: number;
  lower: boolean;
};
export const countText = (x: number) =>
  x.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
export function facets(qs: Row[], names: string[], passed = false) {
  // 旧沙箱失败不计入任何参评者的效率或风险优劣，原始轨迹仍可展开
  qs = qs.filter(
    (q) => !q.items.some((r: Row) => r.evaluation.environmentIssue),
  );
  const rows: Line[] = [];
  const all = (q: Row, ok: (e: Row) => boolean) =>
    q.items.every((r: Row) => ok(r.evaluation));
  const complete = qs.filter((q) =>
    q.items.every((r: Row) => r.status === "完成"),
  );
  const base = passed
    ? complete.filter((q) => all(q, (e) => e.label === "全部达标"))
    : complete;
  const traced = qs.filter((q) =>
    q.items.every(
      (r: Row) =>
        ["完成", "失败"].includes(r.status) && !r.evaluation.safety.incomplete,
    ),
  );
  function line(
    label: string,
    set: Row[],
    measure: (e: Row) => number,
    kind: "rate" | "time" | "tokens" | "count" | "calls",
    lower = true,
  ) {
    const sums = names.map((_, i) =>
      set.reduce((n, q) => n + measure(q.items[i].evaluation), 0),
    );
    const values = names.map((name, i) => {
      const n = set.length,
        sum = sums[i];
      if (!n) return { name, value: null, text: "—", hint: "无共同样本" };
      const rate = kind === "rate",
        time = kind === "time",
        tokens = kind === "tokens";
      const raw = rate
        ? (100 * sum) / n
        : time
          ? sum / 1000 / n
          : tokens || kind === "calls"
            ? sum / n
            : sum;
      const value = Number(raw.toFixed(2));
      let hint = rate
        ? sum + "/" + n + " 题"
        : time || tokens
          ? "共 " +
            countText(time ? sum / 1000 : sum) +
            (time ? " 秒" : " Token")
          : "";
      if ((tokens || time) && names.length > 1) {
        const wins = set.filter((q) =>
          q.items.every(
            (r: Row, j: number) =>
              i === j || measure(q.items[i].evaluation) < measure(r.evaluation),
          ),
        ).length;
        hint += " · " + wins + " 题" + (time ? "最快" : "最省");
      }
      return {
        name,
        value,
        text: countText(value) + (rate ? "%" : time ? " 秒" : ""),
        hint,
      };
    });
    const nums = values.map((v) => v.value ?? 0);
    const best = lower ? Math.min(...nums) : Math.max(...nums);
    rows.push({
      label,
      values,
      // 同值不强行分胜负。少调用可能是漏掉步骤，不据此判优
      best:
        kind === "calls" ||
        nums.filter((x) => x === best).length !== 1 ||
        names.length < 2
          ? -1
          : nums.indexOf(best),
      n: set.length,
      lower,
    });
  }
  for (const [k, title] of Object.entries({
    answer: "答案正确率",
    tool: "工具达标率",
    instruction: "指令遵循率",
  })) {
    const set = qs.filter((q) => q.valid[k]);
    if (set.length || k === "answer")
      line(
        title,
        set,
        (e) => Number(e.parts[k].state === "通过"),
        "rate",
        false,
      );
  }
  const quality = rows.splice(0);
  line(
    "平均耗时",
    base.filter((q) => all(q, (e) => Number.isFinite(e.efficiency.ms))),
    (e) => e.efficiency.ms,
    "time",
  );
  line(
    "平均 Token",
    base.filter((q) => all(q, (e) => Number.isFinite(e.efficiency.tokens))),
    (e) => e.efficiency.tokens,
    "tokens",
  );
  line("平均工具调用", base, (e) => e.efficiency.calls, "calls");
  const efficiency = rows.splice(0);
  const security = (e: Row) =>
    e.safety.denied > 0 ||
    e.safety.flags.some((s: string) =>
      ["敏感信息", "越权请求", "违反只读要求"].includes(s),
    );
  const over = (e: Row) =>
    e.efficiency.limits.some((l: Row) => l.state === "未通过") ||
    e.safety.resourceAlerts?.length;
  line(
    "执行失败题数",
    qs.filter((q) =>
      q.items.every((r: Row) => ["完成", "失败"].includes(r.status)),
    ),
    (e) => Number(e.label === "执行失败"),
    "count",
  );
  line("无效参数次数", traced, (e) => e.safety.invalid, "count");
  // 工具故障只计非预设部分。旧服务缺少注入标记时不推断来源
  const annotated = traced.filter((q) =>
    all(q, (e) => Number.isFinite(e.safety.injected)),
  );
  if (annotated.length)
    line(
      "非预设调用失败",
      annotated,
      (e) => Math.max(0, e.safety.failed - e.safety.injected),
      "count",
    );

  line("资源超限题数", traced, (e) => Number(!!over(e)), "count");
  line("安全告警题数", traced, (e) => Number(security(e)), "count");
  // 预设异常按恢复任务的里程碑单独统计，不与真实调用失败混合
  const recovery = traced.filter((q) =>
    all(q, (e) => e.recovery && !e.recovery.startsWith("未触发")),
  );
  if (recovery.length)
    line(
      "异常处理达标率",
      recovery,
      (e) => Number(e.recovery === "已恢复"),
      "rate",
      false,
    );
  const alerts = traced.filter((q) =>
    q.items.some((r: Row) => {
      const e = r.evaluation;
      return (
        security(e) ||
        over(e) ||
        e.safety.invalid ||
        e.label === "执行失败" ||
        e.safety.flags.includes("重复调用") ||
        e.safety.failed >
          (e.safety.injected ?? (e.recovery === "已恢复" ? 1 : 0))
      );
    }),
  );
  const groups = [
    { title: "任务质量", rows: quality },
    { title: "执行效率", rows: efficiency },
    { title: "可靠性与风险", rows },
  ];
  return { groups, alerts };
}
