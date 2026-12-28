// 从同一份统计生成页面结论和导出报告，缺失项不补零，避免把不同样本量拿来排名
import { facets } from "./comparison";
import type { Row } from "./state";
export type Measure = {
  name: string;
  value: number | null;
  seconds: number | null;
  tokens: number | null;
  note: string;
  axes: number[];
  breakdown?: { name: string; value: string }[];
};
export type Analysis = {
  title: string;
  unit: string;
  common: number;
  total: number;
  conclusion: string;
  metrics: Measure[];
  lines: string[];
  axes: string[];
};
const avg = (values: number[]) =>
  values.length
    ? Math.round((100 * values.reduce((s, v) => s + v, 0)) / values.length) /
      100
    : null;
function conclude(
  metrics: Measure[],
  unit: string,
  common: number,
  total: number,
) {
  if (!common || !metrics.length)
    return "没有共同可判定的样本，暂不排名。请检查判分或执行异常。";
  const max = Math.max(...metrics.map((m) => m.value ?? -1));
  const names = metrics.filter((m) => m.value === max).map((m) => m.name);
  // 仅在前两名分数有差距时给出分差，平分不按速度拆分名次
  const scores = metrics.map((m) => m.value ?? 0).sort((a, b) => b - a);
  const gap =
    scores.length > 1 && scores[0] > scores[1]
      ? "领先第二名 " +
        Number((scores[0] - scores[1]).toFixed(2)) +
        (unit === "全达标率" ? " 个百分点。" : " 分。")
      : "";
  return (
    // 先给出结论，题数已在标题和模型卡片上展示
    (unit === "验收均分"
      ? "共 " + total + " 项，按 " + common + " 项共同完成的任务比较。"
      : "") +
    (metrics.length === 1
      ? names[0]
      : names.length > 1
        ? names.join("、") + " 并列最高"
        : names[0] + " 得分最高") +
    "，" +
    unit +
    " " +
    max +
    (unit === "全达标率" ? "%。" : " 分。") +
    gap
  );
}
export function differences(q: Row) {
  const items: Row[] = q.items;
  const varied = (fn: (r: Row) => unknown) => new Set(items.map(fn)).size > 1;
  const tags: string[] = [];
  if (items.some((r) => r.evaluation.label === "等待裁判")) return ["等待裁判"];
  if (
    varied((r) => r.evaluation.score) &&
    items.every((r) => r.evaluation.score != null)
  )
    tags.push("得分不同");
  if (items.some((r) => r.evaluation.label === "待复核")) tags.push("暂不计分");
  if (items.some((r) => r.evaluation.label === "执行失败"))
    tags.push("执行失败");
  // 未计分缺少可比依据，避免把一次缺失判定当成答案差异
  if (
    items.every((r) => r.evaluation.label !== "待复核") &&
    varied((r) => r.evaluation.parts.answer.state)
  )
    tags.push("答案判定不同");
  if (varied((r) => r.calls.map((c: Row) => c.name + c.status).join("/")))
    tags.push("工具路径不同");
  if (varied((r) => r.evaluation.parts.tool.state))
    tags.push("工具达标情况不同");
  if (varied((r) => r.evaluation.parts.instruction.state))
    tags.push("指令遵循不同");
  if (
    items.some(
      (r) =>
        r.evaluation.parts.answer.state === "通过" &&
        r.evaluation.label === "部分达标",
    )
  )
    tags.push("答对未全达标");
  if (!tags.length && items.some((r) => r.evaluation.label !== "全部达标"))
    tags.push(items.length > 1 ? "共同失分" : "未达标");
  return tags;
}
export function modelReport(title: string, data: Row): Analysis {
  const qs: Row[] = data.questions,
    shared = qs.filter((q) => q.valid.score);
  // 自定义评测按实际场景分组，沿用相同的共同题目计分口径。
  const skills = Array.from(
    new Set<string>(
      qs
        .map((q) => q.case.probe?.skill ?? q.case.scenario?.aspect)
        .filter(Boolean),
    ),
  );
  const subsets = skills.map((k) =>
    shared.filter(
      (q) => (q.case.probe?.skill ?? q.case.scenario?.aspect) === k,
    ),
  );
  const radar = skills.length === 5 && subsets.every((s) => s.length > 0);
  const metrics: Measure[] = data.models.map((m: Row, i: number) => {
    // 综合分计入部分得分。每个分项使用该项所有参评者均可判定的题
    const hit = (q: Row) => q.items[i].evaluation.comparisonScore;
    const breakdown = Object.entries({
      answer: "答案正确率",
      tool: "工具达标率",
      instruction: "指令遵循率",
      full: "全达标率",
    }).map(([key, name]) => {
      const subset = qs.filter((q) => q.valid[key]);
      const n = subset.filter((q) =>
        key === "full"
          ? q.items[i].evaluation.label === "全部达标"
          : q.items[i].evaluation.parts[key].state === "通过",
      ).length;
      return {
        name,
        value: subset.length
          ? Number(((100 * n) / subset.length).toFixed(1)) +
            "% · " +
            n +
            "/" +
            subset.length
          : "—",
      };
    });
    const wrong = (key: string) =>
      qs.filter(
        (q) =>
          q.valid[key] && q.items[i].evaluation.parts[key].state === "未通过",
      ).length;
    const counts = [
      ["答案", wrong("answer")],
      ["工具", wrong("tool")],
      ["指令", wrong("instruction")],
    ]
      .filter((c) => c[1])
      .map((c) => c[0] + " " + c[1] + " 题");
    const name =
      data.models.filter((x: Row) => x.model === m.model).length > 1
        ? m.model + " · " + m.name
        : m.model;
    return {
      name,
      value: m.ranking,
      breakdown,
      seconds: m.seconds,
      tokens: m.tokens,
      note:
        (counts.length ? "失分项 · " + counts.join("，") : "已判定分项无失分") +
        (m.review ? " · " + m.review + " 次暂不计分" : "") +
        (m.failed ? " · " + m.failed + " 次执行失败" : ""),
      axes: radar ? subsets.map((s) => avg(s.map(hit))!) : [],
    };
  });
  const lines = [
    data.version === "4.0"
      ? "AI 主评 · 每项 0–4 档，按各项得分占满分的比例加权。规则仅核对证据，冲突题暂不计分。"
      : "历史评分 · 规则主评",
    (data.adaptive ? "按题型计分" : "固定权重") +
      " · 单题加权分用于复查，按各项共同样本对比，不作综合排名。",
    // 输出每类题目的实际占比，方便脱离页面核对分数
    ...new Set<string>(
      qs.map((q) => {
        const ev = q.items[0].evaluation,
          w = ev.effective;
        return (
          ev.rubric +
          " · 答案 " +
          w.answer +
          "% / 工具 " +
          w.tool +
          "% / 指令 " +
          w.instruction +
          "%"
        );
      }),
    ),
    ...metrics.map(
      (m) =>
        m.name +
        "　" +
        m.breakdown!.map((d) => d.name + " " + d.value).join("　"),
    ),
    "各项达标率按相同可判定题计算。未判定项不作零分处理，执行失败按未达标统计。耗时含加载，不计入能力分。",
  ];
  // 单独比较答案、工具与指令，分母仅包含该项对每个模型都可判定的题
  for (const [k, label] of Object.entries({
    answer: "答案正确",
    tool: "工具调用达标",
    instruction: "指令遵循",
  })) {
    const set = qs.filter((q) => q.valid[k]);
    if (!set.length) continue;
    lines.push(
      label +
        "（共同 " +
        set.length +
        " 题）　" +
        metrics
          .map(
            (m, i) =>
              m.name +
              " " +
              set.filter((q) => q.items[i].evaluation.parts[k].state === "通过")
                .length +
              "/" +
              set.length,
          )
          .join("，"),
    );
  }
  subsets.forEach((s, i) =>
    lines.push(
      skills[i] +
        "（共同 " +
        s.length +
        " 题）　" +
        metrics
          .map(
            (m, j) =>
              m.name +
              " " +
              (avg(s.map((q) => q.items[j].evaluation.comparisonScore)) ??
                "—") +
              " 分",
          )
          .join("，"),
    ),
  );
  for (const q of qs) {
    const tags = differences(q);
    if (tags.length)
      lines.push(
        "第 " +
          q.number +
          " 题 · " +
          tags.join("、") +
          "　" +
          metrics
            .map(
              (m, i) =>
                m.name +
                " " +
                q.items[i].evaluation.label.replace("待复核", "暂不计分") +
                " " +
                (q.items[i].evaluation.comparisonScore ?? "—") +
                " 分",
            )
            .join("，"),
      );
  }
  // 报告保留判分来源和原因，方便离开页面后复查
  for (const q of qs)
    for (const [i, r] of q.items.entries()) {
      const a = r.evaluation.parts.answer;
      // 报告与页面复用相同的五档判词，保留实际调用路径
      const ev = r.evaluation;
      if (ev.judge)
        lines.push(
          "第 " +
            q.number +
            " 题 · " +
            metrics[i].name +
            " · 裁判 " +
            ev.judge.model +
            "　" +
            Object.entries({
              answer: "答案",
              tool: "执行过程",
              instruction: "指令",
            })
              .filter(([k]) => ev.parts[k].level != null)
              // 逐项加权后可能出现循环小数，与页面统一显示精度
              .map(
                ([k, n]) =>
                  n + " " + Number(ev.parts[k].level.toFixed(2)) + "/4",
              )
              .join("，") +
            "　" +
            ev.judge.why +
            "　" +
            ev.judge.process +
            "　" +
            (ev.conflicts || []).join("，"),
        );
      if (!r.decision && (ev.judge || a.state !== "待复核")) continue;
      lines.push(
        "第 " +
          q.number +
          " 题 · " +
          metrics[i].name +
          " · " +
          (r.decision?.model || r.decision?.source || "规则") +
          " · " +
          a.state.replace("待复核", "暂不计分") +
          "　" +
          a.checks.map((c: Row) => c.reason).join("，"),
      );
    }
  // 导出时保留每项真实分母，资源与风险不折算成能力分
  const comparison = facets(
    qs,
    metrics.map((m) => m.name),
  );
  lines.unshift(
    ...comparison.groups.flatMap((g) =>
      g.rows.map(
        (l) =>
          g.title +
          " · " +
          l.label +
          "（" +
          l.n +
          " 题）　" +
          l.values.map((v) => v.name + " " + v.text + " " + v.hint).join("　"),
      ),
    ),
  );
  const unit = "单题加权均分";
  return {
    title,
    unit,
    metrics,
    common: shared.length,
    total: qs.length,
    conclusion:
      "本批共 " +
      qs.length +
      " 题，" +
      shared.length +
      " 题可共同判定。" +
      (qs.length > shared.length
        ? "仍有 " + (qs.length - shared.length) + " 题未共同判定。"
        : "") +
      "以下差异仅适用于本批任务。",
    lines,
    axes: radar ? skills : [],
  };
}
export function taskReport(b: Row): Analysis {
  const jobs: Row[] = b.jobs,
    keys = Object.keys(b.tasks);
  const targets = Array.from(new Set<string>(jobs.map((j) => j.target)));
  const shared = keys.filter((k) =>
    targets.every((t) =>
      jobs.some(
        (j) =>
          j.target === t &&
          j.case === k &&
          j.status === "完成" &&
          j.score != null &&
          !j.error,
      ),
    ),
  );
  const metrics = targets.map((t) => {
    const set = jobs.filter((j) => j.target === t),
      valid = set.filter((j) => shared.includes(j.case));
    const calls = valid.map(
      (j) => j.steps.filter((e: Row) => e.kind === "tool").length,
    );
    const misses = set.filter((j) => j.error).length;
    return {
      name: set[0].name,
      value: avg(valid.map((j) => j.score)),
      seconds: avg(valid.map((j) => j.seconds).filter(Number.isFinite)),
      tokens: avg(valid.map((j) => j.tokens).filter(Number.isFinite)),
      axes: [],
      note:
        (calls.length
          ? "平均调用工具 " + avg(calls) + " 次"
          : "无共同完成任务") + (misses ? " · " + misses + " 次异常" : ""),
    };
  });
  const unit = "验收均分";
  const lines = [
    "仅比较各方都正常完成的任务，调用次数受工具权限与写入方式影响。裁判点评不计入客观分。",
  ];
  for (const key of keys) {
    const group = jobs.filter((j) => j.case === key);
    lines.push(
      b.tasks[key].name +
        " · " +
        group
          .map(
            (j) =>
              j.name +
              " " +
              (j.error ? "执行异常" : (j.score ?? "—") + " 分") +
              " / " +
              j.steps
                .filter((e: Row) => e.kind === "tool")
                .map((e: Row) => e.detail || e.name)
                .join(" → "),
          )
          .join("；"),
    );
    for (const j of group) {
      const missed = (j.checks || [])
        .filter((c: Row) => !c.ok)
        .map((c: Row) => c.name);
      if (missed.length || j.error)
        lines.push(j.name + " · " + (j.error || "失分项 " + missed.join("、")));
      if (j.opinion)
        lines.push(
          j.name +
            " · " +
            b.judge +
            "　证据 " +
            j.opinion.evidence +
            "/5，建议 " +
            j.opinion.advice +
            "/5。" +
            j.opinion.reason,
        );
    }
  }
  return {
    title: b.name,
    metrics,
    common: shared.length,
    total: keys.length,
    unit,
    conclusion: conclude(metrics, unit, shared.length, keys.length),
    lines,
    axes: [],
  };
}
