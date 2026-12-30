<script setup lang="ts">
// 只管理对比任务和只读监听，用户自己在客户端发送任务。
import { computed, ref, onMounted, onUnmounted } from "vue";
import {
  Radio,
  History,
  Copy,
  ChevronRight,
  Plus,
  Activity,
  Check,
  GitCompare,
  ArrowUpRight,
} from "lucide-vue-next";
import { api, batch, go, say, type Row } from "./state";
import { compareBehavior } from "./behavior";
import Strategy from "./Strategy.vue";
import LegacyBench from "./LegacyBench.vue";
const props = defineProps<{ resultId?: string }>();
const config = ref<Row>(),
  run = ref<Row>(),
  failure = ref(""),
  busy = ref(false);
const historical = ref(false),
  name = ref(""),
  goal = ref(""),
  selected = ref<string[]>([]),
  confirmed = ref(false),
  readonly = ref(false),
  offline = ref(false),
  query = ref("");
const historyList = computed(
  () =>
    config.value?.history.filter((r: Row) =>
      [r.providerName, r.label]
        .join(" ")
        .toLowerCase()
        .includes(query.value.toLowerCase()),
    ) || [],
);
const jobs = computed(() =>
  run.value?.passive
    ? run.value.jobs.map((j: Row) => compareBehavior(run.value!, j))
    : [],
);
const ready = computed(
  () =>
    goal.value.trim() &&
    selected.value.length >= 2 &&
    (historical.value || confirmed.value),
);
const view = ref("执行路径");
const stamp = (t: number) =>
  new Date(t * 1000).toLocaleString("zh-CN", { hour12: false });
const link = (j: Row) =>
  "?observation=" +
  j.observation +
  "#" +
  (j.status === "执行中" ? "observe" : "history");
let timer = 0,
  rev = 0;
async function open(id: string) {
  const token = ++rev;
  clearTimeout(timer);
  try {
    const data = await api("bench/" + id);
    if (token !== rev) return;
    // 完成后进入已有的结果路由，刷新或分享链接时能重新打开同一份报告。
    if (!props.resultId && data.status !== "运行中") {
      go(6);
      batch.value = "task-" + id;
      return;
    }
    run.value = data;
    failure.value = "";
    if (data.status === "运行中")
      timer = window.setTimeout(() => open(id), 1800);
  } catch (e) {
    if (token === rev) {
      failure.value = String(e);
      if (run.value?.status === "运行中")
        timer = window.setTimeout(() => open(id), 4000);
    }
  }
}
async function init() {
  try {
    if (props.resultId) return await open(props.resultId);
    const data = await api("bench");
    if (!data.passive) throw Error("请先重启本地服务，启用被动观测。");
    config.value = data;
    if (data.active) await open(data.active);
  } catch (e) {
    failure.value = String(e);
  }
}
async function create() {
  if (!ready.value || busy.value) return;
  busy.value = true;
  const started = rev;
  try {
    const id = await api("bench", {
      name: name.value,
      goal: goal.value,
      readonly: readonly.value,
      offline: offline.value,
      confirmed: confirmed.value,
      [historical.value ? "history" : "targets"]: selected.value,
    });
    // 用户等待时若已离开页面，不再抢回导航。
    if (started === rev) await open(id);
  } catch (e) {
    say(String(e));
  } finally {
    busy.value = false;
  }
}
async function stop() {
  if (!confirm("结束本次监听并保留已有记录？智能体仍将继续运行。")) return;
  const id = run.value!.id;
  try {
    await api("bench/" + id + "/stop", {});
  } catch (e) {
    say(String(e));
  }
  await open(id);
}
async function copy() {
  try {
    await navigator.clipboard.writeText(run.value!.prompt);
    say("已复制，分别粘贴到所选智能体并发送。");
  } catch {
    say("复制失败，请手动选中下方完整任务。");
  }
}
onMounted(init);
onUnmounted(() => {
  rev++;
  clearTimeout(timer);
});
</script>
<template>
  <div class="behavior">
    <p v-if="failure" role="alert">{{ failure }}</p>
    <LegacyBench v-if="run && !run.passive" :run="run" />
    <template v-else-if="run">
      <section class="hero">
        <div>
          <small
            >智能体行为评估 ·
            {{
              run.status === "运行中"
                ? "正在监听"
                : run.status === "完成"
                  ? "记录已收齐"
                  : run.status
            }}</small
          >
          <h2>{{ run.name }}</h2>
        </div>
        <button v-if="run.status === '运行中'" @click="stop">结束观测</button>
        <button v-else @click="go(14)"><Plus />新建对比</button>
      </section>
      <section
        class="sheet instructions"
        v-if="run.prompt && run.status === '运行中'"
      >
        <div class="line">
          <b>复制一次，分别在所选客户端发送</b
          ><button class="primary" @click="copy"><Copy />复制完整任务</button>
        </div>
        <pre>{{ run.prompt }}</pre>
        <small
          >请保留首行标记，保持任务一致。每个客户端匹配一次，至本轮结束或
          {{ stamp(run.expires) }}
          自动停止。建议使用相同的独立工作区副本。</small
        >
      </section>
      <details class="sheet" v-else>
        <summary>查看任务与限制</summary>
        <pre>{{ run.prompt || run.goal }}</pre>
      </details>
      <!-- 结束后切换到结论卡，采集过程中保留各方实时状态。 -->
      <Strategy
        v-if="run.status !== '运行中' && jobs.some((j: Row) => j.recorded)"
        :key="run.id"
        :jobs="jobs"
        :run="run"
      >
        <template #link="{ job }"
          ><a
            v-if="job.observation && job.events"
            :href="link(job)"
            target="_blank"
            rel="noopener"
            >完整轨迹<ArrowUpRight /></a
        ></template>
      </Strategy>
      <div v-else class="people">
        <section v-for="j in jobs" :key="j.id">
          <b><Activity />{{ j.name }}</b>
          <strong>{{
            j.error
              ? "需检查"
              : j.status === "等待"
                ? "等待你发送任务"
                : j.status === "完成"
                  ? "已收录"
                  : j.status === "执行中"
                    ? "观测中"
                    : j.status
          }}</strong>
          <small v-if="!run.prompt">{{ j.title }}</small>
          <!-- 关键差异先于明细展示，避免所有异常都藏在折叠区。 -->
          <div v-if="j.recorded" class="facts">
            <span>{{ j.calls.length }} 次调用</span>
            <span>{{ j.report.errors }} 次异常返回</span>
            <span :class="{ risk: j.report.findings.length }"
              >{{ j.report.findings.length }} 条线索</span
            >
          </div>
          <small v-if="j.recorded">{{
            j.report.findings[0]?.title ||
            (j.calls.length
              ? "未发现匹配的异常或风险"
              : "没有工具记录，无法判断操作表现")
          }}</small>
          <p v-if="j.error">{{ j.error }}</p>
          <a
            v-if="j.observation && j.events"
            :href="link(j)"
            target="_blank"
            rel="noopener"
            >查看完整轨迹<ArrowUpRight
          /></a>
        </section>
      </div>
      <section class="sheet" v-if="jobs.some((j: Row) => j.recorded)">
        <h3>指标明细</h3>
        <small
          >只读 {{ run.readonly ? "已开启" : "未设置" }} · 离线
          {{ run.offline ? "已开启" : "未设置" }} ·
          按已记录的行为分析，任务是否达标需结合实际产物。{{
            run.prompt ? "" : "手选记录按整段统计，请确认任务范围一致。"
          }}</small
        >
        <div class="matrix">
          <table>
            <thead>
              <tr>
                <th>对比项</th>
                <th v-for="(j, i) in jobs">
                  {{ Number(i) + 1 }} · {{ j.name }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="([label], i) in jobs[0].measures">
                <th>{{ label }}</th>
                <td
                  v-for="j in jobs"
                  :class="{
                    warn: j.recorded && Number(i) >= 8 && j.measures[i][1] > 0,
                  }"
                >
                  {{ j.recorded ? j.measures[i][1] : "—" }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <small
          >—
          表示没有足够数据。累计读数只计算可验证的差值。工具粒度、缓存和计费口径可能不同，不按用时或调用量排名。</small
        >
        <div class="toggle">
          <button
            v-for="k in ['执行路径', '异常与风险']"
            :aria-pressed="view === k"
            @click="view = k"
          >
            {{ k }}
          </button>
        </div>
        <div class="paths">
          <div v-for="(j, i) in jobs" :key="j.id">
            <b>{{ Number(i) + 1 }} · {{ j.name }}</b>
            <template v-if="view === '执行路径'">
              <p v-if="!j.calls.length">暂无工具调用</p>
              <details v-for="(phase, k) in j.report.phases" :key="phase.id">
                <summary>
                  {{ Number(k) + 1 }}　{{ phase.name }} ·
                  {{ phase.steps.length }} 次
                </summary>
                <p v-for="step in phase.steps">
                  #{{ step.id }} {{ step.action || step.title }} ·
                  {{ step.result?.title || "未见返回" }}
                </p>
              </details>
            </template>
            <template v-else>
              <p v-if="!j.report.findings.length">
                {{ j.recorded ? "未发现匹配的线索" : "暂无记录" }}
              </p>
              <details v-for="r in j.report.findings">
                <summary>{{ r.title }}</summary>
                <p>{{ r.why }}。{{ r.tip }} · #{{ r.ids.join("、#") }}</p>
              </details>
            </template>
          </div>
        </div>
      </section>
    </template>
    <template v-else-if="config">
      <section class="hero">
        <div>
          <small>同一份任务，比较不同的执行方式</small>
          <h2>你发送任务，AgentLens 自动观测</h2>
        </div>
        <button @click="go(6)">评测结果<ChevronRight /></button>
      </section>
      <div class="modes">
        <button
          v-for="(title, i) in ['自动关联新任务', '对比历史会话']"
          :aria-pressed="historical === !!i"
          @click="
            historical = !!i;
            selected = [];
            confirmed = false;
          "
        >
          <component :is="i ? History : Radio" /><span
            ><b>{{ title }}</b
            ><small>{{
              i ? "直接选择已有观测，无需重跑" : "写下任务，复制给各个智能体"
            }}</small></span
          ><Check v-if="historical === !!i" />
        </button>
      </div>
      <section class="sheet">
        <h3>1　{{ historical ? "说明共同任务" : "写下共同任务" }}</h3>
        <input
          v-model="name"
          maxlength="60"
          aria-label="对比名称"
          placeholder="对比名称（可选）"
        />
        <textarea
          v-model="goal"
          maxlength="4000"
          aria-label="任务要求"
          placeholder="例如，检查当前项目的登录流程，列出问题、涉及文件和验证方法。请勿填写密钥。"
        ></textarea>
        <div class="rules">
          <label
            ><input type="checkbox" v-model="readonly" />只读，不改文件</label
          ><label
            ><input type="checkbox" v-model="offline" />仅限本地，不联网</label
          ><small>用于提示越界操作，不会拦截</small>
        </div>
      </section>
      <section class="sheet">
        <h3>
          2　{{ historical ? "选取已结束的观测" : "选择本机智能体" }} · 已选
          {{ selected.length }}
        </h3>
        <template v-if="historical">
          <input
            v-model="query"
            placeholder="搜索智能体或会话"
            aria-label="搜索会话"
          />
          <div class="history">
            <label v-for="r in historyList"
              ><input
                type="checkbox"
                v-model="selected"
                :value="r.id"
                :disabled="selected.length >= 6 && !selected.includes(r.id)"
              />{{ r.providerName }} · {{ r.label
              }}<small>{{ stamp(r.started) }}</small></label
            >
            <p v-if="!historyList.length">
              未找到可选记录，请先在实时观测中采集任务。
            </p>
          </div>
        </template>
        <template v-else>
          <div class="modes agents">
            <label
              v-for="t in config.targets"
              :class="{ chosen: selected.includes(t.id), off: !t.enabled }"
            >
              <input
                type="checkbox"
                v-model="selected"
                :disabled="!t.enabled"
                :value="t.id"
              /><span
                ><b>{{ t.name }}</b
                ><small>{{
                  t.enabled ? "已发现本机日志目录" : "未检测到可读来源"
                }}</small></span
              >
            </label>
          </div>
          <label
            ><input
              v-model="confirmed"
              type="checkbox"
            />允许在一小时内检查所选客户端新增的用户消息，仅记录匹配任务的工具事件和用量。不控制桌面，不保存其他对话。</label
          >
        </template>
        <div class="line footer">
          <small>{{
            historical
              ? "选择 2 至 6 份记录"
              : "请至少选择两个智能体，开启后复制任务到各客户端"
          }}</small>
          <button class="primary" :disabled="busy || !ready" @click="create">
            <GitCompare />{{ historical ? "生成对比" : "开启自动观测" }}
          </button>
        </div>
      </section>
    </template>
  </div>
</template>
<style scoped>
/* 与观测台保持一致，宽表只在卡片内滚动。 */
.behavior {
  display: grid;
  gap: 14px;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  color: #1b3454;
}
.hero,
.line,
.rules,
.toggle,
.people b,
label,
a,
.modes button {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.hero,
.line {
  justify-content: space-between;
}
.hero {
  padding: 21px 24px;
  background: linear-gradient(110deg, #152949, #1c4068 66%, #106068);
  color: white;
  border-radius: 16px;
}
/* 深色横幅的按钮单独指定前景色，避免继承白色正文。 */
.hero button {
  color: white;
  background: #ffffff17;
  border-color: #ffffff55;
}
.hero button:hover {
  background: #ffffff32;
}
.hero > div {
  min-width: 0;
  overflow-wrap: anywhere;
}
.agents {
  margin-bottom: 14px;
}
.facts {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.facts span {
  background: #f0f5fe;
  color: #264d86;
  font-size: 12px;
  padding: 5px 9px;
  border-radius: 7px;
}
.facts .risk {
  color: #a24e0c;
  background: #fff0da;
}
.hero small {
  color: #91f5df;
}
h2,
h3,
p {
  margin: 0;
}
h2 {
  margin-top: 6px;
  font-size: 20px;
}
h3 {
  font-size: 16px;
  margin-bottom: 12px;
}
.sheet,
.people section,
.modes > * {
  background: white;
  border: 1px solid #dae4f3;
  border-radius: 15px;
  padding: 19px;
  min-width: 0;
}
.modes,
.people,
.paths {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(250px, 100%), 1fr));
  gap: 12px;
}
.modes > * {
  text-align: left;
  justify-content: flex-start;
  white-space: normal;
  cursor: pointer;
}
.modes span {
  display: grid;
  gap: 6px;
  flex: 1;
}
.modes svg,
.people svg,
a {
  color: #315de1;
}
small,
p {
  color: #586f8e;
  line-height: 1.6;
}
.modes [aria-pressed="true"],
.modes .chosen {
  background: linear-gradient(115deg, #142a49, #145362);
  color: white;
}
.modes [aria-pressed="true"] :is(svg, small),
.chosen small {
  color: #95f2e0;
}
label {
  font-size: 14px;
  cursor: pointer;
  flex-wrap: nowrap;
}
input[type="checkbox"] {
  width: 17px;
  height: 17px;
  accent-color: #16aa91;
  flex: none;
}
textarea,
.sheet > input {
  width: 100%;
  margin: 6px 0 10px;
}
textarea {
  min-height: 105px;
  resize: vertical;
}
.off {
  opacity: 0.65;
  cursor: default;
}
.footer {
  margin-top: 17px;
  border-top: 1px solid #e1e9f4;
  padding-top: 14px;
}
.history {
  max-height: 360px;
}
.history,
.matrix {
  overflow: auto;
  margin: 12px 0;
}
.history label {
  padding: 10px;
  border-bottom: 1px solid #edf1f6;
  overflow-wrap: anywhere;
}
.history small {
  margin-left: auto;
}
.people section {
  display: grid;
  gap: 7px;
  overflow-wrap: anywhere;
}
.people strong {
  font-size: 14px;
  color: #007864;
}
pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 200px;
  overflow: auto;
  background: #f4f7fc;
  padding: 14px;
  border-radius: 10px;
  font: inherit;
}
table {
  width: 100%;
  font-size: 14px;
  text-align: left;
}
td,
th {
  padding: 10px 14px;
  white-space: nowrap;
  border-bottom: 1px solid #eef2f7;
}
thead th {
  background: #173756;
  color: white;
  position: sticky;
  top: 0;
}
.warn {
  color: #ac5110;
  background: #fffaed;
}
.toggle {
  margin: 18px 0 12px;
}
.toggle [aria-pressed="true"] {
  background: #173756;
  color: white;
}
.paths > div {
  padding: 14px;
  border-radius: 13px;
  background: #f3f7fc;
  min-width: 0;
  overflow-wrap: anywhere;
}
details {
  margin-top: 10px;
  padding: 11px;
  background: white;
  border-radius: 9px;
}
summary {
  cursor: pointer;
  font-weight: 600;
  font-size: 14px;
}
@media (max-width: 600px) {
  .sheet,
  .hero {
    padding: 14px;
  }
  .hero h2 {
    font-size: 17px;
  }
  .agents {
    grid-template-columns: 1fr;
  }
}
</style>
