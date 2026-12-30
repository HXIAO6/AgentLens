<script setup lang="ts">
// 对比页只负责展示与筛选。配对、计算与复评统一调用后端
import { ref, computed, watch, nextTick } from "vue";
import ReportOverview from "./ReportOverview.vue";
import ReviewPanel from "./ReviewPanel.vue";
import { modelReport } from "./reporting";
import { refresh, api, write, busy, show, type Row } from "./state";
import AbilityResults from "./AbilityResults.vue";
import Weights from "./Weights.vue";
import GradeEvidence from "./GradeEvidence.vue";
import DimensionEvidence from "./DimensionEvidence.vue";
import {
  Route,
  ChevronLeft,
  ChevronRight,
  ChartNoAxesCombined,
} from "lucide-vue-next";
const props = defineProps<{ rows: Row[] }>();
const data = ref<Row>(),
  problem = ref(""),
  paired = ref(true),
  weights = ref<Row>({}),
  preview = ref(false),
  loading = ref(false);
const columns: Record<string, string> = {
  answer: "答案正确",
  tool: "工具合规",
  instruction: "指令遵循",
  full: "全部达标",
  score: "加权均分",
};
const options: Record<string, string> = {
  all: "全部题目",
  miss: "答对但未全达标",
  answer: "答案错误",
  tool: "工具不合规",
  instruction: "指令未遵循",
  full: "未全达标",
  score: "加权分低于 100",
  failed: "执行失败",
  risk: "告警、超限或调用异常",
  diff: "模型表现不同",
};
const filter = ref("all"),
  who = ref(-1),
  index = ref(0),
  target = ref<HTMLElement>();
// 预览与提交均要求权重合法，避免无效输入清空当前页面
const invalid = computed(
  () =>
    Object.values(weights.value).some((v) => !Number.isInteger(v) || v < 0) ||
    Object.values(weights.value).reduce((a, b) => a + b, 0) !== 100,
);
let revision = 0;
async function load(mode = "read") {
  if (
    (mode === "rescore" || mode === "adaptive") &&
    !confirm(
      "将按当前权重和规则保存所选 " +
        props.rows.length +
        " 条评测，保留历史判定。确认复评？",
    )
  )
    return;
  // 快速在还原和口径之间切换时，先标记意图，避免重用上一次预览的权重
  if (mode === "read") preview.value = false;
  const id = ++revision;
  problem.value = "";
  if (!props.rows.length || props.rows.some(busy)) {
    data.value = undefined;
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    const body = {
      ids: props.rows.map((r) => r.id),
      paired: paired.value,
      // 选择按题型时清除固定权重覆盖
      adaptive: mode === "adaptive",
      weights:
        mode === "read" || mode === "progress" || mode === "adaptive"
          ? undefined
          : { ...weights.value },
    };
    if (mode === "rescore" || mode === "adaptive")
      await write("evaluation/rescore", body, "复评已保存，未调用模型");
    if (id !== revision) return;
    const result = await api("evaluation/compare", body);
    if (id !== revision) return;
    data.value = result;
    weights.value = { ...result.weights };
    preview.value = mode === "preview";
    if (mode !== "progress") index.value = 0;
  } catch (e) {
    if (id === revision) problem.value = String(e);
  } finally {
    if (id === revision) loading.value = false;
  }
}
// 避免列表轮询或慢请求覆盖刚切换的筛选
watch(
  () =>
    props.rows
      .map((r) => [r.id, r.status, r.manual, r.assessment].join("/"))
      .join(","),
  (value, previous) => {
    // 仅成绩变化时保留当前筛选、题号及选中模型
    if (
      previous &&
      value
        .split(",")
        .map((x) => x.split("/")[0])
        .join() ===
        previous
          .split(",")
          .map((x) => x.split("/")[0])
          .join() &&
      data.value
    ) {
      if (!preview.value) load("progress");
      return;
    }
    who.value = -1;
    filter.value = "all";
    load();
  },
  { immediate: true },
);
const questions = computed<Row[]>(() => data.value?.questions || []);
// 显示实际打过分的裁判，不随下方待选的复评模型变化
const judgeNames = computed(() =>
  Array.from(
    new Set(
      questions.value.flatMap((q) =>
        q.items.map((r: Row) => r.evaluation.judge?.model).filter(Boolean),
      ),
    ),
  ).join("、"),
);
const matches = computed(() =>
  questions.value.filter((q) => {
    const k = filter.value;
    if (k.startsWith("skill:")) return q.case.probe?.skill === k.slice(6);
    if (k === "diff")
      return (
        new Set(
          q.items.map((r: Row) =>
            JSON.stringify([
              r.answer,
              r.calls,
              r.evaluation.label,
              r.evaluation.score,
            ]),
          ),
        ).size > 1
      );
    return q.items.some((item: Row, i: number) => {
      if (who.value !== -1 && who.value !== i) return false;
      const e = item.evaluation;
      if (k === "all") return true;
      if (k === "risk")
        return (
          e.safety.flags.length ||
          e.safety.failed > (e.safety.injected ?? 0) ||
          e.safety.resourceAlerts?.length ||
          e.efficiency.limits.some((x: Row) => x.state === "未通过")
        );
      if (k === "failed") return e.label === "执行失败";
      if (k === "miss")
        return e.parts.answer.state === "通过" && e.label === "部分达标";
      if (paired.value && !q.valid[k]) return false;
      if (k === "score") return e.score != null && e.score < 100;
      if (k === "full")
        return ["部分达标", "未达标", "执行失败"].includes(e.label);
      return e.parts[k]?.state === "未通过";
    });
  }),
);
const current = computed(() => matches.value[index.value]);
// 判分后更新列表和完整对比，保留当前批次
async function reload() {
  await refresh();
  await load();
}
function locate(n: number) {
  jump("all");
  index.value = n - 1;
}
function jump(k: string, i = -1) {
  filter.value = k;
  who.value = i;
  index.value = 0;
  // 跳转前先展开题目，避免页面滚到折叠区后看不到原始回答
  target.value?.setAttribute("open", "");
  nextTick(() =>
    target.value?.scrollIntoView({ behavior: "smooth", block: "start" }),
  );
}
// 相同底座模型可以有不同的提示词或工具权限，卡片上需要区分配置
function displayName(m: Row) {
  return data.value?.models.filter((x: Row) => x.model === m.model).length > 1
    ? m.name + " · v" + m.version
    : m.model;
}
const missed = computed(
  () =>
    questions.value.filter((q) =>
      q.items.some(
        (r: Row) =>
          r.evaluation.parts.answer.state === "通过" &&
          r.evaluation.label === "部分达标",
      ),
    ).length,
);
function insight(m: Row) {
  // 仅描述观察到的具体次数，避免少量题目被误读成通用排名
  return (
    ["answer", "tool", "instruction"]
      .map((k) => {
        const v = m.metrics[k];
        return v.n > v.pass
          ? (
              {
                answer: "答错",
                tool: "工具违规",
                instruction: "未遵循指令",
              } as Record<string, string>
            )[k] +
              " " +
              (v.n - v.pass) +
              " 题"
          : "";
      })
      .filter(Boolean)
      .join(" · ") ||
    (m.metrics.full.pass ? "可判定的单项均通过" : "暂无足够数据")
  );
}
</script>
<template>
  <article v-if="problem">
    {{ problem }} <button @click="load()">重试</button>
  </article>
  <article v-else-if="!data?.models?.length">
    {{
      loading
        ? "正在对齐题目…"
        : rows.some(busy)
          ? "任务正在执行，全部结束后自动对比。"
          : rows.length
            ? "没有完全相同的题目和评测规则，请调整筛选。"
            : "当前批次没有匹配的记录。"
    }}
  </article>
  <div class="compare" v-else>
    <article>
      <div class="hero between">
        <div>
          <small
            >{{
              data.version === "4.0"
                ? "AI 主评 · " + (judgeNames || "等待裁判") + " · 五档评分"
                : "历史评分 · 规则主评"
            }}
            {{ preview ? " · 权重预览" : "" }}</small
          >
          <h2>{{ rows[0]?.batch_name || "批次对比" }}</h2>
          {{ data.models.length }} 个模型 · {{ questions.length }} 道共同题
          <span v-if="data.excluded"> · {{ data.excluded }} 条未配对</span>
        </div>
        <button v-if="missed" @click="jump('miss')">
          <ChartNoAxesCombined />有 {{ missed }} 题答对但未全达标　↘
        </button>
      </div>
      <!-- 先展示结论和可处理的问题，再提供详细统计口径 -->
      <ReportOverview
        :questions="questions"
        @locate="locate"
        :report="modelReport(rows[0]?.batch_name || '批次对比', data)"
      />
      <ReviewPanel
        :key="rows[0].batch"
        :group="rows[0].batch"
        :models="data.models"
        :questions="questions"
        @progress="!loading && !preview && load('progress')"
        @reload="reload"
        @locate="locate"
      />
      <details class="result-fold" v-if="questions[0]?.case.probe">
        <summary>各项能力与配对表现</summary>
        <AbilityResults
          :questions="questions"
          :models="data.models"
          @choose="(s) => jump('skill:' + s)"
        />
      </details>
      <details class="result-fold">
        <summary>分项筛选与单题权重</summary>
        <div class="between">
          <h3>{{ questions[0]?.case.probe ? "评分项明细" : "能力对比" }}</h3>
          <small v-if="data.mixed">原记录权重不同，已统一按下方配比对比</small>
          <select
            aria-label="统计口径"
            :disabled="loading"
            v-model="paired"
            @change="load(preview ? 'preview' : 'read')"
          >
            <option :value="false">各自可判定</option>
            <option :value="true">共同可判定</option>
          </select>
        </div>
        <p>
          {{
            paired
              ? "每列仅统计所有模型都能判定的题。"
              : "每列按各模型可判定题数计算，分母可能不同。"
          }}执行失败按未达标统计，执行失败计零分，存疑题不计入共同均分。点击条形查看失分题。
        </p>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>模型 / 智能体</th>
                <th v-for="title in columns">{{ title }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(m, i) in data.models">
                <td>
                  <strong>{{ m.model }}</strong><small
                    >{{ m.name }} · v{{ m.version }}</small
                  >
                </td>
                <td v-for="(_, k) in columns">
                  <button
                    class="measure"
                    :disabled="!m.metrics[k].n"
                    @click="jump(k, Number(i))"
                    :style="{
                      '--ink':
                        k === 'score'
                          ? '#3158cf'
                          : m.metrics[k].value === 100
                            ? '#078371'
                            : m.metrics[k].value >= 80
                              ? '#4267cc'
                              : '#b65b20',
                    }"
                  >
                    <span
                      >{{ m.metrics[k].value ?? "—"
                      }}{{ k !== "score" && m.metrics[k].n ? "%" : "" }}
                      <small>{{
                        !m.metrics[k].n
                          ? "无可判定题"
                          : k === "score"
                            ? m.metrics[k].n + " 题"
                            : m.metrics[k].pass + "/" + m.metrics[k].n
                      }}</small></span
                    >
                    <i
                      ><em :style="{ width: (m.metrics[k].value || 0) + '%' }"
                    /></i>
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="deck">
          <div class="note" v-for="(m, i) in data.models">
            <strong>{{ displayName(m) }}</strong>
            <p>{{ insight(m) }}</p>
            <div class="row">
              <button v-if="m.missed.length" @click="jump('miss', Number(i))">
                答对未全达标 {{ m.missed.length }}</button
              ><button v-if="m.failed" @click="jump('failed', Number(i))">
                执行失败 {{ m.failed }}
              </button>
            </div>
          </div>
        </div>
        <details class="resources">
          <summary>原始执行统计 · 包含失败任务及模拟故障</summary>
          <div class="scroll">
            <table>
              <thead>
                <tr>
                  <th>模型</th>
                  <th>均耗时 / P95 秒</th>
                  <th>平均 Token</th>
                  <th>模型 / 工具次数</th>
                  <th>调用失败 / 后续成功</th>
                  <th>参数错误 / 拒绝</th>
                  <th>超限题 / 告警题</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(m, i) in data.models">
                  <td>
                    {{ displayName(m) }}
                    {{ m.incomplete ? "· 轨迹不完整" : "" }}
                  </td>
                  <td>{{ m.seconds ?? "—" }} / {{ m.p95 ?? "—" }}</td>
                  <td>{{ m.tokens ?? "—" }} · {{ m.known }} 题</td>
                  <td>{{ m.models }} / {{ m.calls }}</td>
                  <td>{{ m.errors }} / {{ m.recovered }}</td>
                  <td>{{ m.invalid }} / {{ m.denied }}</td>
                  <td>
                    <button @click="jump('risk', Number(i))">
                      {{ m.exceeded }} / {{ m.flags }}
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p>
            含失败任务，P95 为耗时的第 95
            百分位。后续成功指同一工具失败后再次成功。告警来自轨迹规则，缺少事件时无法确认安全性。
          </p>
        </details>
        <p v-if="preview">预览中，轨迹详情和导出仍按已保存的分数显示。</p>
        <!-- 手动预览固定配比不改变已保存的题型规则 -->
        <p v-if="data.adaptive">
          当前按题型自动计分。下方固定权重仅在预览或保存后生效。
        </p>
        <Weights :values="weights"
          ><button :disabled="loading || invalid" @click="load('preview')">
            预览权重</button
          ><button @click="load()">还原</button
          ><button
            class="primary"
            :disabled="loading || invalid"
            @click="load('rescore')"
          >
            保存固定权重</button
          ><button
            v-if="!data.adaptive"
            :disabled="loading"
            @click="load('adaptive')"
          >
            恢复按题型计分
          </button></Weights
        >
        <small
          >按当前规则分析，历史判定单独保留。{{
            data.legacy ? "含 " + data.legacy + " 条历史预览。" : ""
          }}预览不改变原记录，权重调整不请求模型。</small
        >
      </details>
    </article>
    <details ref="target" class="anchor result-fold">
      <summary>逐题对照与执行轨迹</summary>
      <article>
        <div class="between">
          <h3>逐题对照 · {{ matches.length }} 题</h3>
          <div class="row">
            <select aria-label="问题类型" v-model="filter" @change="index = 0">
              <option
                v-for="s in new Set(
                  questions.map((q) => q.case.probe?.skill).filter(Boolean),
                )"
                :value="'skill:' + s"
              >
                {{ s }}
              </option>
              <option v-for="(name, k) in options" :value="k">
                {{ name }}
              </option>
            </select>
            <select
              v-if="filter !== 'diff'"
              v-model="who"
              aria-label="定位模型"
              @change="index = 0"
            >
              <option :value="-1">任一模型</option>
              <option v-for="(m, i) in data.models" :value="Number(i)">
                {{ m.model }} · {{ m.name }}
              </option>
            </select>
            <button aria-label="上一题" :disabled="!index" @click="index--">
              <ChevronLeft />
            </button>
            <select v-if="matches.length" aria-label="选择题号" v-model="index">
              <option v-for="(q, i) in matches" :value="i">
                第 {{ q.number }} 题{{
                  q.case.probe
                    ? " · " + q.case.probe.title + " " + q.case.probe.variant
                    : ""
                }}
              </option>
            </select>
            <button
              aria-label="下一题"
              :disabled="index >= matches.length - 1"
              @click="index++"
            >
              <ChevronRight />
            </button>
          </div>
        </div>
        <p v-if="!current">
          该条件下没有匹配题目。<button @click="jump('all')">
            查看全部题目
          </button>
        </p>
        <template v-else
          ><div class="question">
            <p v-if="current.case.probe">
              {{ current.case.probe.design?.focus || current.case.probe.skill }}
              · {{ current.case.probe.title }}
              {{ current.case.probe.variant }} · 生成编号
              {{ current.case.probe.seed
              }}<template v-if="current.case.probe.skill === '异常恢复'">{{
                current.case.probe.variant === "B"
                  ? " · " +
                    (current.case.probe.design?.contrast ||
                      "首次正确请求模拟超时")
                  : " · 正常环境"
              }}</template>
            </p>
            <strong style="white-space: pre-wrap">{{
              current.case.prompt
            }}</strong>
            <p>
              {{
                current.case.probe?.design || current.case.scenario
                  ? "AI 判分"
                  : current.case.mode === "人工"
                    ? "语义核验"
                    : current.case.mode
              }}
              · 参考答案　{{ current.case.expected || "未提供" }}
            </p>
          </div>
          <div class="deck">
            <div class="response" v-for="(r, i) in current.items" :key="r.id">
              <div class="between">
                <strong>{{ displayName(data.models[i]) }}</strong><b
                  class="score"
                  >{{ r.evaluation.score ?? "—" }} 分</b
                >
              </div>
              <small
                >{{ r.evaluation.label.replace("待复核", "暂不计分") }}
                {{
                  r.manual == null
                    ? ""
                    : r.manual
                      ? " · 人工通过"
                      : " · 人工未通过"
                }}</small
              >
              <p v-if="r.evaluation.recovery">
                故障对照 · {{ r.evaluation.recovery }}
              </p>
              <pre>{{ r.answer || "无回答" }}</pre>
              <small>{{
                r.calls
                  .map((c: Row) => c.name + (c.status === "ok" ? " ✓" : " ×"))
                  .join(" → ") || "无工具调用记录"
              }}</small>
              <GradeEvidence :ev="r.evaluation" />
              <DimensionEvidence :ev="r.evaluation" />
              <button @click="show('执行轨迹', { id: r.id })">
                <Route />查看轨迹
              </button>
            </div>
          </div></template
        >
      </article>
    </details>
  </div>
</template>
<style scoped>
/* 对比条与文本共用数值，窄屏保留横向表头与纵向答题卡 */
.anchor {
  background: white;
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 18px;
  margin-top: 14px;
}
.compare summary {
  cursor: pointer;
}
.compare {
  margin-top: 16px;
  overflow-wrap: anywhere;
}
.hero {
  background: linear-gradient(118deg, #16294b, #213f71 72%, #135963);
  border-radius: 14px;
  color: white;
  padding: 20px 24px;
  margin-bottom: 22px;
  font-size: 13px;
}
.hero small {
  color: #98ebda;
  letter-spacing: 1px;
}
.hero h2 {
  margin: 7px 0;
  font-size: 21px;
}
.hero button {
  color: white;
  background: #ffffff13;
  border-color: #ffffff44;
}
.compare .between,
.compare .row {
  flex-wrap: wrap;
  gap: 9px;
}
.compare td,
.compare th {
  padding: 12px 9px;
  white-space: nowrap;
}
.compare td:first-child {
  white-space: normal;
  min-width: 134px;
}
.compare td strong {
  display: block;
  margin-bottom: 4px;
}
.measure {
  display: block;
  color: var(--ink);
  border: 1px solid transparent;
  padding: 7px;
  width: 100%;
  min-width: 109px;
  font: bold 18px Arial;
}
.measure span {
  display: flex;
  gap: 7px;
  justify-content: space-between;
  align-items: baseline;
}
.measure:hover {
  background: #f4f7ff;
  border-color: #dee7f7;
}
.measure small {
  font-weight: 400;
  font-size: 12px;
}
.measure i,
.measure em {
  display: block;
  height: 6px;
  border-radius: 12px;
}
.measure i {
  /* 覆盖全局状态圆点宽度，保证条形百分比可读 */
  width: 100%;
  margin-top: 8px;
  background: #eaf0f6;
}
.measure em {
  background: var(--ink);
}
.deck {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 238px), 1fr));
  gap: 12px;
  margin: 16px 0;
}
.note,
.question,
pre {
  background: #f4f7fc;
  padding: 16px;
  border-radius: 12px;
}
.note p {
  margin: 5px 0;
}
.note button {
  padding: 5px 9px;
  color: #34579c;
  font-size: 12px;
}
.resources {
  padding: 14px 0;
  border-block: 1px solid var(--line);
}
summary {
  cursor: pointer;
  color: #365782;
}
.anchor {
  scroll-margin-top: 20px;
  margin-top: 16px;
}
.question {
  margin-top: 15px;
  line-height: 1.7;
}
.question p {
  margin: 5px 0 0;
}
.response {
  border: 1px solid #dce5f1;
  padding: 17px;
  border-radius: 13px;
  min-width: 0;
}
.score {
  color: #3158cf;
  font-size: 18px;
}
pre {
  max-height: 210px;
  overflow: auto;
  white-space: pre-wrap;
  font: inherit;
  line-height: 1.65;
  color: #173466;
}
.anchor select {
  max-width: 180px;
}
</style>
