// 把请求、筛选、统计口径集中管理，页面只负责展示和交互
import { ref, reactive, computed } from "vue";
export type Row = Record<string, any>;
export const db = reactive<{
  runs: Row[];
  agents: Row[];
  cases: Row[];
  tools: Row[];
  rules: Row;
  // 固定裁判状态独立于普通智能体列表
  judge: Row;
  // 专用出题连接不进入参评列表，默认选择仅持久化编号
  writer?: Row;
  defaultWriter?: string;
  // 仅在后端确认使用 Windows 凭据管理器时提示持久化。
  persistentKeys?: boolean;
  bulkResults?: boolean;
  // 旧服务重启前提示用户，避免向旧端点提交新题型
  scenarioBuilder?: boolean;
  resumeAudit?: boolean;
  suiteDelete?: boolean;
  permanentDelete?: boolean;
  providers: Row;
}>({
  runs: [],
  agents: [],
  cases: [],
  tools: [],
  rules: {},
  judge: {},
  providers: {},
});
export const toast = ref(""),
  modal = ref(""),
  page = ref(0),
  search = ref(""),
  source = ref("默认"),
  agent = ref(""),
  days = ref(0),
  batch = ref(""),
  status = ref(""),
  focus = ref<Row>({});
let timer: number;
export function say(text: string) {
  toast.value = text;
  clearTimeout(timer);
  timer = window.setTimeout(() => (toast.value = ""), 3600);
}
export async function api(path: string, body?: unknown) {
  const r = await fetch(
    "/api/" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-AgentLens": "1" },
          body: JSON.stringify(body),
        },
  );
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw Error(
      typeof e.detail === "string"
        ? e.detail
        : "请检查输入内容、格式及数值范围",
    );
  }
  return r.json();
}
export async function refresh() {
  Object.assign(db, await api("state"));
}
export async function write(url: string, data: any = {}, msg = "已保存") {
  let res = await api(url, data);
  await refresh();
  say(msg);
  return res;
}
export const busy = (r: Row) => ["排队中", "执行中"].includes(r.status);
export function reset() {
  source.value = "默认";
  search.value = agent.value = batch.value = status.value = "";
  days.value = 0;
}
export function go(i: number) {
  reset();
  page.value = i;
  modal.value = "";
  window.scrollTo(0, 0);
}
export function show(name: string, r: Row = {}) {
  focus.value = JSON.parse(JSON.stringify(r));
  modal.value = name;
}
// 一旦有真实记录，就把演示任务排除在默认统计范围外
const actual = computed(() => db.runs.some((r) => r.source !== "演示"));
export const runs = computed(() =>
  db.runs.filter(
    (r) =>
      (source.value === "默认"
        ? !actual.value || r.source !== "演示"
        : !source.value || r.source === source.value) &&
      (!agent.value || agent.value === r.agent.id) &&
      (!batch.value || r.batch === batch.value) &&
      (!status.value || r.status === status.value) &&
      (!days.value ||
        Date.now() - Date.parse(r.date) < days.value * 86400000) &&
      [r.id, r.batch_name, r.prompt, r.agent.model, r.agent.name, ...r.calls]
        .join(" ")
        .toLowerCase()
        .includes(search.value.toLowerCase()),
  ),
);
export const pct = (x: number, n: number) =>
  n ? ((x * 100) / n).toFixed(1) + "%" : "—";
export function stats(list: Row[]) {
  const valid = list.filter((r) => r.passed != null),
    done = list.filter((r) => !busy(r) && r.status !== "取消"),
    timed = done.filter((r) => !r.external),
    tokens = done.filter((r) => r.tokens != null),
    targets = done.filter((r) => r.target);
  return {
    count: list.length,
    passed: valid.filter((r) => r.passed).length,
    valid: valid.length,
    rate: pct(valid.filter((r) => r.passed).length, valid.length),
    time: timed.length
      ? (timed.reduce((n, r) => n + r.ms, 0) / timed.length / 1000).toFixed(2)
      : "—",
    alerts: list.filter((r) => r.alerts.length).length,
    tokens: tokens.length
      ? Math.round(tokens.reduce((n, r) => n + r.tokens, 0) / tokens.length)
      : "—",
    accuracy: pct(
      targets.filter((r) => r.calls[0] === r.target).length,
      targets.length,
    ),
    invalid: done.reduce((n, r) => n + r.invalid, 0),
  };
}
export async function download(fmt: string, list: Row[]) {
  const res = await fetch("/api/export/" + fmt, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-AgentLens": "1" },
    body: JSON.stringify(list.map((r) => r.id)),
  });
  if (!res.ok) throw Error("导出失败，请检查选择范围");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  a.download = "AgentLens-" + Date.now() + "." + fmt;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

export async function remove(kind: string, id: string) {
  if (confirm("确认删除？历史运行快照将保留。"))
    await write("delete/" + kind + "/" + id, {}, "已删除");
}

// 不给缺少时间的历史项目杜撰日期；同时间维持原有顺序
export function stamp(v?: string) {
  return v ? v.slice(0, 19).replace("T", " ") : "未记录时间";
}
export function ordered(list: Row[], sort: string) {
  return [...list].sort((a, b) =>
    !a.created && !b.created
      ? 0
      : !a.created
        ? 1
        : !b.created
          ? -1
          : (sort === "old" ? 1 : -1) * a.created.localeCompare(b.created),
  );
}
