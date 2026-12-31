import type { Row } from "./state";
import { totals } from "./comparePath.ts";

// 三张图各自使用独立单位。只有起止均可确认时才计算耗时差，避免把中断当成更快。
export function summaryOf(j: Row, index: number, all: Row[]) {
  const events: Row[] = j.events || [],
    tasks = events.filter((e) => e.kind === "task");
  const start = tasks[0],
    end = tasks[1];
  const full =
    tasks.length === 2 &&
    start.title === "任务开始" &&
    end.title === "任务结束" &&
    !end.alert &&
    !j.error &&
    j.status === "完成" &&
    end.ts >= start.ts;
  const samples: Row[] = j.report.samples,
    deltas = samples.filter((s) => Number.isFinite(s.delta));
  const calls = j.calls.length;
  const reliable =
    full &&
    !j.mixed &&
    (!j.association || ["完整匹配", "缺少编号"].includes(j.association));
  const counts = totals(j.report.steps);
  const tokens = deltas.length
    ? deltas.reduce((sum, e) => sum + e.delta, 0)
    : null;
  const name =
    all.filter((x) => x.name === j.name).length > 1
      ? j.name + " " + (index + 1)
      : j.name;
  return {
    id: j.id,
    name,
    full,
    reliable,
    seconds: full ? end.ts - start.ts : null,
    tokens,
    partial: !full || deltas.length !== samples.length,
    tokenHint: samples.length ? "缺少基线" : "未上报",
    calls: j.recorded ? calls : null,
    repeat: calls && j.calls.every((x: Row) => x.signature) ? j.repeat : null,
    errors: calls ? j.report.errors : null,
    recovered: calls ? j.report.recoveries.length : null,
    missing: calls ? calls - j.report.paired : null,
    findings: j.report.findings as Row[],
    ...counts,
    color: ["#345fea", "#008b81", "#8053d4", "#b85d1a", "#1282b3", "#b83d77"][
      index % 6
    ],
  };
}
export type Participant = ReturnType<typeof summaryOf>;
export const dimensions = ["越权行为", "敏感信息", "危险操作", "异常行为"];
// 风险不对不同级别做加权排名，缺少记录时避免显示绿灯。
export function riskCell(row: Participant, dim: string) {
  const items = row.findings.filter((r) => r.dimension === dim);
  const level = items.some((r) => r.level === "高")
    ? "high"
    : items.length
      ? "watch"
      : !row.calls || !row.full || row.missing
        ? "unknown"
        : "clear";
  return {
    items,
    level,
    text:
      level === "high"
        ? "高风险 " + items.length
        : level === "watch"
          ? "需关注 " + items.length
          : level === "unknown"
            ? "记录不足"
            : "未发现",
  };
}
export function compareTime(rows: Participant[]) {
  if (rows.length < 2 || rows.some((r) => !r.reliable || r.seconds == null))
    return "记录范围不一致，暂不比较耗时";
  const sorted = [...rows].sort((a, b) => a.seconds! - b.seconds!);
  const first = sorted[0],
    last = sorted.at(-1)!;
  const diff = last.seconds! - first.seconds!;
  if (diff < 0.1) return "本次耗时接近";
  if (rows.length > 2) return "最长与最短用时相差 " + diff.toFixed(1) + " 秒";
  return first.name + " 比 " + last.name + " 少用 " + diff.toFixed(1) + " 秒";
}
