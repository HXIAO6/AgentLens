<script setup lang="ts">
// SSE 只发送真实快照，离线逐步回放独立于实时通道
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from "vue";
import ReportText from "./ReportText.vue";
import { api, refresh, show, busy, type Row } from "./state";
import {
  Play,
  Pause,
  ArrowDown,
  RotateCcw,
  Radio,
  Square,
} from "lucide-vue-next";
// 没有新事件时也显示等待时间，避免把网络等待误当成页面卡顿
const elapsed = ref(0);
let received = 0;
const clock = window.setInterval(() => {
  if (r.value && busy(r.value))
    elapsed.value = r.value.ms + Date.now() - received;
}, 500);
const props = defineProps<{ id: string }>();
const r = ref<Row>(),
  count = ref(-1),
  playing = ref(false),
  error = ref(false),
  tail = ref(true),
  box = ref<HTMLElement>();
// 给协议事件加上中文名称，原始名称留在详情中
const labels: Record<string, string> = {
  "thread.started": "会话已建立",
  "turn.started": "开始处理任务",
  "turn.completed": "本轮结束",
  list_files: "列出授权文件",
  read_file: "读取文件",
  evaluate_csv: "统计 CSV 指标",
  error: "执行异常",
};
function eventName(name: string) {
  const raw = name.replace(/^开始 · /, "");
  return labels[raw] ? name.replace(raw, labels[raw] + " · " + raw) : name;
}
const rows = computed(() =>
  count.value < 0
    ? r.value?.events || []
    : r.value?.events.slice(0, count.value) || [],
);
let stream: EventSource | undefined, timer: number;
onMounted(() => {
  stream = new EventSource("/api/live/" + props.id);
  stream.onerror = () => (error.value = true);
  stream.onmessage = (e) => {
    error.value = false;
    const incoming = JSON.parse(e.data);
    if (!r.value || incoming.ms !== r.value.ms) received = Date.now();
    r.value = incoming;
    if (!busy(r.value!)) {
      stream?.close();
      refresh();
    }
  };
});
function pause() {
  clearInterval(timer);
  playing.value = false;
}
function play() {
  if (!r.value) return;
  if (playing.value) {
    pause();
    return;
  }
  if (count.value < 0 || count.value >= r.value.events.length) count.value = 0;
  tail.value = true;
  playing.value = true;
  timer = window.setInterval(() => {
    count.value++;
    if (count.value >= r.value!.events.length) pause();
  }, 1000);
}
watch(
  () => rows.value.length,
  async () => {
    await nextTick();
    if (box.value && tail.value) box.value.scrollTop = box.value.scrollHeight;
  },
);
onUnmounted(() => {
  clearInterval(clock);
  stream?.close();
  pause();
});
async function stop() {
  if (
    confirm(
      r.value?.external ? "只结束观察，外部进程将继续。" : "确定中止这次执行？",
    )
  )
    await api("cancel/" + props.id, {});
}
</script>
<template>
  <article v-if="r" class="viewer">
    <div class="between">
      <div class="row">
        <Radio />
        <h3>{{ r.source }}</h3>
        <span
          class="badge"
          :class="{
            good: busy(r) || r.status === '完成',
            bad: r.status === '失败',
          }"
          ><i />{{
            error ? "重新连接中" : count >= 0 ? "回放" : r.status
          }}</span
        >
      </div>
      <div class="row">
        <button v-if="busy(r)" @click="stop">
          <Square />{{ r.external ? "结束观察" : "中止任务" }}</button
        ><button v-else-if="r.events.length" @click="play">
          <component :is="playing ? Pause : Play" />{{
            playing ? "暂停" : "逐步回放"
          }}</button
        ><button
          v-if="count >= 0"
          @click="
            pause();
            count = -1;
          "
        >
          <RotateCcw />退出回放
        </button>
        <button @click="show('执行轨迹', r)">详情与导出</button>
      </div>
    </div>
    <h2>{{ r.prompt }}</h2>
    <div class="row meta">
      <span>{{ r.agent.model }}</span><span>{{ rows.length }} 个事件</span
      ><span
        >{{
          rows.filter((e: Row) => e.type === "工具" && e.status === "ok").length
        }}
        /
        {{ rows.filter((e: Row) => e.type === "工具").length }} 次工具成功</span
      ><span v-if="!r.external"
        >{{
          ((busy(r) ? Math.max(elapsed, r.ms) : r.ms) / 1000).toFixed(1)
        }}
        秒</span
      ><span>{{ r.tokens ?? "—" }} Token</span>
    </div>
    <div class="row plan" v-if="r.plan && count < 0">
      <span v-for="(s, i) in r.plan"
        >{{ Number(i) + 1 }}. {{ s.goal }} · {{ s.status }}</span
      >
    </div>
    <div class="between bar">
      <b>{{
        busy(r)
          ? r.active || "等待下一条事件"
          : count >= 0
            ? "逐条回放 · 1 秒 / 步"
            : "执行日志"
      }}</b><button class="link" @click="tail = !tail">
        <ArrowDown />{{ tail ? "自动跟随" : "手动浏览" }}
      </button>
    </div>
    <section ref="box" class="track" aria-live="polite">
      <div
        v-for="(e, i) in rows"
        class="line"
        :class="{ problem: e.status !== 'ok' }"
      >
        <small>{{ e.at?.slice(11, 19) || "#" + (Number(i) + 1) }}</small>
        <div>
          <b>{{ eventName(e.name) }}</b><small
            >　{{ e.type }} {{ e.ms > 0 ? " · " + e.ms + " ms" : "" }}</small
          >
          <p v-if="e.input">{{ e.input }}</p>
          <details v-if="e.output && e.output.length > 190">
            <summary>展开内容 · {{ e.output.length }} 字符</summary>
            <pre>{{ e.output }}</pre>
          </details>
          <p v-else-if="e.output">{{ e.output }}</p>
        </div>
      </div>
    </section>
    <p v-if="r.status === '完成' && count < 0 && r.source === 'Codex'">
      CLI 已退出，请结合工具结果验收回答。完成状态仅代表进程结束。
    </p>
    <div class="answer" v-if="r.answer && count < 0 && !busy(r)">
      <b>最终输出</b>
      <ReportText :value="r.answer" />
    </div>
    <small v-if="r.source === 'Codex' || r.external"
      >仅展示执行器公开上报的事件。命令已摘要化，未采集隐藏推理。</small
    >
  </article>
  <article v-else>
    {{ error ? "连接中断，正在重试…" : "正在连接事件流…" }}
  </article>
</template>
<style scoped>
/* 时间线保留事件先后顺序，长输出折叠，避免滚动跳跃 */
.viewer h2 {
  font-size: 16px;
  line-height: 1.6;
}
.viewer svg {
  color: #456bea;
}
.meta,
.bar {
  font-size: 12px;
  color: #65748b;
  gap: 16px;
}
.bar {
  border-top: 1px solid #e8edf6;
  padding: 10px 0;
  margin-top: 15px;
}
.plan span {
  background: #eef4ff;
  color: #315ab3;
  font-size: 12px;
  padding: 7px;
  border-radius: 7px;
}
.plan {
  margin-top: 14px;
}
.track {
  max-height: 44vh;
  overflow: auto;
  padding: 3px 6px;
}
.line {
  display: grid;
  grid-template-columns: 78px minmax(0, 1fr);
  padding-bottom: 0;
}
.line > div {
  position: relative;
  border-left: 2px solid #e2e9f7;
  padding: 0 0 19px 18px;
  overflow-wrap: anywhere;
}
.line > div:before {
  content: "";
  height: 9px;
  width: 9px;
  border: 2px solid white;
  background: #446cf0;
  position: absolute;
  left: -7px;
  top: 2px;
  border-radius: 50%;
}
.problem > div:before {
  background: #ef7741;
}
.problem b {
  color: #bb4916;
}
.line small {
  font:
    12px/1.65 Consolas,
    monospace;
}
.line p,
.answer p {
  white-space: pre-wrap;
  margin: 4px 0 0;
  line-height: 1.65;
}
.answer {
  background: #f1f7ff;
  padding: 15px;
  border-radius: 10px;
  margin: 12px 0;
  overflow-wrap: anywhere;
}
</style>
