<script setup lang="ts">
// 开启开关只加载本机连接列表。固定预览后还需主动确认，轮询和新事件都不会触发扣费。
import { computed, ref, watch, onUnmounted } from "vue";
import { Sparkles } from "lucide-vue-next";
import { api, type Row } from "./state";
import { snapshot, type Boundary } from "./observeSecurity.ts";
const props = defineProps<{ scope: Boundary; steps: Row[] }>();
const emit = defineEmits<{ locate: [id: number] }>();
const enabled = ref(false),
  models = ref<Row[]>([]),
  model = ref(""),
  error = ref(""),
  loading = ref(false),
  sending = ref(false);
const preview = ref<ReturnType<typeof snapshot>>(),
  result = ref<Row>();
const selected = computed(() => models.value.find((a) => a.id === model.value));
let version = 0;
// 每个片段只包含一个任务，允许历史回看时选择更早的调用，预览后固定内容。
const windowId = ref(0);
const slices = computed(() => {
  const groups: Row[][] = [];
  for (const step of props.steps) {
    const tail = groups.at(-1);
    if (!tail || tail[0].task !== step.task || tail.length === 40)
      groups.push([step]);
    else tail.push(step);
  }
  return groups.reverse();
});
const current = computed(() =>
  snapshot(
    windowId.value
      ? slices.value.find((group) => group[0].id === windowId.value) || []
      : props.steps,
    props.scope,
  ),
);
watch(windowId, reset);
const stale = computed(
  () =>
    preview.value &&
    JSON.stringify(preview.value) !== JSON.stringify(current.value),
);
function reset() {
  version++;
  preview.value = undefined;
  result.value = undefined;
  error.value = "";
  sending.value = false;
}
watch([model, () => props.scope], reset, { deep: true });
onUnmounted(() => version++);
watch(enabled, async (on) => {
  reset();
  if (!on) return;
  models.value = [];
  const token = version;
  loading.value = true;
  try {
    const list = await api("observe/audit/models");
    if (token !== version) return;
    models.value = list;
    model.value =
      list.find((a: Row) => a.id === model.value)?.id ||
      list.find((a: Row) => a.model.includes("deepseek"))?.id ||
      list[0]?.id ||
      "";
  } catch (e) {
    if (token === version)
      error.value =
        (e as Error).message === "Not Found"
          ? "当前后端尚未支持审计，请重启项目。"
          : "读取模型失败，请重新开启审计。";
  } finally {
    loading.value = false;
  }
});
function freeze() {
  reset();
  preview.value = current.value;
}
async function submit() {
  const target = selected.value;
  if (
    !enabled.value ||
    !target ||
    !preview.value ||
    sending.value ||
    result.value
  )
    return;
  const token = ++version;
  sending.value = true;
  error.value = "";
  try {
    const outcome = await api("observe/audit", {
      confirmed: true,
      agent: target.id,
      model: target.model,
      endpoint: target.endpoint,
      snapshot: preview.value,
    });
    if (token === version) result.value = outcome;
  } catch (e) {
    if (token === version) error.value = (e as Error).message;
  } finally {
    if (token === version) sending.value = false;
  }
}
</script>
<template>
  <section class="audit">
    <div class="audit-title">
      <strong><Sparkles /> AI 语义安全审计</strong
      ><label
        ><input type="checkbox" v-model="enabled" />
        {{ enabled ? "已开启" : "开启云端审计" }}</label
      >
    </div>
    <small v-if="!enabled"
      >默认关闭。只在确认后发送一次脱敏摘要，关闭后仍有本地规则预警。</small
    >
    <template v-else>
      <p v-if="loading">读取本机配置中…</p>
      <p v-else-if="!models.length && !error">
        请在智能体配置中添加带密钥的 HTTPS 云端模型。
      </p>
      <template v-else-if="models.length">
        <div class="controls">
          <select v-model="model" aria-label="审计模型" :disabled="sending">
            <option v-for="a in models" :value="a.id">
              {{ a.name }} · {{ a.model }}
            </option>
          </select>
          <select
            v-if="slices.length > 1"
            v-model="windowId"
            aria-label="审计范围"
            :disabled="sending"
          >
            <option :value="0">最近任务 · 最后 40 次以内</option>
            <option v-for="group in slices" :value="group[0].id">
              #{{ group[0].id }} 至 #{{ group.at(-1)?.id }} ·
              {{ group.length }} 次
            </option>
          </select>
          <button :disabled="!current.steps.length || sending" @click="freeze">
            {{ preview ? "更新摘要" : "预览摘要" }}
          </button>
        </div>
        <small
          >只审计选中的任务片段，最多 40
          次请求。不会发送聊天、命令、网址、文件名、正文或工具输出。</small
        >
        <p v-if="!current.steps.length">等待工具调用后即可预览。</p>
        <div v-if="preview && selected" class="snapshot">
          <strong
            >{{ preview.task }} · {{ preview.steps.length }} 次请求 · #{{
              preview.steps[0].id
            }}
            至 #{{ preview.steps.at(-1)?.id }}</strong
          >
          <small
            >接收服务 · {{ selected.endpoint }} · {{ selected.model }}</small
          >
          <!-- 先给出易读的预览，完整的发送字段可展开核对。 -->
          <div class="audit-steps">
            <div v-for="s in preview.steps" :key="s.id">
              <b>#{{ s.id }}</b
              ><span
                >{{ s.action }} ·
                {{ s.area === "未知" ? "区域未知" : s.area }}</span
              >
              <span>{{ s.result }}</span><span>{{ s.flags.join("、") }}</span>
            </div>
          </div>
          <details>
            <summary>查看将发送的全部事件字段</summary>
            <pre>{{ JSON.stringify(preview, null, 2) }}</pre>
          </details>
          <p v-if="stale">
            观测记录已变化，下方仅对应预览时的快照。可更新摘要。
          </p>
          <div v-if="!result" class="controls">
            <button class="primary" :disabled="sending" @click="submit">
              {{ sending ? "审计中…" : "确认发送并审计一次" }}
            </button>
            <small>按云端接口计费。关闭开关不能撤回已发送的请求。</small>
          </div>
          <template v-else>
            <strong
              >AI 提示 {{ result.findings.length }} 条
              {{
                result.tokens != null
                  ? " · " + result.tokens.toLocaleString() + " Token"
                  : ""
              }}</strong
            >
            <p v-if="!result.findings.length">
              本次摘要未发现明确线索，不代表整个任务安全。
            </p>
            <article v-for="f in result.findings">
              <b>{{ f.category }}</b>
              <p>{{ f.reason }}</p>
              <p>建议 · {{ f.advice }}</p>
              <button v-for="id in f.evidence" @click="emit('locate', id)">
                查看 #{{ id }}
              </button>
            </article>
            <small
              >AI
              意见单独展示，不改变本地规则结果。关闭或切换会话后清除。</small
            >
          </template>
        </div>
      </template>
      <p v-if="error" role="alert">{{ error }}</p>
    </template>
  </section>
</template>
<style scoped>
/* 将云端操作与本地结果分区，确认按钮始终紧邻发送范围。 */
.audit {
  margin: 18px 0 24px;
  padding: 16px 18px;
  background: linear-gradient(115deg, #f1f4ff, #f2fafb);
  border: 1px solid #dae5f7;
  border-radius: 14px;
  overflow-wrap: anywhere;
  min-width: 0;
}
.audit-title,
.audit-title strong,
label,
.controls {
  display: flex;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
}
.audit-title {
  justify-content: space-between;
  margin-bottom: 6px;
}
.audit-title strong {
  color: #28459a;
}
input {
  width: 17px;
  height: 17px;
  accent-color: #355bc1;
}
select {
  width: auto;
  max-width: 100%;
}
.controls {
  margin: 12px 0;
}
.snapshot {
  margin-top: 12px;
  background: white;
  border-radius: 10px;
  padding: 14px;
  min-width: 0;
}
.snapshot small {
  display: block;
  margin: 6px 0;
}
.audit-steps {
  max-height: 170px;
  overflow: auto;
}
.audit-steps div {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin: 6px 0;
  color: #486280;
  font-size: 13px;
}
.audit-steps span:last-child {
  color: #995215;
}
details {
  margin: 12px 0;
}
summary {
  cursor: pointer;
  color: #2956bd;
}
pre {
  max-height: 220px;
  overflow: auto;
  background: #f4f7fb;
  padding: 10px;
  white-space: pre-wrap;
}
article {
  border-top: 1px solid #dfe6f0;
  padding: 12px 0;
  margin-top: 8px;
}
article button {
  padding: 6px;
  margin: 0 6px 4px 0;
}
[role="alert"] {
  color: #a74314;
}
</style>
