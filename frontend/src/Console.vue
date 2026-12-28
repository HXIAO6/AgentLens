<script setup lang="ts">
// 工作区授权、工具发现、运行观测相互独立，重新选择目录时清空此前授权
import { ref, computed, onMounted, watch } from "vue";
import {
  FolderOpen,
  Radio,
  Workflow,
  Play,
  FileText,
  RefreshCw,
  Box,
  ArrowRight,
} from "lucide-vue-next";
import { db, api, refresh, type Row } from "./state";
import { picked, localModels } from "./local";
import Live from "./Live.vue";
const config = ref<Row>({ servers: [] }),
  directory = ref(""),
  files = ref<Row[]>([]),
  selected = ref<string[]>([]);
const engine = ref("Ollama"),
  server = ref("metrics"),
  allowed = ref<string[]>([]),
  available = ref<Row[]>([]);
// 等待工具发现完成后才能开始本地任务，防止误以为已授权统计工具
const discovering = ref(false);
const panel = ref("任务编排"),
  loading = ref(false),
  testing = ref(false);
const input = ref("{}"),
  tool = ref(""),
  answer = ref(""),
  filter = ref("");
const goal = ref(
  "先读取规则与运行记录，调用统计工具计算各模型的通过率和成功任务平均耗时，推荐唯一达标模型。说明数字依据。",
);
const follow = ref(true),
  key = ref("");
const history = computed(() =>
  db.runs
    .filter((r) =>
      ["Codex", "自主规划", "dsh", "资料任务", "外部"].includes(r.source),
    )
    .filter((r) => !filter.value || r.source === filter.value),
);
const latest = computed(() =>
  follow.value ? history.value[0]?.id : key.value,
);
// 队列的展示顺序与“跟随最新任务”分开处理
const oldest = ref(false);
const byDate = computed(() =>
  oldest.value ? [...history.value].reverse() : history.value,
);
const chosen = computed(() =>
  files.value.filter((f) => selected.value.includes(f.path)),
);
function open(id: string) {
  follow.value = false;
  key.value = id;
  panel.value = "实时观测";
}
function clearFiles() {
  files.value = [];
  selected.value = [];
}
async function list() {
  const root = directory.value;
  clearFiles();
  const result = await api("desk/files", { directory: root });
  if (root === directory.value) {
    files.value = result;
    if (root === config.value.sample)
      // 仅预选随项目提供的两个样例，用户新放入的文件必须由本人勾选
      selected.value = result
        .map((f) => f.path)
        .filter((name) => ["criteria.md", "runs.csv"].includes(name));
  }
}
async function discover() {
  const name = server.value;
  available.value = [];
  allowed.value = [];
  answer.value = "";
  tool.value = "";
  discovering.value = true;
  let list: Row[];
  try {
    list = await api("desk/tools/" + encodeURIComponent(name));
  } finally {
    if (server.value === name) discovering.value = false;
  }
  if (server.value !== name) return;
  available.value = list;
  tool.value = list[0]?.name || "";
  if (name === "metrics" && list.some((t) => t.name === "evaluate_runs"))
    allowed.value = ["evaluate_runs"];
}
watch(tool, () => {
  answer.value = "";
  input.value = JSON.stringify(
    tool.value === "evaluate_runs"
      ? { csv_text: "model,status,latency_ms\nA,ok,110\nA,error,380" }
      : tool.value === "count_terms"
        ? { text: "AgentLens monitors agent tasks", term: "agent" }
        : {},
    null,
    2,
  );
});
async function test() {
  testing.value = true;
  answer.value = "";
  try {
    answer.value = await api("desk/try", {
      server: server.value,
      name: tool.value,
      arguments: JSON.parse(input.value),
    });
  } finally {
    testing.value = false;
  }
}
async function start() {
  const cloud = engine.value === "Codex";
  if (
    cloud &&
    !confirm(
      "将把所选文件的文字摘录与任务交给已登录的 Codex CLI 分析，可能使用账号额度。确认使用只读临时工作目录？",
    )
  )
    return;
  if (
    !cloud &&
    server.value !== "metrics" &&
    allowed.value.length &&
    !confirm("授权所选 MCP 服务接收本次材料，工具权限由该服务自身决定。继续？")
  )
    return;
  loading.value = true;
  try {
    const id = await api("desk/run", {
      directory: directory.value,
      files: chosen.value,
      model: picked.value,
      engine: engine.value,
      prompt: goal.value,
      server: server.value,
      tools: allowed.value,
      confirm: cloud,
    });
    await refresh();
    filter.value = "";
    open(id);
  } finally {
    loading.value = false;
  }
}
onMounted(async () => {
  if (location.hash.startsWith("#live")) {
    panel.value = "实时观测";
    const field = location.hash.split("/")[1];
    if (field === "Codex") filter.value = "Codex";
    else if (field && /^[a-z0-9-]+$/.test(field)) open(field);
  }
  config.value = await api("desk");
  directory.value = config.value.sample;
  await list();
  await discover();
});
</script>
<template>
  <div class="studio">
    <div class="row tabs">
      <button
        v-for="(label, i) in ['任务编排', 'MCP 工具', '实时观测']"
        :class="{ here: panel === label }"
        @click="panel = label"
      >
        <component :is="[Workflow, Box, Radio][i]" />{{ label }}
      </button>
    </div>
    <div v-if="panel === '任务编排'" class="two">
      <article>
        <div class="between">
          <h3 class="row"><FolderOpen />授权本地目录</h3>
          <button
            class="link"
            @click="
              directory = config.sample;
              list();
            "
          >
            使用示例
          </button>
        </div>
        <p>输入完整目录，只读列出候选文件。仅勾选的文件参与本次分析。</p>
        <div class="row dir">
          <input
            aria-label="目录"
            v-model.trim="directory"
            @input="clearFiles"
            @keyup.enter="list"
          /><button @click="list" :disabled="!directory">
            <RefreshCw />扫描
          </button>
        </div>
        <div class="between section">
          <b>文件清单 · {{ files.length }}</b
          ><small>已选 {{ chosen.length }} / 5</small>
        </div>
        <div class="filebox">
          <label v-for="f in files" :key="f.path"
            ><input
              type="checkbox"
              :value="f.path"
              v-model="selected"
              :disabled="selected.length >= 5 && !selected.includes(f.path)"
            /><FileText /><span>{{ f.path }}</span
            ><small>{{ (f.size / 1024).toFixed(1) }} KB</small></label
          >
          <p v-if="!files.length">请扫描目录或选择其他文件夹。</p>
        </div>
        <p>
          支持 PDF、Word、Excel、CSV、文本与部分源文件。最多列出 200
          个文件，每份提取前 4000 字符；PDF 取前 3 页，Excel 取首表前 100 行、24
          列。
        </p>
        <div class="hint">
          首次体验可使用附带的合成数据，按规则筛选符合通过率与延迟要求的模型。
        </div>
      </article>
      <article>
        <h3>选择执行器</h3>
        <div class="row engines">
          <button
            v-for="k in ['Ollama', 'Codex']"
            :class="{ chosen: engine === k }"
            @click="engine = k"
          >
            {{ k === "Ollama" ? "本地自主规划" : "Codex CLI" }}
          </button>
        </div>
        <template v-if="engine === 'Ollama'">
          <select v-model="picked" aria-label="规划模型">
            <option v-for="m in localModels" :value="m.name">
              {{ m.name }}
            </option>
          </select>
          <p>规划器按任务生成步骤，根据工具反馈执行，失败后可修订一次。</p>
          <div class="between">
            <b>授权 MCP 工具 · {{ server }}</b
            ><button class="link" @click="panel = 'MCP 工具'">
              管理服务 <ArrowRight />
            </button>
          </div>
          <div class="row checks">
            <label v-for="item in available"
              ><input type="checkbox" :value="item.name" v-model="allowed" />{{
                item.name
              }}</label
            ><small v-if="!available.length">{{
              discovering ? "正在发现工具…" : "当前只可读取已选文件"
            }}</small>
          </div>
        </template>
        <p v-else class="hint">
          {{
            config.codex
              ? "已检测到 Codex CLI。将为所选文件创建临时文本副本，交由 Codex 进行只读分析。会使用当前账号额度，请勿选择敏感文件。"
              : "未检测到 Codex CLI，请检查本机安装。"
          }}
          使用专用 MCP 列出和读取已选摘录、统计运行 CSV，不加载自定义服务。
        </p>
        <label class="section">任务目标</label
        ><textarea aria-label="任务目标" v-model="goal" maxlength="1500" />
        <div class="between">
          <small>轨迹会保存在本机，可能含文件摘录</small
          ><button
            class="primary"
            @click="start"
            :disabled="
              loading ||
              !goal.trim() ||
              !chosen.length ||
              (engine === 'Ollama' ? !picked || discovering : !config.codex)
            "
          >
            <Play />{{ loading ? "提交中" : "开始执行" }}
          </button>
        </div>
      </article>
    </div>
    <div v-else-if="panel === 'MCP 工具'" class="two">
      <article>
        <h3>服务与工具发现</h3>
        <p>只加载本机登记的标准输入输出服务。内置 metrics 在独立进程中执行。</p>
        <div class="row">
          <select v-model="server" @change="discover">
            <option v-for="s in config.servers">{{ s }}</option></select
          ><button @click="discover"><RefreshCw />重新发现</button>
        </div>
        <button
          v-for="item in available"
          class="entry"
          :class="{ chosen: tool === item.name }"
          @click="tool = item.name"
        >
          <b>{{ item.name }}</b><small>{{ item.description }}</small>
        </button>
        <p>
          新服务可配置在 data/mcp.json。服务进程具有本机权限，只登记可信工具。
        </p>
      </article>
      <article>
        <h3>独立试调用 · {{ tool }}</h3>
        <details class="section">
          <summary>参数规范</summary>
          <pre>{{ available.find((t) => t.name === tool)?.schema }}</pre>
        </details>
        <textarea aria-label="输入参数" v-model="input" /><button
          class="primary"
          :disabled="!tool || testing"
          @click="test"
        >
          <Play />调用工具
        </button>
        <pre v-if="answer">{{ answer }}</pre>
      </article>
    </div>
    <div class="monitor" v-else>
      <article class="history">
        <div class="between">
          <h3>运行队列</h3>
          <button class="link" title="刷新" @click="refresh">
            <RefreshCw />
          </button>
        </div>
        <select v-model="filter" @change="follow = true" aria-label="来源">
          <option value="">全部执行器</option>
          <option v-for="k in ['Codex', '自主规划', 'dsh', '资料任务', '外部']">
            {{ k }}
          </option>
        </select>
        <select v-model="oldest" aria-label="队列时间排序">
          <option :value="false">最新执行优先</option>
          <option :value="true">最早执行优先</option>
        </select>
        <label class="row checks"
          ><input type="checkbox" v-model="follow" />跟随最新任务</label
        >
        <button
          v-for="r in byDate"
          class="entry"
          :class="{ chosen: r.id === latest }"
          @click="open(r.id)"
        >
          <b>{{ r.source }} · {{ r.status }}</b
          ><span class="cut">{{ r.prompt }}</span
          ><small>{{ r.date.slice(5, 19).replace("T", " ") }}</small>
        </button>
        <p v-if="!history.length">等待新任务或外部事件…</p>
      </article>
      <Live v-if="latest" :key="latest" :id="latest" />
      <article v-else>
        <h3>正在监听</h3>
        <p>当前筛选下没有任务。提交新任务后将自动打开轨迹。</p>
      </article>
    </div>
  </div>
</template>
<style scoped>
/* 控制区和观察区采用不同宽度，窄屏优先显示当前轨迹 */
.studio article {
  margin-top: 0;
  min-width: 0;
}
.tabs {
  gap: 6px;
  margin-bottom: 18px;
  border-bottom: 1px solid #dbe4f0;
}
.tabs button {
  background: transparent;
  border: 0;
  border-radius: 0;
  padding: 12px 18px;
  color: #61718d;
}
.tabs button.here {
  color: #315ce2;
  border-bottom: 3px solid #426aff;
  font-weight: 600;
}
.two,
.monitor {
  display: grid;
  gap: 18px;
  grid-template-columns: 1fr 1fr;
  align-items: start;
}
.monitor {
  grid-template-columns: 258px minmax(0, 1fr);
}
.studio h3 svg {
  color: #4164e9;
}
.dir input {
  flex: 1;
}
.section {
  display: flex;
  margin: 22px 0 11px;
  font-weight: 600;
}
details.section {
  display: block;
}
.filebox {
  max-height: 320px;
  overflow: auto;
}
.filebox label {
  padding: 14px 0;
  border-bottom: 1px solid #edf1f8;
  cursor: pointer;
}
.filebox span {
  flex: 1;
  overflow-wrap: anywhere;
}
.filebox svg {
  color: #6588ec;
}
.hint {
  padding: 15px;
  line-height: 1.8;
  color: #436296;
  background: #eef5ff;
  border-radius: 10px;
  font-size: 13px;
}
.engines,
.checks {
  margin: 15px 0;
}
.engines button {
  flex: 1;
  padding: 12px;
}
textarea {
  width: 100%;
  margin-bottom: 14px;
  height: 118px;
  line-height: 1.7;
}
.entry {
  display: grid;
  width: 100%;
  text-align: left;
  justify-content: stretch;
  grid-template-columns: minmax(0, 1fr);
  gap: 7px;
  white-space: normal;
  margin-top: 10px;
  padding: 14px;
  line-height: 1.55;
}
.entry small {
  font-size: 12px;
}
.chosen {
  color: #315ae3;
  background: #eff5ff;
  border-color: #abc3ff;
}
.history {
  max-height: 74vh;
  overflow: auto;
  padding: 15px;
}
.history select {
  margin-top: 13px;
  width: 100%;
}
@media (max-width: 1050px) {
  .two,
  .monitor {
    grid-template-columns: 1fr;
  }
  .history {
    max-height: 230px;
    grid-row: 2;
  }
  .tabs button {
    padding: 9px;
  }
}
</style>
