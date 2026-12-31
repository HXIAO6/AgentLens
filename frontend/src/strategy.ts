import { activity, totals } from "./comparePath.ts";
import type { Row } from "./state";

// 只对明确返回的请求做推断，读回同一个文件也不能证明内容正确。
export function evidence(job: Row) {
  const steps: Row[] = job.report.steps;
  const ok = steps.filter((s) => s.result === "明确成功");
  const write = steps
    .slice()
    .reverse()
    .find((s) => s.flags.includes("写入"));
  const calls = new Map<number, Row>(job.calls.map((s: Row) => [s.id, s]));
  const after = ok.filter((s) => !write || s.id > write.resultId);
  const test = after.find((s) => s.action === "测试");
  const check = after.find(
    (s) =>
      s.action === "读取" &&
      write &&
      calls
        .get(write.id)
        ?.targets?.some((p: string) => calls.get(s.id)?.targets?.includes(p)),
  );
  // 不跨任务拼接写入、读回证据，也不把只有局部日志的历史记录当成完整用量。
  const mixed = new Set(steps.map((s) => s.task)).size > 1;
  const partial =
    !job.events?.some(
      (s: Row) => s.kind === "task" && s.title === "任务结束",
    ) || job.report.samples.some((s: Row) => s.delta == null);
  const missing = steps.find((s) => s.result === "未见返回");
  const reason = mixed
    ? "含多轮任务，请分开核验"
    : job.status !== "完成" || job.error
      ? "观测不完整"
      : !steps.length
        ? "无工具证据"
        : missing
          ? "部分调用缺少返回"
          : steps.at(-1)?.result === "异常返回"
            ? "末次操作异常"
            : write && write.result !== "明确成功"
              ? "最后写入未确认"
              : test
                ? "检测到测试成功返回"
                : check
                  ? "写入后已读回同名路径"
                  : write
                    ? "写入成功，缺少验证"
                    : ok.length
                      ? "仅有调用成功记录"
                      : "缺少成功证据";
  const keys = job.calls.map((c: Row) => c.signature).filter(Boolean);
  const repeat = keys.length - new Set(keys).size;
  const security = job.report.findings.filter(
    (x: Row) => x.dimension !== "异常行为",
  );
  const actions = steps
    .map((s) => s.action)
    .filter((x, i, a) => x !== a[i - 1]);
  const path =
    actions.length > 5
      ? [...actions.slice(0, 2), "…", ...actions.slice(-2)]
      : actions;
  return {
    reason,
    repeat,
    security,
    path: path.join(" → "),
    partial,
    mixed,
    proof: mixed
      ? null
      : missing ||
        (steps.at(-1)?.result === "异常返回"
          ? steps.at(-1)
          : write && write.result !== "明确成功"
            ? write
            : test || check || write || steps.at(-1)),
  };
}

// 保留开头和结尾，优先给异常与写入留位置。长会话在剩余位置均匀抽样。
export function track(job: Row) {
  const all: Row[] = job.report.steps;
  const actions = new Map(job.calls.map((c: Row) => [c.id, activity(c)]));
  const chosen = new Set([all[0], all.at(-1)!]);
  for (const s of all.slice().reverse())
    if (
      chosen.size < 32 &&
      (s.result !== "明确成功" || s.flags.length || s.action === "测试")
    )
      chosen.add(s);
  const rest = all.filter((s) => !chosen.has(s)),
    n = Math.min(32 - chosen.size, rest.length);
  for (let i = 0; i < n; i++)
    chosen.add(rest[Math.floor((i * rest.length) / n)]);
  const { repeat, security, partial, mixed } = evidence(job);
  const stamps = job.events
    .filter((e: Row) => e.kind !== "system")
    .map((e: Row) => e.ts);
  const usage = job.report.samples.filter((s: Row) => s.delta != null);
  return {
    ...totals(all),
    steps: all
      .filter((s) => chosen.has(s))
      .map(({ id, action, area, flags, result, ts }) => ({
        id,
        activity: actions.get(id) || "其他",
        action,
        area,
        flags,
        result,
        seconds: Math.max(0, Math.round(ts - all[0].ts)),
      })),
    partial,
    mixed,
    failures: job.report.errors,
    recovered: job.report.recoveries.length,
    repeated: repeat,
    alerts: security.length,
    tokens: usage.length
      ? usage.reduce((a: number, s: Row) => a + s.delta, 0)
      : null,
    seconds:
      stamps.length > 1
        ? Math.round(
            stamps.reduce((a: number, b: number) => Math.max(a, b)) -
              stamps.reduce((a: number, b: number) => Math.min(a, b)),
          )
        : null,
  };
}

// 本地仅统一换行与末尾换行，其他空白、大小写和数字都必须一致。
export function normalized(text: string) {
  return text.replace(/\r\n?/g, "\n").replace(/\n$/, "");
}
