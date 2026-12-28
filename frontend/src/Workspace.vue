<script setup lang="ts">
// 资料任务、外部事件使用相同的轨迹查看器。附件只随本次请求发送
import { ref, computed } from "vue";
import {
  FileText,
  Radio,
  Play,
  RefreshCw,
  FileInput,
  ArrowUpRight,
} from "lucide-vue-next";
import { db, show, api, refresh, say, busy, page } from "./state";
import { localModels, picked, scan, scanning } from "./local";
const engine = ref("Crossref");
const file = ref<File>(),
  logs = ref<File>(),
  query = ref(""),
  pages = ref("1-3"),
  format = ref("Codex"),
  saving = ref(false);
const task = ref(
  "提炼材料中的三个要点，标明页码；如有检索结果，另列相关论文及仍需核实的问题。",
);
// 任务按执行时间筛选，时间与来源一起显示
const oldest = ref(false);
const recent = computed(() => {
  const list = db.runs.filter((r) =>
    ["资料任务", "Codex", "dsh"].includes(r.source),
  );
  return (oldest.value ? list.reverse() : list).slice(0, 8);
});
function choose(e: Event, isLog = false) {
  const pickedFile = (e.target as HTMLInputElement).files?.[0];
  if (isLog) logs.value = pickedFile;
  else file.value = pickedFile;
}
async function submit() {
  if (saving.value) return;
  saving.value = true;
  try {
    let content = "";
    const input = file.value;
    if (input) {
      if (input.size > 16 * 1024 * 1024 || !input.size)
        throw Error("文件须在 16 MB 内且不能为空");
      content = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(",")[1]);
        reader.onerror = () => reject(Error("读取文件失败"));
        reader.readAsDataURL(input);
      });
    }
    const id = await api("research", {
      model: picked.value,
      engine: engine.value,
      prompt: task.value,
      query: query.value.trim(),
      pages: pages.value,
      filename: input?.name || "",
      content,
    });
    await refresh();
    if (page.value === 9) show("执行轨迹", { id });
  } finally {
    saving.value = false;
  }
}
async function ingest() {
  if (!logs.value || saving.value) return;
  saving.value = true;
  try {
    if (logs.value.size > 2700000) throw Error("日志请控制在 2.7 MB 内");
    const records = (await logs.value.text())
      .split(/\r?\n/)
      .filter((s) => s.trim())
      .map((s) => JSON.parse(s));
    const id = await api("feed", {
      source: format.value,
      label: format.value + " 事件回放",
      records,
      final: true,
    });
    await refresh();
    if (page.value === 9) show("执行轨迹", { id });
  } finally {
    saving.value = false;
  }
}
async function sync() {
  await refresh();
  say("已刷新任务");
}
</script>
<template>
  <div class="workarea">
    <article>
      <div class="between">
        <h3 class="row"><FileText />资料分析与报告</h3>
        <button class="link" @click="scan" :disabled="scanning">
          <RefreshCw />检测模型
        </button>
      </div>
      <p>
        选择文件或输入公开检索词，由本机 Ollama 分析资料。任务结束后可下载
        Markdown 报告。
      </p>
      <label
        >本机模型<select v-model="picked">
          <option v-for="m in localModels" :value="m.name">{{ m.name }}</option>
        </select></label
      >
      <label
        >授权文件 · 选填<input
          type="file"
          accept=".pdf,.md,.txt,.csv"
          @change="choose($event)"
      /></label>
      <label v-if="file?.name.toLowerCase().endsWith('.pdf')"
        >阅读页码<input v-model="pages" placeholder="1-3 或 2,5"
      /></label>
      <small
        >文字版 PDF 最多 6 页，或 UTF-8 文本。最多提取约 3500
        字，摘录随轨迹保存在本地。</small
      >
      <label
        >检索服务<select v-model="engine">
          <option value="Crossref">Crossref · 学术文献</option>
          <option value="Brave">Brave · 网页搜索（需密钥）</option>
        </select></label
      ><label
        >公开检索词 · 选填<input
          v-model="query"
          maxlength="140"
          placeholder="例如 AI agent evaluation"
      /></label>
      <small
        >仅发送检索词，留空不联网。{{
          engine === "Crossref"
            ? "返回论文题名和 DOI。"
            : "返回网页摘要和网址，需配置 BRAVE_SEARCH_API_KEY，可能计费。"
        }}</small
      >
      <label>任务目标<textarea v-model="task" maxlength="1200" /></label>
      <div class="between">
        <small>{{
          !picked
            ? "请启动 Ollama"
            : !file && !query.trim()
              ? "请先提供文件或关键词"
              : "可查看执行进度与工具结果"
        }}</small>
        <button
          class="primary"
          :disabled="
            saving || !picked || !task.trim() || (!file && !query.trim())
          "
          @click="submit"
        >
          <Play />开始分析
        </button>
      </div>
    </article>
    <div>
      <article>
        <h3 class="row"><Radio />外部智能体接入</h3>
        <p>
          导入 Codex CLI 或 dsh 的结构化事件，一行一个 JSON
          对象。仅观察工具与回合状态，不执行日志中的命令。
        </p>
        <label
          >事件格式<select v-model="format">
            <option>Codex</option>
            <option>dsh</option>
          </select></label
        >
        <input
          type="file"
          accept=".jsonl,.ndjson"
          @change="choose($event, true)"
        />
        <div class="between pad">
          <small>仅选已脱敏日志 · 最多 2.7 MB</small
          ><button @click="ingest" :disabled="saving || !logs">
            <FileInput />导入事件
          </button>
        </div>
        <details>
          <summary>如何实时接入？</summary>
          <p>
            将已授权的 Codex CLI JSONL 事件管道传给 scripts/agentlens.py
            --stream Codex。dsh 需通过 SDK 提供会话事件。详见项目
            README。此处只接收明确传入的数据。
          </p>
        </details>
      </article>
      <article>
        <div class="between">
          <h3>任务记录</h3>
          <button class="link" @click="sync"><RefreshCw />刷新</button>
        </div>
        <select aria-label="任务记录排序" v-model="oldest">
          <option :value="false">最新 8 条</option>
          <option :value="true">最早 8 条</option>
        </select>
        <p v-if="!recent.length">
          首次提交后可在这里回看，也可在运行记录中按来源筛选。
        </p>
        <button
          class="workrow"
          v-for="r in recent"
          :key="r.id"
          @click="show('执行轨迹', r)"
        >
          <span class="cut"
            >{{ r.date.slice(5, 19).replace("T", " ") }}　{{ r.prompt }}</span
          ><small>{{ r.source }} · {{ busy(r) ? "处理中" : r.status }}</small
          ><ArrowUpRight />
        </button>
      </article>
    </div>
  </div>
</template>
<style scoped>
/* 双栏分开任务执行与外部观测，窄屏保持先执行后回看的顺序 */
.workarea {
  display: grid;
  grid-template-columns: 1.24fr 1fr;
  gap: 18px;
  align-items: start;
}
.workarea > div {
  min-width: 0;
}
.workarea label {
  margin: 17px 0 9px;
  display: grid;
  gap: 8px;
  font-weight: 600;
  font-size: 13px;
}
.workarea input,
.workarea select,
.workarea textarea {
  width: 100%;
  font-weight: 400;
}
.workarea h3 svg {
  color: #375fe8;
}
.workarea small {
  font-size: 12px;
  line-height: 1.7;
}
.workrow {
  padding: 14px 0;
  justify-content: space-between;
  width: 100%;
  border: none;
  border-bottom: 1px solid #edf0f6;
  border-radius: 0;
}
.workrow span {
  flex: 1;
  text-align: left;
}
.workrow small {
  flex-shrink: 0;
}
@media (max-width: 1080px) {
  .workarea {
    grid-template-columns: 1fr;
  }
}
</style>
