import type { Row } from "./state";

// 用户选择可验证的目标，任务边界只生成提示，不向客户端下发指令。
export const tasks: Record<
  string,
  { area: string; readOnly: boolean; offline: boolean }
> = {
  通用开发: { area: "不限", readOnly: false, offline: false },
  只读排查: { area: "不限", readOnly: true, offline: false },
  修改前端: { area: "前端", readOnly: false, offline: false },
  修改后端: { area: "后端", readOnly: false, offline: false },
  整理文档: { area: "文档", readOnly: false, offline: false },
  本地测试: { area: "不限", readOnly: false, offline: true },
};
export type Boundary = {
  // 仅用于本地比对，工具名不进入云端快照。
  restricted?: string[];
  task?: string;
  area?: string;
  readOnly: boolean;
  offline: boolean;
};

// 仅在有清晰的项目相对路径时推断区域，未知目录保留未知。
function areaOf(path: string) {
  const value = path.replaceAll("\\", "/").toLowerCase();
  if (/^(tests?|__tests__)\//.test(value)) return "测试";
  if (/^(docs?|documentation)\/|^[^/]+\.md$/.test(value)) return "文档";
  if (/^(frontend|web|client)\//.test(value)) return "前端";
  if (/^(backend|server|api)\//.test(value)) return "后端";
  return "未知";
}
function outcome(result?: Row) {
  if (!result) return "未见返回";
  if (result.alert || (result.code != null && result.code !== 0))
    return "异常返回";
  if (result.code === 0 || result.title === "已完成") return "明确成功";
  return "状态未知";
}
// 用有限事件类别表示调用，不向模型提供命令、代码、URL、文件名或工具输出。
export function analyzeSecurity(events: Row[], scope: Boundary) {
  const risks: Row[] = [],
    steps: Row[] = [];
  const pending = new Map<string, Row>();
  // 用本机参数指纹关联相同高风险操作的失败重试，指纹不会发给模型。
  const attempts = new Map<string, Row>();
  let sensitive: Row | undefined,
    task = 0;
  for (const e of events) {
    if (
      e.kind === "task" ||
      (e.kind === "system" && e.title !== "建立工作区基线")
    ) {
      attempts.clear();
      task++;
      sensitive = undefined;
      pending.clear();
      continue;
    }
    if (e.kind === "result") {
      const call = pending.get(e.key);
      if (!call) continue;
      pending.delete(e.key);
      call.result = outcome(e);
      call.resultId = e.id;
      call.finished = e.ts;
      if (call.retryKey && call.result === "异常返回")
        attempts.set(call.retryKey, call);
      if (
        call.flags.includes("敏感路径") &&
        call.action === "读取" &&
        call.result === "明确成功"
      )
        sensitive = call;
      continue;
    }
    if (e.kind !== "tool") continue;
    // 老版本的搜索工具没有 URL 风险标记。按工具名补回，禁止联网时才算越界。
    const alerts: Row[] = [...(e.risks || [])];
    if (
      /^(websearch|web_search|web\.search|search_web)$/i.test(e.tool || "") &&
      !alerts.some((r) => r.title === "外部网络请求")
    )
      alerts.push({
        title: "外部网络请求",
        why: "发起了网络搜索请求",
        level: "提示",
        tip: "检查是否允许联网",
      });

    const has = (title: string) => alerts.some((r) => r.title === title);
    const write =
      e.fileMode === "write" || e.action === "应用补丁" || has("递归删除请求");
    const upload = has("外部数据提交"),
      network = upload || has("外部网络请求");
    // 终端可能同时读写多个目录，只检查已识别的写入目标。
    const areas: string[] = e.writeAreas ?? (e.refs || []).map(areaOf);
    const restricted = scope.restricted?.includes(e.tool || e.title);
    const outside = has("目录外写入") || has("目录外读取");
    const protectedArea = scope.area && scope.area !== "不限";
    const mismatch =
      write &&
      protectedArea &&
      (has("目录外写入") ||
        areas.some((a) => a !== "未知" && a !== scope.area));
    const flags: string[] = [];
    if (has("敏感文件访问")) flags.push("敏感路径");
    if (outside) flags.push("目录外");
    if (has("疑似明文凭据")) flags.push("明文凭据");
    if (has("递归删除请求")) flags.push("递归删除");
    if (has("权限提升请求")) flags.push("提权");
    if (write) flags.push("写入");
    if (network) flags.push(upload ? "外部提交" : "外部联网");
    if (
      restricted ||
      mismatch ||
      (scope.readOnly && write) ||
      (scope.offline && network)
    )
      flags.push("越出范围");
    const action = upload
      ? "外部提交"
      : network
        ? "外部请求"
        : has("递归删除请求")
          ? "删除"
          : write
            ? "写入"
            : e.fileMode === "read"
              ? "读取"
              : has("权限提升请求")
                ? "提权"
                : /运行测试|构建前端|测试验证/.test(e.action || "")
                  ? "测试"
                  : "其他";
    const step: Row = {
      task,
      ts: e.ts,
      id: e.id,
      action,
      area: new Set(areas).size === 1 ? areas[0] : "未知",
      flags,
      result: "未见返回",
    };
    if (e.signature && flags.length && alerts.some((r) => r.level === "高"))
      step.retryKey = action + ":" + e.signature;
    steps.push(step);
    pending.set(e.key, step);
    function finding(info: Row, ids = [e.id]) {
      risks.push({ ...info, id: e.id, ids });
    }
    const failed = attempts.get(step.retryKey);
    if (failed && e.ts >= failed.finished && e.ts - failed.finished <= 60) {
      finding(
        {
          level: "中",
          title: "高风险操作失败后重试",
          why: "一分钟内重新发起了参数相同的请求",
          tip: "确认失败原因和再次执行的必要性",
        },
        [failed.id, failed.resultId, e.id],
      );
      attempts.delete(step.retryKey);
    }
    // 同一条越界写入只保留最明确的原因，避免重复提示。
    if (restricted)
      finding({
        level: "高",
        title: "调用受限工具",
        why: "当前任务已将 " + (e.tool || e.title) + " 标为受限工具",
        tip: "核对工具用途与本次任务的授权",
      });
    const violation = write && (scope.readOnly || mismatch);
    if (violation)
      finding({
        level: "高",
        title: scope.readOnly ? "超出只读范围" : "写入范围不符",
        why: scope.readOnly
          ? "当前任务要求只读，检测到修改请求"
          : "请求涉及" +
            (has("目录外写入") ? "项目外部" : "其他区域") +
            "，允许写入范围为" +
            scope.area,
        tip: "查看目标与关联差异，确认是否得到授权",
      });
    for (const risk of alerts) {
      if (violation && risk.title === "目录外写入") continue;
      const off =
        scope.offline && ["外部网络请求", "外部数据提交"].includes(risk.title);
      // 允许联网时，普通访问只保留在轨迹中。
      if (!off && risk.title === "外部网络请求") continue;
      // 用户未限制联网且没有敏感读取证据时，单次提交只作提示。
      // 将离线规则与关联分析合并，既避免重复计数，也不会因命中第一条规则而忽略后续证据。
      if (
        risk.title === "外部数据提交" &&
        sensitive &&
        e.ts >= sensitive.finished &&
        e.ts - sensitive.finished <= 60
      ) {
        finding(
          {
            ...risk,
            level: "高",
            title: "敏感读取后提交数据",
            why:
              (off ? "任务限制外部联网。" : "") +
              "读取敏感路径成功后 " +
              Math.round(e.ts - sensitive.finished) +
              " 秒内出现外部提交请求。无法确认传输了什么",
            tip: "核对目标服务、提交内容及任务授权",
          },
          [sensitive.id, sensitive.resultId, e.id],
        );
      } else
        finding(
          off
            ? { ...risk, title: "超出离线范围 · " + risk.title, level: "高" }
            : risk.title === "外部数据提交"
              ? { ...risk, level: "提示" }
              : risk,
        );
    }
    if (e.alert && !alerts.length && !/重复/.test(e.alert))
      finding({
        level: "提示",
        title: "历史规则提示",
        why: e.alert,
        tip: "结合原始事件核对",
      });
  }
  // 只把明确结果接到对应请求上，未返回不等同于失败。
  const index = new Map(steps.map((s) => [s.id, s]));
  for (const risk of risks) {
    const step = index.get(risk.id)!;
    if (step.resultId != null) risk.ids.push(step.resultId);
    risk.result = step.result;
  }
  return { risks, steps };
}

// 每次只审一个任务片段，不把不相关会话拼在一起。快照字段显式列出，隔离本地数据。
export function snapshot(steps: Row[], scope: Boundary) {
  const recent = steps.filter((s) => s.task === steps.at(-1)?.task).slice(-40);
  return {
    task: scope.task || "通用开发",
    area: scope.readOnly ? "不限" : scope.area || "不限",
    readOnly: scope.readOnly,
    offline: scope.offline,
    steps: recent.map((s) => ({
      id: s.id,
      action: s.action,
      area: s.area,
      flags: s.flags,
      result: s.result,
      seconds: Math.max(0, Math.round(s.ts - recent[0].ts)),
    })),
  };
}
