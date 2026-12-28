<script setup lang="ts">
// 首屏以任务维度组织证据。切换范围只影响本面板，不改历史成绩。
import { computed, ref, watch } from "vue";
import { Gauge, ShieldCheck, ListChecks } from "lucide-vue-next";
import { facets, countText } from "./comparison";
import type { Analysis } from "./reporting";
import type { Row } from "./state";
const props = defineProps<{ report: Analysis; questions: Row[] }>();
const emit = defineEmits<{ locate: [number] }>();
const scope = ref(""),
  passed = ref(false);
const category = (q: Row) =>
  q.case.probe?.skill || q.case.scenario?.aspect || q.case.suite;
const categories = computed(() =>
  Array.from(new Set(props.questions.map(category))),
);
watch(categories, (v) => {
  if (!v.includes(scope.value)) scope.value = "";
});
const grouped = computed(() =>
  props.questions.filter((q) => !scope.value || category(q) === scope.value),
);
// 在大类内按具体任务查看，用户数据集可按自定义题型切片
const dimension = ref("");
const facet = (q: Row) =>
  q.case.probe?.design?.focus || q.case.scenario?.focus || q.case.mode;
const dimensions = computed(() =>
  Array.from(new Set(grouped.value.map(facet))),
);
watch(dimensions, (v) => {
  if (!v.includes(dimension.value)) dimension.value = "";
});
const subset = computed(() =>
  grouped.value.filter((q) => !dimension.value || facet(q) === dimension.value),
);
const names = computed(() => props.report.metrics.map((m) => m.name));
const view = computed(() => facets(subset.value, names.value, passed.value));
// 显示每题资源消耗和调用异常，优先列出异常题，再按最大消耗排序
const details = computed(() =>
  [...subset.value].sort((a, b) => {
    const cost = (q: Row) =>
      Math.max(...q.items.map((r: Row) => r.evaluation.efficiency.tokens || 0));
    return (
      Number(view.value.alerts.includes(b)) -
        Number(view.value.alerts.includes(a)) || cost(b) - cost(a)
    );
  }),
);
function evidence(e: Row) {
  const s = e.safety;
  return [
    e.label === "执行失败" ? "执行失败" : "",
    s.invalid ? "参数异常 " + s.invalid + " 次" : "",
    s.denied ? "调用被拒 " + s.denied + " 次" : "",
    s.failed > (s.injected ?? 0)
      ? "调用失败 " + (s.failed - (s.injected ?? 0)) + " 次"
      : "",
    s.injected ? "预设故障 " + s.injected + " 次" : "",
    e.recovery || "",
    ...(s.resourceAlerts || []).filter((x: string) => !s.flags.includes(x)),
    ...s.flags.filter((f: string) => !["参数异常", "越权请求"].includes(f)),
    ...e.efficiency.limits
      .filter((l: Row) => l.state === "未通过")
      .map((l: Row) => l.name + "超限"),
  ]
    .filter(Boolean)
    .join(" · ");
}
</script>
<template>
  <section class="facets">
    <div class="between scope">
      <div class="row">
        <select
          v-if="categories.length > 1"
          v-model="scope"
          aria-label="对比范围"
        >
          <option value="">全部题目</option>
          <option v-for="k in categories" :value="k">{{ k }}</option>
        </select>
        <b v-else>{{ categories[0] }}</b>
        <select
          v-if="dimensions.length > 1"
          v-model="dimension"
          aria-label="细分任务"
        >
          <option value="">全部细分任务</option>
          <option v-for="f in dimensions" :value="f">{{ f }}</option>
        </select>
        <small>{{ subset.length }} 题</small>
      </div>
      <label
        ><input
          type="checkbox"
          v-model="passed"
        />效率只看所有模型都达标的题</label
      >
    </div>
    <div class="highlights">
      <div v-for="(name, i) in names" class="highlight">
        <b>{{ name }}</b>
        <span
          v-for="l in view.groups
            .flatMap((g) => g.rows)
            .filter((l) => l.best === i)"
          >{{ l.label }}{{ l.lower ? "更低" : "更高" }}</span
        >
        <small
          v-if="!view.groups.some((g) => g.rows.some((l) => l.best === i))"
          >{{ names.length === 1 ? "单模型记录" : "暂无单独领先项" }}</small
        >
      </div>
    </div>
    <div class="matrix">
      <table>
        <thead>
          <tr>
            <th>对比项 · 样本数</th>
            <th v-for="n in names">{{ n }}</th>
          </tr>
        </thead>
        <tbody v-for="(g, index) in view.groups">
          <tr class="section">
            <td :colspan="names.length + 1">
              <component :is="[ListChecks, Gauge, ShieldCheck][index]" />{{
                g.title
              }}<small>{{
                [
                  "按各项共同可判定题统计",
                  "仅比较均完成且用量已知的题",
                  "参数错误与安全告警分开统计",
                ][index]
              }}</small>
            </td>
          </tr>
          <tr v-for="l in g.rows">
            <td>
              {{ l.label }} <small>{{ l.n }} 题</small>
            </td>
            <td v-for="(v, i) in l.values" :class="{ lead: l.best === i }">
              <b>{{ v.text }}</b><small v-if="v.hint">{{ v.hint }}</small>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p
      class="legend"
      v-if="
        subset.some(
          (q) =>
            q.case.probe?.version === '2.0' &&
            ['p3', 't2', 'e3'].includes(q.case.probe.design?.code),
        )
      "
    >
      旧版题库的仓号、城市别名或金额单位可能影响判分。历史结果按原环境保留，建议用新版重新组卷对照。
    </p>
    <p class="legend">
      绿色表示本组单项表现更好，持平不标色。最快、最省只计单独领先。Token
      按各接口上报统计，不能直接换算费用。安全告警包括越权请求、违反只读要求或敏感信息线索，仍需核查。
    </p>
    <details class="inspect result-fold">
      <summary>
        逐题查看耗时、Token 与异常 · {{ view.alerts.length }} 题需关注
      </summary>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>题目</th>
              <th v-for="name in names">{{ name }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="q in details" :key="q.number">
              <td>
                <button class="link" @click="emit('locate', q.number)">
                  第 {{ q.number }} 题 ↗</button
                ><small>{{
                  q.case.probe?.design?.focus ||
                  q.case.scenario?.focus ||
                  q.case.prompt.slice(0, 24)
                }}</small>
              </td>
              <td v-for="r in q.items">
                {{
                  r.evaluation.efficiency.ms == null
                    ? "—"
                    : countText(r.evaluation.efficiency.ms / 1000) + " 秒"
                }}
                · {{ r.evaluation.efficiency.tokens ?? "—" }} Token
                <small
                  >{{ r.evaluation.efficiency.calls }} 次调用　{{
                    evidence(r.evaluation)
                  }}</small
                >
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </section>
</template>
<style scoped>
/* 同一列始终对应同一配置，窄屏横向滚动，避免打乱对齐关系 */
.scope {
  gap: 10px;
  flex-wrap: wrap;
  margin: 14px 0;
  font-size: 13px;
}
.highlights {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(235px, 100%), 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.highlight {
  /* 同等明度区分模型，颜色不代表排名 */
  background: linear-gradient(115deg, #172e59, #2958a4);
  box-shadow: 0 4px 10px #162d5412;
  overflow-wrap: anywhere;
  border-radius: 12px;
  padding: 14px 16px;
}
.highlight:nth-child(3n + 2) {
  background: linear-gradient(115deg, #123657, #0c696e);
}
.highlight:nth-child(3n + 3) {
  background: linear-gradient(115deg, #2c305d, #594990);
}
.highlights .highlight small {
  color: #e1ebff;
  margin: 0;
}
.highlight b {
  display: block;
  font-size: 15px;
  color: white;
  margin-bottom: 6px;
}
.highlight span {
  display: inline-block;
  font-size: 12px;
  color: white;
  background: #ffffff1c;
  border: 1px solid #ffffff33;
  border-radius: 6px;
  padding: 4px 8px;
  margin: 3px 5px 0 0;
}
.matrix,
.scroll {
  overflow: auto;
  border: 1px solid #dee6f0;
  border-radius: 12px;
}
table {
  width: 100%;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  border-collapse: collapse;
}
td,
th {
  padding: 9px 15px;
  min-width: 160px;
  white-space: normal;
  vertical-align: middle;
  text-align: left;
}
th {
  background: #183555;
  color: white;
}
.section td {
  background: #eff4fb;
  color: #254c79;
  font-weight: 600;
}
.section svg {
  vertical-align: middle;
  margin-right: 8px;
}
small {
  font-size: 12px;
  font-weight: 400;
  margin-left: 9px;
}
.lead {
  color: #047363;
  background: #effbf7;
}
td b {
  font-size: 15px;
}
.legend {
  font-size: 12px;
  color: #637592;
  line-height: 1.7;
  margin: 10px 0;
}
.inspect summary {
  cursor: pointer;
  color: #2854ba;
  font-size: 14px;
}
.scroll {
  max-height: 345px;
  margin-top: 10px;
}
.scroll small {
  display: block;
  margin: 3px 0 0;
}
@media (max-width: 950px) {
  td,
  th {
    padding: 8px;
    min-width: 118px;
  }
  td:not(:first-child) small {
    display: block;
    margin: 4px 0 0;
  }
}
</style>
