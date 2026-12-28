<script setup lang="ts">
// 共享紧凑卡片，选择状态由当前页面维护
import ChoiceCard from "./ChoiceCard.vue";
// 与导航共用入口名称，保持旧链接和记录可用
import { pages } from "./navigation";
// 批次在服务端运行，离开页面后可从历史记录重新进入
import { computed, ref, onMounted, onUnmounted } from "vue";
import { Play, Plus, FileCheck2, Square, ChevronRight } from "lucide-vue-next";
// 结果页按批次链接加载，不自动切换到最近一次任务
import ReportOverview from "./ReportOverview.vue";
import { taskReport } from "./reporting";
const props = defineProps<{ resultId?: string }>();
import { go, batch, api, say, type Row } from "./state";
const options = ref<Row>(),
  run = ref<Row>(),
  name = ref(""),
  cases = ref<string[]>(["sales"]),
  targets = ref<string[]>([]),
  judge = ref(""),
  consent = ref(false),
  busy = ref(false),
  tab = ref(""),
  view = ref("执行轨迹"),
  failure = ref("");
const desktop = computed(() =>
  targets.value.some((t) => ["dsh", "workbuddy"].includes(t)),
);
const jobs = computed<Row[]>(
  () => run.value?.jobs.filter((j: Row) => j.case === tab.value) || [],
);
const done = computed(
  () =>
    run.value?.jobs.filter((j: Row) =>
      ["完成", "异常", "中断", "已停止"].includes(j.status),
    ).length,
);
// 不同客户端的公开工具名统一显示为操作，展开仍可核对原名
function describe(e: Row) {
  const labels: Record<string, string> = {
    Glob: "查找文件",
    Bash: "运行终端命令",
    list_files: "列出文件",
    read_file: "读取文件",
    present_files: "展示报告",
  };
  if (e.kind === "file") return e.name + " · " + e.detail;
  if (e.name === "开始调用") return "开始 · " + (labels[e.detail] || e.detail);
  if (e.kind === "result")
    return (labels[e.detail] || e.detail) + " · " + e.name;
  if (e.detail === "present_files" && e.kind === "tool") return "展示报告";
  return labels[e.name] || e.name;
}
const calls = (j: Row) => j.steps.filter((e: Row) => e.kind === "tool").length;
let timer = 0,
  seq = 0;
async function open(id: string) {
  const request = ++seq;
  clearTimeout(timer);
  if (!id) {
    run.value = undefined;
    consent.value = false;
    return;
  }
  try {
    const data = await api("bench/" + id);
    if (request !== seq) return;
    if (run.value?.id !== id) {
      tab.value = data.jobs[0].case;
      view.value = "执行轨迹";
    }
    run.value = data;
    failure.value = "";
    if (data.status === "运行中")
      timer = window.setTimeout(() => open(id), 850);
  } catch (e) {
    if (request === seq) {
      failure.value = String(e);
      if (run.value?.status === "运行中")
        timer = window.setTimeout(() => open(id), 3000);
    }
  }
}
async function init() {
  try {
    if (props.resultId) {
      options.value = {};
      await open(props.resultId);
      return;
    }
    const data = await api("bench");
    options.value = data;
    judge.value = data.judges[0] || "";
  } catch (e) {
    failure.value = String(e);
  }
}
async function submit() {
  busy.value = true;
  try {
    const id = await api("bench", {
      name: name.value,
      targets: targets.value,
      cases: cases.value,
      judge: judge.value,
      desktop: consent.value,
    });
    go(6);
    batch.value = "task-" + id;
    name.value = "";
  } catch (e) {
    say(String(e));
  } finally {
    busy.value = false;
  }
}
async function stop() {
  if (!confirm("停止队列和采集？已发送的桌面任务需在客户端内单独停止。"))
    return;
  try {
    await api("bench/" + run.value!.id + "/stop", {});
    await open(run.value!.id);
  } catch (e) {
    say(String(e));
  }
}
onMounted(init);
onUnmounted(() => {
  seq++;
  clearTimeout(timer);
});
</script>
<template>
  <div class="bench">
    <p v-if="failure" role="alert">{{ failure }}</p>
    <template v-if="options">
      <div class="between toolbar" v-if="run">
        <h2>{{ run.name }}</h2>
        <small
          >{{ run.status }} · 已结束 {{ done }} / {{ run.jobs.length }}</small
        >
        <button v-if="run.status === '运行中'" @click="stop">
          <Square />停止批次</button
        ><button v-else @click="go(14)"><Plus />新建{{ pages[14][0] }}</button>
      </div>
      <div v-else-if="!resultId" class="between toolbar">
        <button @click="go(6)">评测结果</button>
      </div>
      <template v-if="!resultId">
        <section>
          <h3><i>1</i>选择任务 <small>可多选 · 每次使用独立目录</small></h3>
          <div class="grid">
            <ChoiceCard
              soft
              icon="flow"
              v-for="c in options.cases"
              :key="c.id"
              :heading="c.name"
              :detail="c.goal"
              :selected="cases.includes(c.id)"
              ><input type="checkbox" v-model="cases" :value="c.id"
            /></ChoiceCard>
          </div>
          <details>
            <summary>查看输入文件和报告要求</summary>
            <p>{{ options.format }}</p>
            <div class="grid">
              <div v-for="c in options.cases">
                <b>{{ c.name }}</b>
                <pre>{{ c.data }}</pre>
              </div>
            </div>
          </details>
        </section>
        <section>
          <h3><i>2</i>选择智能体 <small>建议选 2 至 3 个，最多 6 个</small></h3>
          <div class="choices">
            <ChoiceCard
              v-for="a in options.targets"
              :key="a.id"
              icon="agent"
              :heading="a.name"
              :selected="targets.includes(a.id)"
              :detail="
                a.mode +
                (a.enabled
                  ? ''
                  : a.mode === '桌面派发'
                    ? ' · 需打开并校准客户端'
                    : ' · 未就绪')
              "
            >
              <input
                type="checkbox"
                v-model="targets"
                :value="a.id"
                :disabled="
                  !a.enabled || (!targets.includes(a.id) && targets.length >= 6)
                "
            /></ChoiceCard>
          </div>
          <p>
            桌面智能体自行读写文件，Codex
            通过只读工具读取快照，配置模型直接接收文件内容。后两者由平台保存报告，工具次数不直接计分。
          </p>
          <label v-if="desktop" class="alert"
            ><input
              type="checkbox"
              v-model="consent"
            />允许切换桌面窗口、新建会话并发送内置任务。请保持窗口可见，派发时勿操作键鼠。客户端使用原有权限，可能消耗额度。</label
          >
        </section>
        <section>
          <h3><i>3</i>确认评测 <small>选择验收方式</small></h3>
          <div class="choices" role="radiogroup" aria-label="本地盲评">
            <ChoiceCard
              v-for="m in ['', ...options.judges]"
              :key="m"
              icon="judge"
              :selected="judge === m"
              :heading="m || '仅客观验收'"
              :detail="m ? '本地盲评' : '不调用裁判模型'"
              ><input type="radio" name="judge" :value="m" v-model="judge"
            /></ChoiceCard>
          </div>
          <div class="row settings">
            <label
              >批次名称<input
                v-model="name"
                maxlength="60"
                placeholder="默认按时间命名"
            /></label>
            <button
              class="primary"
              :disabled="
                busy ||
                !targets.length ||
                !cases.length ||
                (desktop && !consent)
              "
              @click="submit"
            >
              <Play />开始评测 · {{ cases.length * targets.length }} 次
            </button>
          </div>
          <p>
            按任务顺序逐个运行。客观分按报告验收，裁判单独点评证据与建议，不参与客观分。
          </p>
        </section>
      </template>
      <template v-else-if="run">
        <section v-if="run.status !== '运行中'">
          <ReportOverview :report="taskReport(run)" />
        </section>
        <div class="between toolbar">
          <div class="row">
            <button
              v-for="(task, k) in run.tasks"
              :class="{ picked: k === tab }"
              @click="tab = String(k)"
            >
              {{ task.name
              }}{{
                run.jobs.some(
                  (j: Row) =>
                    j.case === k && ["执行中", "盲评中"].includes(j.status),
                )
                  ? " · 运行中"
                  : ""
              }}
            </button>
          </div>
          <div class="row">
            <button
              v-for="v in ['执行轨迹', '验收与报告']"
              :class="{ primary: view === v }"
              @click="view = v"
            >
              {{ v }}
            </button>
          </div>
        </div>
        <details class="brief">
          <summary>{{ run.tasks[tab].goal }}</summary>
          <p>{{ run.format }}</p>
          <p v-if="run.tasks[tab].proof">
            参考解法 · {{ run.tasks[tab].proof }}
          </p>
          <pre>{{ run.tasks[tab].data }}</pre>
        </details>
        <div class="columns">
          <section v-for="j in jobs" :key="j.id">
            <div class="between">
              <h3>{{ j.name }}</h3>
              <small :class="{ bad: j.error }">{{ j.status }}</small>
            </div>
            <small
              >{{ j.mode
              }}{{
                typeof j.tokens === "number"
                  ? " · " + j.tokens.toLocaleString() + " tokens"
                  : ""
              }}</small
            >
            <div class="metrics">
              <div>
                <strong>{{
                  j.error && !j.report ? "—" : (j.score ?? "—")
                }}</strong>验收分
              </div>
              <div>
                <strong>{{ calls(j) }}</strong>工具调用
              </div>
              <div>
                <strong>{{ j.seconds ?? "—" }}</strong>执行秒数
              </div>
            </div>
            <p v-if="j.error" class="bad">{{ j.error }}</p>
            <template v-if="view === '执行轨迹'">
              <a
                v-if="j.observation"
                :href="
                  '?observation=' +
                  j.observation +
                  '#' +
                  (j.status === '执行中' ? 'observe' : 'history')
                "
                target="_blank"
                rel="noopener"
                >打开观测台<ChevronRight
              /></a>
              <p v-if="!j.steps.length">
                {{ j.status === "等待" ? "等待上一项结束" : "未执行" }}
              </p>
              <details
                v-for="(e, i) in j.steps"
                :key="i"
                class="bench-step"
                :class="[e.kind, { bad: e.error }]"
              >
                <summary>
                  <span>{{ describe(e) }}</span><small>+{{ e.at }}s</small>
                </summary>
                <p>{{ e.error || e.detail || "已记录" }}</p>
              </details>
            </template>
            <template v-else>
              <p v-if="j.error && !j.report">未取得报告，本项不计入均分</p>
              <p v-else-if="!j.checks">执行结束后展示验收结果</p>
              <details
                v-for="c in j.checks"
                class="check"
                :class="{ bad: !c.ok }"
              >
                <summary>
                  <span>{{ c.ok ? "✓" : "×" }}　{{ c.name }}</span
                  >{{ c.ok ? c.points : 0 }} / {{ c.points }}
                </summary>
                <p>{{ c.note }}</p>
              </details>
              <div v-if="run.judge" class="opinion">
                <b>独立盲评 · {{ run.judge }}</b
                ><template v-if="j.opinion"
                  ><p>
                    证据 {{ j.opinion.evidence }} / 5　建议
                    {{ j.opinion.advice }} / 5
                  </p>
                  {{ j.opinion.reason
                  }}<small
                    >模型点评仅供参考，请结合原始报告复核。</small
                  ></template
                >
                <p v-else>
                  {{ j.judgeError || (j.report ? "等待裁判" : "暂无报告") }}
                </p>
              </div>
              <details v-if="j.report" open>
                <summary><FileCheck2 />查看报告</summary>
                <pre>{{ j.report }}</pre>
              </details>
              <small>{{ j.folder }}</small>
            </template>
          </section>
        </div>
        <p>
          轨迹显示公开事件和平台接收时间。执行耗时含派发，不含盲评。各端工具权限与报告保存方式不同。
        </p>
      </template>
    </template>
    <p v-else-if="!failure">正在检查本机客户端和裁判模型…</p>
  </div>
</template>
<style scoped>
/* 对齐同题的指标与入口，小屏横向滚动保留可读列宽 */
.bench {
  min-width: 0;
  overflow-wrap: anywhere;
}
section,
.brief {
  background: white;
  border: 1px solid #dee7f5;
  border-radius: 15px;
  padding: 20px;
  margin-bottom: 14px;
  min-width: 0;
}
.toolbar {
  margin-bottom: 14px;
}
h3,
i,
a,
summary,
.totals > div {
  display: flex;
  align-items: center;
  gap: 10px;
}
i {
  color: var(--blue);
  background: #eef3ff;
  border-radius: 9px;
  justify-content: center;
  width: 28px;
  height: 28px;
  font-style: normal;
}
.grid,
.columns {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  margin-top: 15px;
}
.alert {
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: 11px;
  cursor: pointer;
  align-items: start;
  line-height: 1.6;
}
input[type="checkbox"] {
  flex: none;
}
small {
  display: block;
  font-weight: 400;
}
.grid small {
  margin-top: 4px;
}
.picked {
  background: #f2f6ff;
  border-color: #799aff !important;
  color: #2451d0;
}
.choices {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(218px, 100%), 1fr));
  gap: 10px;
  margin-top: 14px;
}
.alert,
.bad,
.bad small {
  color: #ae4b20 !important;
}
.alert {
  background: #fff7ec;
}
.settings {
  margin-top: 16px;
  gap: 20px;
}
.settings button {
  margin-left: auto;
}
summary,
a {
  cursor: pointer;
  color: #365bc0;
  font-size: 13px;
  line-height: 1.6;
  text-decoration: none;
}
summary {
  padding: 0;
}
summary:after {
  content: "⌄";
  margin-left: auto;
}
details[open] > summary:after {
  content: "⌃";
}
details {
  margin-top: 12px;
}
pre,
.opinion {
  background: #f4f7fd;
  border-radius: 10px;
  padding: 14px;
  white-space: pre-wrap;
  line-height: 1.75;
  font-size: 13px;
  margin: 12px 0;
}
.overview {
  background: linear-gradient(110deg, #15294b, #224c82);
  color: white;
}
.overview small {
  color: #c3dcff;
}
.totals,
.metrics {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 15px;
}
.totals > div {
  flex: 1 1 210px;
  background: #ffffff0d;
  padding: 12px 16px;
  border-radius: 10px;
}
.totals strong {
  margin-left: auto;
  color: #7fefda;
}
strong {
  font-size: 23px;
}
.columns {
  grid-template-columns: none;
  grid-auto-flow: column;
  grid-auto-columns: minmax(min(310px, 95%), 1fr);
  overflow-x: auto;
}
.columns section {
  padding: 17px;
}
.columns h3 {
  margin: 0 0 5px;
}
.metrics {
  background: #f6f9fe;
  border-radius: 10px;
  padding: 12px;
  justify-content: space-around;
  margin-bottom: 14px;
  text-align: center;
  color: #657590;
  font-size: 12px;
}
.metrics strong {
  color: #203a64;
  display: block;
  margin-bottom: 3px;
}
.bench-step,
.check {
  border: 1px solid var(--line);
  border-radius: 9px;
  padding: 10px;
  position: relative;
}
.bench-step summary,
.check summary {
  color: inherit;
}
.check summary span {
  margin-right: auto;
}
.bench-step summary small {
  margin-left: auto;
}
.bench-step summary:after,
.check summary:after {
  margin: 0;
}
.bench-step:before {
  content: "";
  position: absolute;
  left: 16px;
  bottom: 100%;
  height: 13px;
  border-left: 2px solid #dae5f9;
}
.bench-step:first-of-type:before {
  display: none;
}
.bench-step summary:before {
  content: "";
  width: 9px;
  height: 9px;
  background: #8c9cb6;
  border-radius: 50%;
  flex: none;
}
.tool summary:before {
  background: #4169f5;
}
.result summary:before,
.file summary:before {
  background: #12ac98;
}
.tool {
  background: #f4f7ff;
}
.check {
  color: #087d72;
}
.opinion {
  background: #f0f9f8;
}
.bench p:last-child {
  margin-bottom: 0;
}
</style>
