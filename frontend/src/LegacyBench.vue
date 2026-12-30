<script setup lang="ts">
// 历史验收结果只读展示，保留当时的指标和裁判口径。
import { ref, computed } from "vue";
import { FileCheck2, ChevronRight } from "lucide-vue-next";
import ReportOverview from "./ReportOverview.vue";
import { taskReport } from "./reporting";
import type { Row } from "./state";
const props = defineProps<{ run: Row }>();
const tab = ref(props.run.jobs[0].case),
  view = ref("执行轨迹");
const jobs = computed<Row[]>(() =>
  props.run.jobs.filter((j: Row) => j.case === tab.value),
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
</script>
<template>
  <div class="bench">
    <h2>{{ run.name }} · 旧版验收记录</h2>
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
      <p v-if="run.tasks[tab].proof">参考解法 · {{ run.tasks[tab].proof }}</p>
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
          <details v-for="c in j.checks" class="check" :class="{ bad: !c.ok }">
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
                证据 {{ j.opinion.evidence }} / 5　建议 {{ j.opinion.advice }} /
                5
              </p>
              {{ j.opinion.reason
              }}<small>模型点评仅供参考，请结合原始报告复核。</small></template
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
