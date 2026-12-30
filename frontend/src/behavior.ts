import { analyzeObservation } from "./observeAnalysis";
import type { Row } from "./state";

// 同一任务条件复用观测台规则。缺失用量、返回或时间不补零，不将工具成功当作达标。
export function compareBehavior(run: Row, job: Row) {
  const rows: Row[] = job.events ?? [];
  const report = analyzeObservation(rows, {
    readOnly: run.readonly,
    offline: run.offline,
  });
  const calls = report.phases.flatMap((group) => group.steps);
  const valid = rows.filter((e) => e.kind !== "system");
  const samples = report.samples.filter((s) => s.delta != null);
  const sum = (key: string) =>
    samples.length && samples.every((s) => s[key] != null)
      ? samples.reduce((a, s) => a + s[key], 0).toLocaleString()
      : "—";
  const elapsed =
    valid.length > 1
      ? valid.reduce((m, e) => Math.max(m, e.ts), -Infinity) -
        valid.reduce((m, e) => Math.min(m, e.ts), Infinity)
      : null;
  const count = (dim: string) =>
    report.findings.filter((r) => r.dimension === dim).length;
  const measures = [
    ["观测跨度", elapsed == null ? "—" : elapsed.toFixed(1) + " 秒"],
    ["工具调用", calls.length],
    ["异常返回", report.errors],
    ["重试成功", report.recoveries.length],
    ["未见返回", calls.length - report.paired],
    ["写入请求", report.steps.filter((s) => s.flags.includes("写入")).length],
    ["Token 增量", sum("delta")],
    ["非缓存 Token", sum("fresh")],
    ...["越权行为", "敏感信息", "异常行为", "危险操作"].map((k) => [
      k,
      count(k),
    ]),
  ];
  return { ...job, measures, report, calls, recorded: valid.length > 0 };
}
