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
import BenchSteps from "./BenchSteps.vue";
import BenchSessionPicker from "./BenchSessionPicker.vue";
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
// 任务原文由用户按需展开，避免挤占看板。
const showTask = ref(false),
  copied = ref(false);
const guidance = computed(() => {
  if (!goal.value.trim()) return "请填写任务要求";
  if (selected.value.length < 2)
    return historical.value ? "请至少选择两份记录" : "请选择 2 至 3 个智能体";
  if (!historical.value && !confirmed.value) return "请勾选上方的监听授权";
  return historical.value
    ? "按已选会话生成对比"
    : "下一步复制任务，分别发送给所选智能体";
});
// 切换方式时分别记住已选项，重复点击当前方式不改变任何输入。
const savedChoices: string[][] = [[], []];
function mode(next: boolean) {
  if (historical.value === next) return;
  savedChoices[Number(historical.value)] = selected.value;
  historical.value = next;
  selected.value = savedChoices[Number(next)];
}
function duration(j: Row) {
  const events = j.events?.filter((e: Row) => e.kind !== "system") || [];
  if (events.length < 2) return "等待更新";
  return Math.max(0, events.at(-1).ts - events[0].ts).toFixed(1) + " 秒";
}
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
    if (!run.value) window.scrollTo(0, 0);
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
  failure.value = "";
  const attempt = rev;
  try {
    if (props.resultId) return await open(props.resultId);
    const data = await api("bench");
    if (attempt !== rev) return;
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
// 缺少编号或内容变化时，由用户确认是否关联这一轮。
async function associate(j: Row, c: Row) {
  if (busy.value || !run.value) return;
  busy.value = true;
  try {
    const id = run.value!.id;
    await api("bench/" + id + "/associate/" + j.id + "/" + c.id, {});
    if (run.value?.id === id) await open(id);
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
    copied.value = true;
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
    <p v-if="failure" role="alert">
      {{ failure }} <button v-if="!run" @click="init">重新加载</button>
    </p>
    <BenchSteps
      v-if="run?.passive ? !!run.prompt : !run && config && !historical"
      :step="!run ? 1 : run.status === '运行中' ? 2 : 3"
    />
    <LegacyBench v-if="run && !run.passive" :run="run" />
    <template v-else-if="run">
      <section class="hero" :class="{ compact: run.status !== '运行中' }">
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
        <div v-else class="line">
          <button @click="showTask = !showTask">
            {{ showTask ? "收起任务" : "查看任务" }}</button><button
            @click="go(14)"
          >
            <Plus />新建对比
          </button>
        </div>
      </section>
      <section
        class="sheet instructions"
        v-if="run.prompt && run.status === '运行中'"
      >
        <div class="line">
          <b>把完整任务分别发给 {{ jobs.map((j: Row) => j.name).join("、") }}</b
          ><button class="primary" @click="copy">
            <Copy />{{ copied ? "已复制 · 再次复制" : "复制完整任务" }}
          </button>
        </div>
        <pre>{{ run.prompt }}</pre>
        <small
          >请在每个客户端新建会话，粘贴并发送，保留第一行编号。监听将在
          {{ stamp(run.expires) }}
          自动停止。</small
        >
      </section>
      <div class="line progress" v-if="run.status === '运行中'">
        <b
          >跟踪进度 ·
          {{ jobs.filter((j: Row) => j.status === "完成").length }} /
          {{ jobs.length }} 已收录</b
        ><small>全部结束后自动打开结果，刷新页面不会中断监听</small>
      </div>
      <div
        class="advice"
        v-if="
          jobs.some((j: Row) => j.association && j.association !== '完整匹配')
        "
      >
        <b>请核对任务是否一致</b>
        <p
          v-for="j in jobs.filter(
            (j: Row) => j.association && j.association !== '完整匹配',
          )"
          :key="j.id"
        >
          {{ j.name }} · {{ j.association }}，已手动关联。{{
            j.association === "未带任务限制"
              ? "该智能体可能没有收到只读或离线要求。"
              : ""
          }}
        </p>
      </div>
      <p v-if="!['运行中', '完成'].includes(run.status)" class="advice">
        本次观测{{ run.status }}，仅展示已收录的数据。{{
          jobs
            .filter((j: Row) => j.status !== "完成")
            .map((j: Row) => j.name + " " + (j.error || j.status))
            .join(" · ")
        }}
      </p>
      <pre v-if="showTask">{{ run.prompt || run.goal }}</pre>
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
          <div class="line">
            <b><Activity />{{ j.name }}</b>
            <strong
              :class="{
                pending: j.status === '等待',
                review: j.error || j.candidates?.length,
              }"
              >{{
                j.error
                  ? "需检查"
                  : j.status === "等待"
                    ? j.candidates?.length
                      ? "待确认"
                      : "等待发送"
                    : j.status === "执行中"
                      ? "正在观测"
                      : j.status === "完成"
                        ? "已收录"
                        : j.status
              }}</strong
            >
          </div>
          <BenchSessionPicker
            v-if="j.status === '等待' && run.status === '运行中'"
            :job="j"
            :batch="run.id"
            :busy="busy"
            @associate="associate(j, $event)"
          />
          <small v-if="!run.prompt">{{ j.title }}</small>
          <!-- 关键差异先于明细展示，避免所有异常都藏在折叠区。 -->
          <div v-if="j.recorded" class="facts">
            <span>已记录 {{ duration(j) }}</span>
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
      <details
        class="sheet"
        v-if="jobs.some((j: Row) => j.recorded)"
        :open="run.status === '运行中'"
      >
        <summary>查看指标明细与逐步记录</summary>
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
      </details>
    </template>
    <template v-else-if="config">
      <div class="modes">
        <button
          v-for="(title, i) in ['自动关联新任务', '对比历史会话']"
          :aria-pressed="historical === !!i"
          @click="mode(!!i)"
        >
          <component :is="i ? History : Radio" /><span
            ><b>{{ title }}</b
            ><small>{{
              i ? "直接选择已有观测，无需重跑" : "写下任务，复制给各个智能体"
            }}</small></span
          ><Check v-if="historical === !!i" />
        </button>
      </div>
      <section class="sheet setup">
        <div class="line titleline">
          <h3>{{ historical ? "说明共同任务" : "填写任务要求" }}</h3>
          <button class="link" @click="go(6)">评测结果<ChevronRight /></button>
        </div>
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
      <section class="sheet setup">
        <h3>
          {{ historical ? "选取已结束的观测" : "选择本机智能体" }} · 已选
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
                :disabled="
                  !t.enabled ||
                  (selected.length >= 3 && !selected.includes(t.id))
                "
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
            />允许在一小时内检查所选客户端新增的用户消息，仅记录自动匹配或手动确认的这一轮操作与用量，不保存对话正文。</label
          >
        </template>
        <div class="line footer">
          <small>{{ guidance }}</small>
          <button class="primary" :disabled="busy || !ready" @click="create">
            <GitCompare />{{ historical ? "生成对比" : "开启监听并继续" }}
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
.hero.compact {
  padding: 0;
  background: none;
  color: #163459;
}
.hero.compact small {
  display: none;
}
.hero.compact h2 {
  font-size: 17px;
  margin: 0;
  line-height: 1.4;
}
.hero.compact button {
  background: white;
  color: #284875;
  border-color: #dae4f4;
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
  min-height: 90px;
  resize: vertical;
}
.off {
  opacity: 0.65;
  cursor: default;
}
/* 减少重复标题，让常用屏幕无需滚动即可看到授权与下一步。 */
.setup {
  padding: 14px 19px;
}
.setup .titleline h3 {
  margin: 0;
}
.setup .titleline button {
  height: 28px;
}
.setup textarea {
  min-height: 76px;
}
.setup .modes > * {
  padding: 13px 16px;
}
.setup .footer {
  margin-top: 12px;
  padding-top: 12px;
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
.progress {
  padding: 4px 2px;
}
.people .line {
  align-items: center;
}
.people strong {
  background: #e5f8f3;
  border-radius: 20px;
  padding: 5px 10px;
}
.people strong.pending {
  color: #2e58b6;
  background: #ebf2ff;
}
.advice,
.people strong.review {
  color: #974a0c;
  background: #fff3dc;
}
.advice {
  padding: 13px 18px;
  border-radius: 12px;
  border: 1px solid #f9d898;
}
.advice p {
  color: inherit;
  margin-top: 5px;
}
.people section {
  align-content: start;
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
