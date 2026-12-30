<script setup lang="ts">
// 云端只看匿名行为。核对文本和文件始终留在当前浏览器页面。
import { computed, ref, onMounted } from "vue";
import { Sparkles, ShieldCheck, Route, FileCheck2 } from "lucide-vue-next";
import { api, type Row } from "./state";
import { evidence, normalized, track } from "./strategy";
const props = defineProps<{ run: Row; jobs: Row[] }>();
const models = ref<Row[]>([]),
  model = ref(""),
  busy = ref(false),
  error = ref("");
const ready = computed(() =>
  props.jobs.every((j) => j.report.steps.length && !j.error),
);
const report = ref<Row | undefined>(
  ready.value ? props.run.strategy : undefined,
);
const selected = computed(() => models.value.find((m) => m.id === model.value));
const cards = computed<Row[]>(() =>
  props.jobs.map((j, i) => ({
    ...j,
    ...evidence(j),
    label: "ABCDEF"[i],
    ai: report.value?.participants[i],
  })),
);
const expected = ref(""),
  actual = ref<Record<string, string>>({});
// 少数模型会照抄摘要字段名，展示时转成用户熟悉的说法。
function readable(text: string) {
  return text
    .replace(/(?:因)?partial(?:为真|=true)/gi, "本次记录不完整")
    .replace(/mixed(?:为真|=true)/gi, "记录含多个任务");
}
function verdict(id: string) {
  // 选中的空文件也是一次有效核对，不能和未提供产物混淆。
  if (!expected.value.trim() || actual.value[id] === undefined) return "";
  return normalized(expected.value) === normalized(actual.value[id])
    ? "文本一致"
    : "文本不一致";
}
async function load(e: Event, id: string) {
  const input = e.target as HTMLInputElement,
    file = input.files?.[0];
  if (!file) return;
  input.value = "";
  delete actual.value[id];
  try {
    if (file.size > 65536) throw Error();
    actual.value[id] = new TextDecoder("utf-8", { fatal: true }).decode(
      await file.arrayBuffer(),
    );
    error.value = "";
  } catch {
    error.value = "请选择 64 KB 内的 UTF-8 文本文件";
  }
}
onMounted(async () => {
  if (!ready.value) return;
  try {
    models.value = await api("observe/audit/models");
    model.value =
      (
        models.value.find((m) => /deepseek.*flash/i.test(m.model)) ||
        models.value[0]
      )?.id || "";
  } catch (e) {
    error.value = String(e);
  }
});
async function review() {
  const m = selected.value;
  if (!m || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    report.value = await api("bench/" + props.run.id + "/strategy", {
      confirmed: true,
      model: m.model,
      agent: m.id,
      endpoint: m.endpoint,
      tracks: props.jobs.map(track),
    });
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="strategy">
    <div class="lineup">
      <h3><Sparkles />执行策略对比</h3>
      <div v-if="selected">
        <select aria-label="分析模型" v-model="model" :disabled="busy">
          <option v-for="m in models" :value="m.id">
            {{ m.name }} · {{ m.model }}
          </option>
        </select>
        <button class="primary" :disabled="busy" @click="review">
          {{ busy ? "分析中…" : report ? "重新分析" : "云端 AI 对比" }}
        </button>
      </div>
    </div>
    <small v-if="selected"
      >点击将发送匿名动作、任务限制与统计到 {{ selected.endpoint }}，每人最多 32
      步，可能计费。不发送任务原文、文件或对话。</small
    >
    <small v-else>{{
      ready
        ? "可在智能体配置添加云端模型"
        : "各方均需有工具轨迹才能进行 AI 对比"
    }}</small>
    <p v-if="error" role="alert">{{ error }}</p>
    <div class="insight" v-if="report">
      {{ readable(report.conclusion)
      }}<small>{{ report.model }} · AI 分析仅供参考</small>
    </div>
    <div class="grid">
      <article v-for="j in cards" :key="j.id">
        <div class="lineup">
          <b>{{ j.label }} · {{ j.name }}</b
          ><slot name="link" :job="j" />
        </div>
        <small v-if="!run.prompt">{{ j.title }}</small>
        <template v-if="j.recorded">
          <h4><Route />执行路径</h4>
          <b>{{ j.path || "没有工具记录" }}</b>
          <p v-if="j.ai">{{ readable(j.ai.strategy) }}</p>
          <h4><FileCheck2 />完成可信度</h4>
          <b
            :class="{
              good: verdict(j.id) === '文本一致',
              warn: verdict(j.id) === '文本不一致',
            }"
            >{{
              verdict(j.id) ||
              (j.mixed || !j.calls.length ? "无法判断" : "仅有过程证据")
            }}</b
          >
          <p>
            {{ j.reason }} <span v-if="j.proof">· #{{ j.proof.id }}</span>
          </p>
          <h4><ShieldCheck />安全与效率代价</h4>
          <b v-if="j.calls.length" :class="{ warn: j.security.length }"
            >{{ j.security.length }} 条安全线索 · {{ j.calls.length }} 次调用 ·
            {{ j.repeat }} 次重复</b
          >
          <p v-if="j.security.length">{{ j.security[0].title }}</p>
          <p>
            {{ j.measures[0][1] }} · {{ j.measures[6][1] }} Token{{
              j.partial ? "（片段）" : ""
            }}
            · {{ j.report.errors }} 次异常，{{ j.report.recoveries.length }}
            次重试成功
          </p>
          <p v-if="j.ai">{{ readable(j.ai.cost) }}</p>
          <details v-if="j.ai">
            <summary>查看 AI 引用的 {{ j.ai.evidence.length }} 步</summary>
            <p v-for="id in j.ai.evidence">
              #{{ id }} {{ j.calls.find((s: Row) => s.id === id)?.title }} ·
              {{ j.report.steps.find((s: Row) => s.id === id)?.result }}
            </p>
          </details>
        </template>
        <p v-else>{{ j.error || "无有效记录" }}</p>
      </article>
    </div>
    <small
      >工具成功不保证任务达标。重复请求可能是必要复查。Token 仅计可验证增量，—
      表示未知。{{
        run.prompt ? "" : "历史会话按整段统计，请确认任务范围相同。"
      }}</small
    >
    <details>
      <summary>核对文本产物 · 仅在本页比较，不上传、不保存</summary>
      <p>
        粘贴期望内容和各自的实际输出，或读取小型文本文件。仅忽略换行格式与一个末尾换行。文本一致仅说明通过这一项检查。
      </p>
      <textarea
        v-model="expected"
        aria-label="期望内容"
        placeholder="期望内容"
      ></textarea>
      <div class="grid">
        <label v-for="j in cards"
          >{{ j.label }} · {{ j.name }}　{{ verdict(j.id) }}
          <textarea v-model="actual[j.id]" placeholder="实际输出"></textarea>
          <input type="file" @change="load($event, j.id)"
        /></label>
      </div>
    </details>
  </section>
</template>
<style scoped>
/* 用相同位置对齐各方证据，小屏自动改为单列。 */
.strategy {
  display: grid;
  gap: 12px;
  min-width: 0;
  color: #163459;
}
.lineup,
.lineup div,
h3,
h4 {
  display: flex;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
  margin: 0;
}
.lineup {
  justify-content: space-between;
}
select {
  max-width: min(290px, 70vw);
}
svg {
  width: 17px;
  height: 17px;
  color: #3562da;
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(305px, 100%), 1fr));
  gap: 14px;
}
article,
.insight,
details {
  border-radius: 15px;
  padding: 18px;
  border: 1px solid #d9e4f4;
  overflow-wrap: anywhere;
  background: white;
  min-width: 0;
}
article {
  background: linear-gradient(155deg, #eef5ff, white 48%);
}
article:nth-child(even) {
  background: linear-gradient(155deg, #e4faf6, white 48%);
}
article:nth-child(even) svg,
.good {
  color: #007760;
}
h4 {
  font-size: 13px;
  font-weight: 600;
  color: #486284;
  margin: 16px 0 7px;
  border-top: 1px solid #dfe9f5;
  padding-top: 12px;
}
.insight {
  background: linear-gradient(120deg, #142e54, #12665f);
  color: white;
  font-size: 16px;
  line-height: 1.6;
}
.insight small {
  display: block;
  color: #a6e7dd;
}
small,
p {
  color: #536987;
  line-height: 1.6;
  overflow-wrap: anywhere;
  margin: 5px 0;
}
.warn,
[role="alert"] {
  color: #ab4500;
}
summary {
  cursor: pointer;
  font-weight: 600;
  color: #2452b2;
}
article details {
  padding: 8px 0;
  border: 0;
  font-size: 13px;
}
textarea,
input {
  width: 100%;
  margin: 8px 0;
}
</style>
