<script setup lang="ts">
// 运行概要始终可见，调整通知或发起诊断时才展开详细选项。
import { computed, ref, watch, onUnmounted } from "vue";
import {
  Activity,
  Bell,
  BellRing,
  Sparkles,
  ChevronDown,
  TriangleAlert,
} from "lucide-vue-next";
import { api, say, type Row } from "./state";
import { reports, desktop, healthError, toggleDesktop } from "./runHealth";
const props = defineProps<{ id: string; count: number }>();
const emit = defineEmits<{ locate: [id: number] }>();
const report = computed(() => reports.value.find((r) => r.id === props.id));
const open = ref(false),
  details = ref(false),
  busy = ref(false),
  models = ref<Row[]>([]),
  model = ref(""),
  error = ref(""),
  answer = ref<Row>(),
  question = ref("这次运行有没有异常，需要我干预吗？");
const selected = computed(() => models.value.find((m) => m.id === model.value));
const fmt = (n?: number) => (n == null ? "暂无读数" : n.toLocaleString());
const duration = (s: number) =>
  s < 60 ? s + " 秒" : Math.floor(s / 60) + " 分 " + (s % 60) + " 秒";
let epoch = 0;
onUnmounted(() => epoch++);
watch(
  () => report.value?.first,
  () => {
    epoch++;
    answer.value = undefined;
    error.value = "";
    busy.value = false;
    details.value = false;
  },
);
async function show() {
  open.value = !open.value;
  if (!open.value || models.value.length) return;
  try {
    models.value = await api("observe/audit/models");
    model.value =
      (
        models.value.find((m) => m.model.includes("deepseek")) ||
        models.value[0]
      )?.id || "";
  } catch {
    error.value = "模型列表未加载，请关闭诊断后重新打开。";
  }
}
async function ask() {
  if (!selected.value || !report.value || busy.value || !question.value.trim())
    return;
  const r = report.value,
    target = selected.value,
    token = ++epoch;
  busy.value = true;
  answer.value = undefined;
  error.value = "";
  try {
    const result = await api("observe/audit/diagnose", {
      confirmed: true,
      run: r.id,
      first: r.first,
      agent: target.id,
      model: target.model,
      endpoint: target.endpoint,
      question: question.value.trim(),
    });
    if (epoch === token)
      answer.value = {
        ...result,
        question: question.value,
        model: target.model,
      };
  } catch (e) {
    if (epoch === token) error.value = (e as Error).message;
  } finally {
    if (epoch === token) busy.value = false;
  }
}
async function notify() {
  try {
    const enabling = !desktop.value;
    await toggleDesktop();
    if (enabling && !desktop.value)
      say("浏览器未授权桌面通知，页面提醒仍然有效");
  } catch {
    say("当前环境不支持桌面通知，页面提醒仍然有效");
  }
}
</script>
<template>
  <div v-if="healthError" class="health-error">{{ healthError }}</div>
  <section
    v-else-if="report"
    class="health-box"
    :class="{ attention: report.alerts.length }"
  >
    <div class="health-row">
      <span class="health-icon"
        ><TriangleAlert v-if="report.alerts.length" /><Activity v-else
      /></span>
      <div class="headline">
        <strong>运行健康 · {{ report.status }}</strong>
        <small
          >最近片段 · {{ report.calls }} 次调用
          {{ report.pending ? " · " + report.pending + " 次待返回" : "" }}
          {{
            report.idle != null
              ? " · " + duration(report.idle) + "前有更新"
              : ""
          }}
          · 非缓存 Token {{ fmt(report.fresh) }}</small
        >
      </div>
      <button
        class="health-bell"
        @click="notify"
        :aria-pressed="desktop"
        title="页面打开时，对所有正在采集的会话提醒"
      >
        <BellRing v-if="desktop" /><Bell v-else />{{
          desktop ? "桌面提醒已开" : "开启桌面提醒"
        }}
      </button>
      <button class="ai" @click="show" :aria-expanded="open">
        <Sparkles />{{ open ? "收起诊断" : "AI 执行诊断" }}
      </button>
    </div>
    <template v-if="report.alerts.length">
      <button
        class="summary"
        @click="details = !details"
        :aria-expanded="details"
      >
        <b>{{ report.alerts[0].title }}</b><span>{{
          report.alerts[0].why
        }}</span
        ><em>{{ report.alerts.length }} 条线索 <ChevronDown /></em>
      </button>
      <div v-if="details" aria-live="polite">
        <article v-for="a in report.alerts" :key="a.code">
          <b>{{ a.title }}</b> · {{ a.why }}
          <p>{{ a.tip }}</p>
          <button
            v-for="id in a.ids"
            :disabled="id > count"
            @click="emit('locate', id)"
          >
            #{{ id }}
          </button>
        </article>
      </div>
    </template>
    <div class="ask" v-if="open">
      <small
        >本地监测最近 600 条事件中的最新任务。执行中静默 5 分钟、非缓存 Token
        一分钟达 3 万、片段累计达 10
        万或明显突增时提醒。只预警，不会停止任务。</small
      >
      <p v-if="!models.length">
        {{ error || "请先在智能体配置中设置带密钥的 HTTPS 云端模型。" }}
      </p>
      <template v-else>
        <div class="quick">
          <button
            v-for="q in [
              '为什么这么慢？',
              '是否在反复尝试？',
              'Token 花在哪里？',
              '需要我干预吗？',
            ]"
            :disabled="busy"
            @click="question = q"
          >
            {{ q }}
          </button>
        </div>
        <form @submit.prevent="ask">
          <select v-model="model" :disabled="busy" aria-label="诊断模型">
            <option v-for="m in models" :value="m.id">
              {{ m.name }} · {{ m.model }}
            </option>
          </select>
          <input
            v-model="question"
            maxlength="300"
            :disabled="busy"
            aria-label="诊断问题"
            placeholder="针对本次执行提问"
          />
          <button
            class="ai"
            :disabled="
              busy ||
              !question.trim() ||
              !report.first ||
              (!report.calls && !report.alerts.length && report.total == null)
            "
          >
            {{ busy ? "诊断中…" : "发送并诊断一次" }}
          </button>
        </form>
        <small
          >将问题原文和统计摘要发送至 {{ selected?.endpoint }}，含最近 30
          次调用类别、用量及提醒。请勿输入密钥。单次调用可能计费。</small
        >
        <p v-if="error" role="alert">{{ error }}</p>
        <article v-if="answer">
          <b>{{ answer.question }}</b>
          <p>{{ answer.conclusion }}</p>
          <p>建议 · {{ answer.advice }}</p>
          <small
            >{{ answer.model }} · 截至 #{{ answer.last }}
            {{
              answer.tokens != null
                ? " · 诊断用量 " + fmt(answer.tokens) + " Token"
                : ""
            }}</small
          >
          <button
            v-for="id in answer.evidence"
            :disabled="id > count"
            @click="emit('locate', id)"
          >
            #{{ id }}
          </button>
        </article>
      </template>
    </div>
  </section>
</template>
<style scoped>
/* 正常状态占一行，异常沿用暖色提示，窄屏按钮自动换行。 */
.health-box,
.health-error {
  border: 1px solid #cce5e7;
  background: linear-gradient(110deg, #f0fcf8, #fff 65%);
  border-radius: 15px;
  margin: 12px 0;
  padding: 14px 18px;
  color: #17324f;
  font-size: 14px;
}
.health-row,
.summary,
.quick,
form,
.summary em {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}
.health-icon {
  display: grid;
  place-items: center;
  height: 38px;
  width: 38px;
  background: #d7f5eb;
  color: #037459;
  border-radius: 12px;
}
.headline {
  display: grid;
  gap: 4px;
  flex: 1 1 330px;
}
.health-box small,
.health-error {
  color: #506886;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.health-box button {
  font-size: 13px;
  gap: 6px;
}
.health-box .ai {
  background: #183858;
  color: white;
  border-color: #183858;
}
.health-box .ai:hover {
  background: #245076;
}
.attention {
  background: linear-gradient(115deg, #fffaf2, white);
  border-color: #ebd6b6;
}
.attention .health-icon {
  background: #ffebca;
  color: #ab550a;
}
.health-box .summary {
  width: 100%;
  text-align: left;
  justify-content: start;
  margin-top: 10px;
  background: #fff1d8;
  border: 0;
  color: #83440d;
  padding: 10px 12px;
  white-space: normal;
}
.summary em {
  margin-left: auto;
  font-style: normal;
}
article,
.ask {
  margin-top: 12px;
  border-top: 1px solid #dce5ef;
  padding-top: 12px;
  line-height: 1.75;
}
/* 证据编号是行内入口，避免套用全站弹窗表单尺寸。 */
.health-box form {
  width: 100%;
  padding: 0;
  border: 0;
  box-shadow: none;
  background: none;
  overflow: visible;
}
.health-box article {
  padding: 10px 14px;
  overflow-wrap: anywhere;
}
.health-box article button {
  display: inline-flex;
  padding: 4px 9px;
  margin: 4px;
}
p {
  margin: 4px 0;
}
.quick,
form {
  margin: 10px 0;
}
form input {
  flex: 1 1 230px;
  min-width: 0;
}
form select {
  width: 270px;
  max-width: 100%;
}
@media (max-width: 650px) {
  .health-box {
    padding: 12px;
  }
  .health-row {
    gap: 7px;
  }
  .health-row button {
    flex: 1;
    padding: 9px 5px;
  }
  .quick {
    gap: 4px;
  }
  .quick button {
    padding: 6px;
  }
  form select,
  form button {
    width: 100%;
  }
}
</style>
