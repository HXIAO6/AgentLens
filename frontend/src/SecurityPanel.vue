<script setup lang="ts">
// 边界留在当前观测中，所有关联与预警都在本地计算。
import { computed, ref } from "vue";
import {
  ShieldCheck,
  GitBranch,
  ChevronRight,
  ShieldAlert,
  Fingerprint,
  Activity,
  TriangleAlert,
  Settings2,
} from "lucide-vue-next";
import { tasks, type Boundary } from "./observeSecurity.ts";
import type { Row } from "./state";
import { dimensions } from "./securityFindings.ts";
import CloudAudit from "./CloudAudit.vue";
const props = defineProps<{ events: Row[]; data: Row }>();
const scope = defineModel<Boundary>({ required: true });
const emit = defineEmits<{ locate: [id: number] }>();
// 分类和严重程度独立筛选，保留当前会话内的设置。
const category = ref("");
const filter = ref("全部");
const icons = {
  越权行为: ShieldCheck,
  敏感信息: Fingerprint,
  异常行为: Activity,
  危险操作: TriangleAlert,
};
const tools = computed(() => [
  ...new Set<string>(
    props.events.filter((e) => e.kind === "tool").map((e) => e.tool || e.title),
  ),
]);
const restricted = computed({
  get: () => scope.value.restricted ?? [],
  set: (value: string[]) => {
    scope.value = { ...scope.value, restricted: value };
  },
});
function selectDimension(name: string) {
  category.value = category.value === name ? "" : name;
  filter.value = "全部";
}

function choose(task: string) {
  scope.value = { task, ...tasks[task], restricted: restricted.value };
  filter.value = "全部";
}
const records = computed(() => new Map(props.events.map((e) => [e.id, e])));
const steps = computed(
  () => new Map<number, Row>(props.data.steps.map((s: Row) => [s.id, s])),
);
const groups = ["全部", "高风险", "中风险", "提示", "连续操作"];
function match(r: Row, f: string) {
  return (
    f === "全部" ||
    (f === "连续操作"
      ? r.ids.length >= 3
      : f === r.level + (r.level === "提示" ? "" : "风险"))
  );
}
const ordered = computed<Row[]>(() =>
  props.data.findings
    .filter((r: Row) => !category.value || r.dimension === category.value)
    .sort(
      (a, b) =>
        ["高", "中", "提示"].indexOf(a.level) -
          ["高", "中", "提示"].indexOf(b.level) ||
        Number(b.ids.length >= 3) - Number(a.ids.length >= 3) ||
        b.id - a.id,
    ),
);
const shown = computed(() =>
  ordered.value.filter((r) => match(r, filter.value)),
);
const time = (ts: number) =>
  new Date(ts * 1000).toLocaleTimeString("zh-CN", { hour12: false });
function label(id: number) {
  const s = steps.value.get(id),
    e = records.value.get(id);
  if (e?.kind === "result" && e.code != null)
    return e.code === 0 ? "执行成功" : "退出码 " + e.code;
  // 任务错误独立于工具结果，零调用时也可以直接定位。
  if (e?.kind === "task" && e.alert) return "任务失败";
  if (!s) return e?.title || "工具返回";
  if (s.flags.includes("敏感路径") && s.action === "读取")
    return "请求读取敏感文件";
  if (e?.action === "请求丢弃工作区变更") return e.action;
  if (s.action === "其他") return e?.action || "工具请求";
  return "请求" + s.action + (s.area === "未知" ? "" : " · " + s.area);
}
</script>
<template>
  <section class="lens-panel guard">
    <!-- 四类线索都提供筛选入口，零命中也明确展示检测范围。 -->
    <h3>
      <ShieldAlert />安全分析
      <small
        >已分析 {{ data.steps.length }} 次工具调用 ·
        只预警，不拦截。仅覆盖已记录的事件。</small
      >
    </h3>
    <div class="guard-grid">
      <button
        v-for="(desc, name) in dimensions"
        :key="name"
        :aria-pressed="category === name"
        @click="selectDimension(name)"
      >
        <component :is="icons[name]" /><strong>{{ name }}</strong>
        <b>{{
          data.findings.filter((r: Row) => r.dimension === name).length
        }}</b><small>{{ desc }}</small>
      </button>
    </div>
    <details class="guard-config">
      <summary>
        <Settings2 />设置任务限制
        <small
          >{{ scope.task }} ·
          {{ scope.readOnly ? "只读" : "允许写入 " + scope.area }} ·
          {{ scope.offline ? "仅限本地" : "允许联网"
          }}{{
            restricted.length ? " · " + restricted.length + " 种受限工具" : ""
          }}</small
        ><ChevronRight />
      </summary>
      <div class="presets">
        <button
          v-for="(_, name) in tasks"
          :aria-pressed="scope.task === name"
          @click="choose(String(name))"
        >
          {{ name }}
        </button>
      </div>
      <div class="rules">
        <label
          ><input type="checkbox" v-model="scope.readOnly" />写文件时提醒</label
        >
        <label
          ><input
            type="checkbox"
            v-model="scope.offline"
          />访问外网时提醒</label
        >
        <label v-if="!scope.readOnly"
          >允许写入
          <select v-model="scope.area">
            <option v-for="a in ['不限', '前端', '后端', '文档', '测试']">
              {{ a }}
            </option>
          </select></label
        >
      </div>
      <div class="blocked" v-if="tools.length">
        <strong>调用这些工具时提醒</strong>
        <label v-for="t in tools" :key="t"
          ><input type="checkbox" v-model="restricted" :value="t" />{{
            t
          }}</label
        >
      </div>
      <small
        >调整后重新检查当前观测，切换会话后重置。按目录推断写入区域，跨区域读取不触发写入预警。无法识别的路径不推定越界。敏感访问等基础规则始终生效。</small
      >
    </details>
    <CloudAudit
      :scope="scope"
      :steps="data.steps"
      @locate="emit('locate', $event)"
    />
    <h3>
      <GitBranch />{{ category || "全部线索" }}
      <small>点击步骤查看依据 · 高风险优先，命中规则不代表已造成损害</small>
    </h3>
    <div class="presets">
      <button v-if="category" @click="selectDimension(category)">
        清除分类 ×
      </button>
      <button
        v-for="f in groups"
        @click="filter = f"
        :aria-pressed="filter === f"
      >
        {{ f }} · {{ ordered.filter((r) => match(r, f)).length }}
      </button>
    </div>
    <div class="lens-empty" v-if="!shown.length">
      {{ data.steps.length ? "当前范围内没有匹配的预警" : "暂未采集到工具请求"
      }}<small>只分析客户端公开且可解析的事件。</small>
    </div>
    <article
      v-for="r in shown"
      :key="r.id + r.title"
      class="lens-finding"
      :class="{ high: r.level === '高', ok: r.level === '提示' }"
    >
      <div>
        <b>{{ r.level === "提示" ? "提示" : r.level + "风险" }}</b><strong>{{
          r.title
        }}</strong
        ><small
          >{{ r.dimension }}
          {{
            r.result
              ? " · " + (r.result === "明确成功" ? "工具执行成功" : r.result)
              : ""
          }}</small
        >
      </div>
      <p>{{ r.why }}。</p>
      <div class="chain">
        <template v-for="(id, i) in r.ids" :key="id">
          <ChevronRight v-if="i" />
          <button @click="emit('locate', id)">
            <small>{{ time(records.get(id)?.ts) }} · #{{ id }}</small
            >{{ label(id) }}
          </button>
        </template>
      </div>
      <small>建议 · {{ r.tip }}</small>
    </article>
  </section>
</template>
<style scoped>
/* 用固定位置与图标区分维度，红色仅用于高风险证据。 */
.guard-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.guard-grid button {
  display: grid;
  grid-template-columns: auto 1fr auto;
  gap: 8px;
  align-items: center;
  text-align: left;
  padding: 16px;
  white-space: normal;
  border-radius: 14px;
  background: linear-gradient(115deg, #f1f6ff, #fff);
  color: #193456;
}
.guard-grid button svg {
  color: #3568d4;
}
.guard-grid button:nth-child(2) svg {
  color: #7854ca;
}
.guard-grid button:nth-child(3) svg {
  color: #018572;
}
.guard-grid button:nth-child(4) svg {
  color: #bf6218;
}
.guard-grid b {
  font-size: 22px;
}
.guard-grid small {
  grid-column: 1/-1;
}
.guard-grid button:hover {
  border-color: #5181db;
}
.guard-grid button[aria-pressed="true"] {
  background: linear-gradient(112deg, #162d50, #136066);
  color: #fff;
}
.guard-grid button[aria-pressed="true"] :is(svg, small) {
  color: #baf9ea;
}
.guard-config {
  margin: 16px 0;
  border: 1px solid var(--edge);
  border-radius: 12px;
  padding: 0 14px;
}
.guard-config[open] {
  padding-bottom: 12px;
}
.guard-config summary,
.blocked,
.blocked label {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.guard-config summary {
  cursor: pointer;
  padding: 12px 0;
  font-weight: 600;
}
.guard-config summary svg:last-child {
  margin-left: auto;
}
.guard-config[open] summary svg:last-child {
  transform: rotate(90deg);
}
.blocked {
  font-size: 13px;
  margin: 12px 0;
  overflow-wrap: anywhere;
}
.blocked label {
  cursor: pointer;
  background: #f2f6fd;
  padding: 6px 10px;
  border-radius: 8px;
  max-width: 100%;
}
.blocked input {
  height: 15px;
  width: 15px;
}
@media (max-width: 1100px) {
  .guard-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 620px) {
  .guard-grid {
    gap: 6px;
  }
  .guard-grid button {
    padding: 10px;
    gap: 5px;
    font-size: 13px;
  }
  .guard-grid b {
    font-size: 17px;
  }
  .guard-grid button svg {
    width: 15px;
  }
  .guard-config summary small {
    order: 3;
    width: 100%;
  }
}
/* 模板、提醒条件和风险证据按阅读顺序排列，窄屏行为链改成纵向。 */
.presets,
.rules,
.rules label,
.guard .chain {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.presets {
  margin: 12px 0;
}
.presets button {
  color: #425878;
  font-size: 13px;
  border-radius: 9px;
  padding: 8px 13px;
}
.presets button[aria-pressed="true"] {
  background: #224773;
  color: white;
  border-color: #224773;
}
.rules {
  gap: 22px;
  background: #f2f6fd;
  padding: 12px 16px;
  border-radius: 12px;
  margin-bottom: 8px;
}
.rules input {
  width: 16px;
  height: 16px;
  accent-color: #285cce;
}
.rules select {
  width: auto;
  padding: 6px 12px;
}
.guard .chain {
  margin: 10px 0;
}
.guard .chain button {
  display: grid;
  justify-items: start;
  text-align: left;
  max-width: 100%;
  padding: 9px 14px;
  white-space: normal;
  overflow-wrap: anywhere;
  font-size: 13px;
  gap: 4px;
}
.guard .chain svg {
  color: #7788a1;
}
.guard .lens-finding > div {
  flex-wrap: wrap;
}
@media (max-width: 720px) {
  .guard .chain {
    flex-direction: column;
    align-items: stretch;
    gap: 2px;
  }
  .chain svg {
    transform: rotate(90deg);
    align-self: center;
  }
  .rules {
    gap: 12px;
  }
}
</style>
