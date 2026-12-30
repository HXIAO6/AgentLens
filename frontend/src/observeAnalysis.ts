import { classifyFindings } from "./securityFindings.ts";
import { analyzeSecurity, type Boundary } from "./observeSecurity.ts";
import type { Row } from "./state";

// 阶段只反映可见动作。工具参数与输出正文始终留在客户端日志中。
function phase(e: Row) {
  const name = [e.action, e.title, e.tool].join(" ");
  if (e.fileMode === "write" || /补丁|写入|修改|保存|编辑|创建源码/.test(name))
    return "修改文件";
  if (/测试|构建|验证|检查前端|pytest|test\b/i.test(name)) return "测试验证";
  if (
    e.fileMode === "read" ||
    /读取|查看|搜索|列出|read|grep|glob|list_files/i.test(name)
  )
    return "查阅资料";
  if (/等待|进度|wait|sleep/.test(name)) return "等待响应";
  return "执行操作";
}
export function analyzeObservation(
  events: Row[],
  scope: Boundary = { readOnly: false, offline: false },
) {
  const issues: Row[] = [],
    phases: Row[] = [],
    recoveries: Row[] = [],
    samples: Row[] = [];
  const pending = new Map<string, Row>(),
    failed = new Map<string, Row>(),
    durations = new Map<string, number[]>();
  let recent: Row[] = [],
    previous: Row | undefined,
    chain = 0,
    lastFailure = "",
    orphan = 0,
    paired = 0,
    errors = 0,
    confirmed = 0,
    compactions = 0,
    segment = 0;
  const results = new Map<number, Row>();
  const changes = new Map<string, Row>();
  const add = (
    e: Row,
    title: string,
    why: string,
    tip: string,
    ids: number[] = [e.id],
  ) => issues.push({ id: e.id, title, why, tip, ids });
  for (const e of events) {
    if (e.kind === "task" || e.kind === "system") {
      // 工作区快照不代表任务切换，保留连续请求。
      if (e.title === "建立工作区基线") continue;
      // 即使没有任何工具调用，客户端也可能已明确返回任务失败。
      if (e.kind === "task" && e.alert)
        add(
          e,
          "任务执行失败",
          e.alert,
          e.alert.includes("额度")
            ? "检查客户端剩余额度后再试"
            : "查看客户端的任务状态和错误提示",
        );
      durations.clear();
      // 避免把跨任务及暂停期间的行为拼接成循环。
      recent = [];
      previous = undefined;
      chain = 0;
      failed.clear();
      changes.clear();

      // 接入时的文件快照可能排在回填读数中间，文件索引不代表用量中断。
      segment++;
      continue;
    }
    if (e.kind === "usage") {
      if (e.compact) compactions++;
      if (e.total != null) {
        const last = samples.at(-1);
        // DSH 有单步读数，首次上报也要计入分时统计。
        const delta =
          e.increment?.total ??
          (last && last.segment === segment && e.total >= last.total
            ? e.total - last.total
            : null);
        // 长对话会反复命中缓存。排除缓存并取得足够的本任务样本后再判断突增。
        const cached = e.increment
          ? (e.increment.cached ?? null)
          : last && last.cached != null && e.cached != null
            ? e.cached - last.cached
            : null;
        const fresh =
          delta != null && cached != null && cached >= 0 && cached <= delta
            ? delta - cached
            : null;
        const baseline = samples
          .slice(-10)
          .filter((r) => r.segment === segment && r.fresh != null)
          .map((r) => r.fresh)
          .sort((a, b) => a - b);
        samples.push({ ...e, delta, fresh, segment });
        if (
          last &&
          fresh != null &&
          fresh >= 20000 &&
          e.ts >= last.ts &&
          e.ts - last.ts <= 60 &&
          baseline.length >= 4 &&
          fresh > baseline[Math.floor(baseline.length / 2)] * 4
        )
          add(
            e,
            "用量快速增加",
            "一分钟内非缓存用量增加 " +
              fresh.toLocaleString() +
              " Token，超过近期中位数四倍",
            "检查是否读入过长文件或重复上下文",
          );
      }
      continue;
    }
    if (e.kind === "file") {
      recent = [];
      const last = changes.get(e.path);
      // 仅在两次完整且未脱敏的差异刚好互逆时提示可能回退。
      if (
        last?.diff?.length &&
        e.diff?.length &&
        !last.truncated &&
        !e.truncated &&
        e.ts >= last.ts &&
        e.ts - last.ts <= 120 &&
        ![...last.diff, ...e.diff].some((s: string) => s.includes("已隐藏"))
      ) {
        const lines = (r: Row, sign: string) =>
          JSON.stringify(
            r.diff
              .filter((s: string) => s.startsWith(sign))
              .map((s: string) => s.slice(1)),
          );
        if (
          lines(last, "+") === lines(e, "-") &&
          lines(last, "-") === lines(e, "+")
        )
          add(
            e,
            "疑似撤销修改",
            e.path + " 的两次增删内容互逆",
            "检查是否为预期回滚，文件变化不能确认操作者",
            [last.id, e.id],
          );
      }
      changes.set(e.path, e);
      continue;
    }
    if (e.kind === "tool") {
      pending.set(e.key, e);
      const name = phase(e);
      if (!previous || previous.name !== name) {
        previous = { name, id: e.id, ts: e.ts, steps: [], errors: 0 };
        phases.push(previous);
      }
      previous.steps.push(e);
      if (!e.signature || e.fileMode === "write" || name === "等待响应") {
        recent = [];
        continue;
      }
      recent = [...recent.slice(-6), e].filter((x) => e.ts - x.ts <= 120);
      const tail = recent.slice(-4);
      if (
        tail.length === 4 &&
        tail.every((x) => x.signature === e.signature) &&
        recent.at(-5)?.signature !== e.signature
      )
        add(
          e,
          name === "查阅资料" ? "重复读取" : "重复调用",
          "两分钟内连续四次参数一致，未观测到文件变化",
          "核对是否在轮询或重复获取同一份信息",
          tail.map((x) => x.id),
        );
      const six = recent.slice(-6);
      if (
        // 比较最后六步，跳过同一循环的后续滑动窗口。
        six.length === 6 &&
        recent.at(-7)?.signature !== six[1].signature &&
        six[0].signature !== six[1].signature &&
        six.every((x, i) => x.signature === six[i % 2].signature)
      )
        add(
          e,
          "疑似循环",
          "两个相同请求组合交替出现三轮，期间没有观测到文件变化",
          "查看返回状态，确认任务是否有进展",
          six.map((x) => x.id),
        );
    }
    if (e.kind !== "result") continue;
    const call = pending.get(e.key);
    if (!call) {
      orphan++;
      continue;
    }
    results.set(call.id, e);
    pending.delete(e.key);
    paired++;
    const name = call.title;
    const signature = call.signature;
    if (e.elapsed != null) {
      const times = durations.get(name) || [];
      durations.set(name, [...times.slice(-19), e.elapsed]);
      if (
        e.elapsed >= 30000 &&
        times.length >= 3 &&
        e.elapsed >
          4 * [...times].sort((a, b) => a - b)[Math.floor(times.length / 2)]
      )
        add(
          e,
          "耗时异常",
          name + " 用时超过近期同类调用中位数的四倍",
          "检查外部依赖或等待操作",
          [call.id, e.id],
        );
    }
    if (e.alert || (e.code != null && e.code !== 0)) {
      errors++;
      chain = lastFailure === name ? chain + 1 : 1;
      lastFailure = name;
      if (signature) failed.set(signature, e);
      add(
        e,
        chain >= 3 ? "同类工具连续失败 " + chain + " 次" : "工具返回异常",
        name + " · " + (e.alert || e.title),
        "核对退出码与参数，非零退出码也可能表示没有匹配结果",
        [call.id, e.id],
      );
    } else {
      chain = 0;
      if (e.code === 0 || e.title === "已完成") {
        confirmed++;
        const prior = failed.get(signature);
        if (prior && prior.ts <= call.ts) {
          recoveries.push({
            id: e.id,
            ids: [prior.id, e.id],
            title: "重试成功",
            why: name + " 相同参数重试后明确成功",
            tip: "仅表示该次调用恢复",
          });
          failed.delete(signature);
        }
      }
    }
  }
  // 按调用编号补齐并行分支的返回，保留未配对状态，不能把未知视为成功。

  // 使用已配对的返回汇总，每个请求只入表一次，未上报耗时不参与平均。
  const byTool = new Map<string, Row>();
  for (const group of phases) {
    group.steps = group.steps.map((e: Row) => ({
      ...e,
      result: results.get(e.id),
    }));
    for (const step of group.steps) {
      const name = step.title || step.tool;
      const row = byTool.get(name) ?? {
        name,
        count: 0,
        returned: 0,
        errors: 0,
        time: 0,
        timed: 0,
      };
      row.count++;
      row.latest = step.id;
      if (step.result) {
        row.returned++;
        if (
          step.result.alert ||
          (step.result.code != null && step.result.code !== 0)
        ) {
          row.errors++;
          row.lastError = step.result.id;
        }
        if (step.result.elapsed != null) {
          row.time += step.result.elapsed;
          row.timed++;
        }
      }
      byTool.set(name, row);
    }
    group.errors = group.steps.filter(
      (s: Row) =>
        s.result?.alert || (s.result?.code != null && s.result.code !== 0),
    ).length;
  }
  const elapsed = events
    .filter((e) => e.kind === "result" && e.elapsed != null)
    .sort((a, b) => b.elapsed - a.elapsed);
  // 四类线索统一汇总，卡片、筛选和证据定位共用同一份结果。
  const security = analyzeSecurity(events, scope);
  return {
    findings: classifyFindings(security.risks, issues, recoveries),
    toolStats: [...byTool.values()].sort(
      (a, b) => b.errors - a.errors || b.count - a.count,
    ),
    ...security,
    issues,
    phases,
    recoveries,
    samples,
    paired,
    errors,
    confirmed,
    orphan,
    unmatched: pending.size,
    compactions,
    elapsed,
  };
}
