<script setup lang="ts">
// 与导航共用入口名称，保持旧链接和记录可用
import { observationTitle } from "./navigation";
// 心跳仅在版本变化时同步事件。回放和页面筛选不会干预后台采集
import { nextTick, computed, ref, onMounted, onUnmounted, watch } from "vue";
import {
  Radio,
  Timer,
  ListFilter,
  Play,
  Pause,
  Square,
  Files,
  Terminal,
  Clock3,
  ShieldAlert,
  Download,
  ChevronRight,
  History,
} from "lucide-vue-next";
import { api, go, say, type Row } from "./state";
import "./observer.css";
import RunHealth from "./RunHealth.vue";
import { jump } from "./runHealth";
import SecurityPanel from "./SecurityPanel.vue";
import { tasks, type Boundary } from "./observeSecurity.ts";
import ObservationPanels from "./ObservationPanels.vue";
import { analyzeObservation } from "./observeAnalysis";
import SessionPicker from "./SessionPicker.vue";
// 历史页只展示明确选中的已结束会话，避免误操作正在采集的项目
const props = defineProps<{ historyOnly: boolean }>();
const meta = ref<Row>({ history: [] }),
  run = ref<Row>(),
  sources = ref<Row>({ sessions: [] });
// 观测选择、历史页、事件页分别保存，避免控制到其他会话
const directory = ref(""),
  label = ref(""),
  archive = ref(props.historyOnly),
  historyPage = ref(1),
  part = ref(1),
  marked = ref<string[]>([]);
const past = computed<Row[]>(() =>
  meta.value.history.filter((r: Row) => !r.state),
);
async function clearHistory() {
  if (
    !marked.value.length ||
    !confirm(
      "永久删除选中的 " +
        marked.value.length +
        " 段本地观测历史和源码差异？相关行为对比将缺少这份轨迹。原项目和智能体日志会保留。",
    )
  )
    return;
  await api("observe/clear", marked.value);
  if (marked.value.includes(key.value)) key.value = "";
  marked.value = [];
  reset();
  await poll();
}
const key = ref(""),
  sid = ref(""),
  recent = ref(false),
  failed = ref(""),
  panel = ref(false),
  working = ref(false);
const search = ref(""),
  tab = ref("全部"),
  selected = ref(0),
  cursor = ref(-1),
  playing = ref(false);
let timer: number,
  replay: number,
  request = 0;
const fmt = (v: number) =>
  new Date(v * 1000).toLocaleTimeString("zh-CN", { hour12: false });
const date = (v: number) =>
  new Date(v * 1000).toLocaleDateString("zh-CN") + " " + fmt(v);
// 回放期间冻结当前观测，避免新请求挤走正在查看的步骤
const replayRows = ref<Row[]>([]);
const dataset = computed<Row[]>(() =>
  // 按源时间排列迟到的工具事件，保留原始编号用于关联
  cursor.value >= 0
    ? replayRows.value
    : [...(run.value?.events || [])].sort((a, b) => a.ts - b.ts || a.id - b.id),
);
const events = computed(() =>
  cursor.value < 0 ? dataset.value : dataset.value.slice(0, cursor.value),
);
const tools = computed(() => events.value.filter((e) => e.kind === "tool"));
// 同一次调用的返回也使用请求动作名称，避免一整列只有 exec
const requestByKey = computed(
  () => new Map(tools.value.map((e) => [e.key, e])),
);
function action(e: Row) {
  const fallback: Record<string, string> = {
    exec: "执行脚本",
    exec_command: "运行终端命令",
    apply_patch: "应用补丁",
    wait: "等待后台任务",
    view_image: "查看截图",
  };
  const name = e.action || fallback[e.title] || e.title;
  if (e.refs?.length && !name.includes(" · "))
    return name + " · " + e.refs[0].split("/").at(-1);
  return name;
}
const files = computed(() => events.value.filter((e) => e.kind === "file"));
// 跨存储页汇总。仅限制界面同时绘制的条数，搜索与回放仍覆盖整个观测。
// 仅在本机按用户勾选的任务边界重新分析。
// 选择观测后重新建立边界，不跨会话沿用用户的任务授权。
const boundary = ref<Boundary>({ task: "通用开发", ...tasks["通用开发"] });
watch(
  () => run.value?.id,
  () => {
    boundary.value = { task: "通用开发", ...tasks["通用开发"] };
  },
);
const insight = computed(() =>
  analyzeObservation(events.value, boundary.value),
);
const mode = ref("时间线"),
  limit = ref(100);
function switchMode(name: string) {
  mode.value = name;
  if (name !== "时间线") pause();
}
async function locate(id: number) {
  pause();
  mode.value = "时间线";
  tab.value =
    events.value.find((e) => e.id === id)?.kind === "usage" ? "用量" : "全部";
  search.value = "";
  await nextTick();
  limit.value = Math.max(100, list.value.findIndex((e) => e.id === id) + 1);
  selected.value = id;
  await nextTick();
  logBox.value?.querySelector(".current")?.scrollIntoView({ block: "nearest" });
}
// 按实际公开接口计数，包装脚本的内部动作不额外计为一次独立请求
const groups = computed(() => {
  const totals = new Map<string, number>();
  for (const e of tools.value)
    totals.set(e.title, (totals.get(e.title) || 0) + 1);
  return [...totals].sort((a, b) => b[1] - a[1]);
});
const logBox = ref<HTMLElement>();
function follow() {
  selected.value = 0;
  logBox.value?.scrollTo({ top: 0 });
}
// 卡片按独立路径统计文件，时间线则保留同一文件的每次变更。
const stats = computed(
  () =>
    [
      [
        Terminal,
        "工具调用",
        tools.value.length,
        "工具",
        tools.value.length
          ? "已收到 " + insight.value.paired + " 次返回"
          : "智能体发起的请求",
      ],
      [
        Files,
        "变更文件",
        new Set(files.value.map((e) => e.path)).size,
        "文件",
        files.value.length
          ? "共 " + files.value.length + " 次变化 · 按路径去重"
          : "新增、修改、删除或重命名",
      ],
      // 行为异常合并到安全线索，四张卡片直接进入对应明细。
      [
        ShieldAlert,
        "安全线索",
        insight.value.findings.length,
        "安全分析",
        "高风险 " +
          insight.value.findings.filter((r) => r.level === "高").length +
          " 条 · 仅预警",
      ],
      [
        Timer,
        "累计 Token",
        (
          insight.value.samples.at(-1)?.total ?? run.value?.total
        )?.toLocaleString() ?? "—",
        "资源消耗",
        "客户端累计上报 · 查看分时用量",
      ],
    ] as const,
);
const views = [
  ["时间线", "执行轨迹", Clock3],
  ["安全分析", "安全分析", ShieldAlert],
  ["资源消耗", "资源消耗", Timer],
] as const;
const filters: Record<string, string> = {
  全部: "全部事件",
  工具: "工具调用",
  文件: "文件变更",
  返回: "工具返回",
  用量: "用量记录",
};
function openStat(target: string) {
  if (target === "安全分析" || target === "资源消耗") {
    switchMode(target);
    return;
  }
  const same = mode.value === "时间线" && tab.value === target;
  switchMode("时间线");
  search.value = "";
  tab.value = same ? "全部" : target;
  follow();
}
const types: Record<string, string> = {
  usage: "用量",
  task: "任务",
  system: "观测",
  tool: "工具",
  file: "文件",
  result: "返回",
};
// 轨迹只突出已命中的异常或风险，普通联网和提示不标成高风险。
const flagged = computed(
  () =>
    new Set(
      insight.value.findings.filter((r) => r.level !== "提示").map((r) => r.id),
    ),
);

// 同步展示任务约束产生的动态预警，避免定位后只看到原始命令。
const focusRisks = computed(() =>
  insight.value.findings.filter((r) => r.ids.includes(focus.value?.id)),
);
const list = computed(() =>
  events.value
    .filter(
      (e) =>
        // 全部事件包含用量，避免点开用量后发现记录在全部中消失。
        (tab.value === "全部" || types[e.kind] === tab.value) &&
        [e.title, e.path, e.tool, e.action, e.alert, ...(e.refs || [])]
          .join(" ")
          .toLowerCase()
          .includes(search.value.toLowerCase()),
    )
    .slice()
    .reverse(),
);
const focus = computed(
  // 回填时工作区基线晚于历史动作，自动跟随应优先落到有效操作。
  () =>
    list.value.find((e) => e.id === selected.value) ||
    (list.value[0]?.title === "建立工作区基线" ? list.value[1] : null) ||
    list.value[0],
);
const related = computed(() =>
  focus.value?.key
    ? events.value.filter(
        (e) => e.key === focus.value.key && e.id !== focus.value.id,
      )
    : [],
);
const live = computed(
  () => !!meta.value.active && meta.value.active === run.value?.id,
);
// 接入时的索引只作为对照，不能算作文件修改。
const waiting = computed(
  () =>
    live.value &&
    cursor.value < 0 &&
    !failed.value &&
    !meta.value.error &&
    meta.value.state === "采集中" &&
    events.value.every((e) => e.kind === "system"),
);
const title = (e: Row) =>
  e.title === "建立工作区基线"
    ? "已记录文件初始状态"
    : e.kind === "usage" && e.total != null
      ? "累计用量 · " + e.total.toLocaleString() + " Token"
      : e.kind === "file"
        ? e.title + " · " + e.path
        : e.kind === "result"
          ? (requestByKey.value.has(e.key)
              ? action(requestByKey.value.get(e.key)!)
              : e.tool === "exec"
                ? "执行脚本"
                : e.tool || "工具") +
            " · " +
            e.title
          : action(e);
// 当前会话的名称另在下方切换按钮中展示
const detected = computed(() =>
  (sources.value.providers || [])
    .filter((r: Row) => r.detected)
    .map((r: Row) => r.name)
    .join(" · "),
);
const loading = ref(false);
async function discover() {
  loading.value = true;
  try {
    sources.value = await api("observe/sessions");
  } finally {
    loading.value = false;
  }
}
// 名称与目录取自用户点击的同一行，刷新排序不改变目标
function startSession(s: Row) {
  sid.value = s.id;
  directory.value = s.directory;
  label.value = s.name;
  recent.value = !!s.recent;
  return change("start");
}
async function poll() {
  const n = ++request;
  try {
    const data = await api(
      "observe/state?key=" +
        key.value +
        "&page=" +
        historyPage.value +
        "&part=" +
        part.value +
        "&after=" +
        (run.value?.id && (!key.value || run.value.id === key.value)
          ? run.value.events.length
          : 0) +
        "&version=" +
        encodeURIComponent(meta.value.version || ""),
    );
    if (n !== request) return;
    // 后端无活动会话时会返回最近的历史记录，实时页不能把它当作当前观测
    if (!props.historyOnly && !data.active) {
      if (run.value) reset();
      run.value = undefined;
    } else if ("run" in data) {
      if (run.value?.id !== data.run?.id) reset();
      // 若后台切换到另一场观测，必须从头读取，不能拼接旧会话。
      if (data.run?.offset && run.value?.id !== data.run.id) {
        run.value = undefined;
        meta.value.version = "";
        return;
      }
      if (data.run?.offset)
        data.run.events = [
          ...run.value!.events.slice(0, data.run.offset),
          ...data.run.events,
        ];
      run.value = data.run;
    }
    meta.value = data;
    historyPage.value = data.page || 1;
    part.value = data.part || 1;
    failed.value = "";
  } catch {
    if (n === request)
      failed.value = "连接中断，正在重连。请确认已启动新版服务。";
  }
}
function pause() {
  clearInterval(replay);
  playing.value = false;
}
function reset() {
  mode.value = "时间线";
  limit.value = 100;
  pause();
  cursor.value = -1;
  replayRows.value = [];
  selected.value = 0;
  tab.value = "全部";
  search.value = "";
}
function choose(id: string) {
  reset();
  key.value = id;
  part.value = 1;
  archive.value = false;
  poll();
}
function controlReplay() {
  if (playing.value) {
    pause();
    return;
  }
  if (cursor.value < 0 || cursor.value >= dataset.value.length) {
    reset();
    replayRows.value = [...dataset.value];
    cursor.value = 0;
  }
  playing.value = true;
  const step = () => {
    cursor.value++;
    selected.value = 0;
    if (cursor.value >= dataset.value.length) pause();
  };
  replay = window.setInterval(step, 950);
  step();
}
async function change(op: string) {
  if (op === "stop" && !confirm("结束本次观测并保留历史？智能体仍将继续运行。"))
    return;
  if (
    op === "start" &&
    meta.value.current?.some((h: Row) => h.directory === directory.value) &&
    !confirm(
      "已有会话观测此目录，文件变更会同时出现在两条时间线中，不能仅据此判断操作者。继续吗？",
    )
  )
    return;
  working.value = true;
  try {
    if (op === "start") {
      key.value = await api("observe/start", {
        session: sid.value,
        recent: recent.value,
        directory: directory.value,
        label: label.value,
      });
      label.value = "";
      sid.value = "";
      recent.value = false;
      part.value = 1;
      panel.value = false;

      reset();
    } else {
      await api("observe/control/" + op + "?key=" + run.value?.id, {});
      if (op === "stop") {
        key.value = "";
        part.value = 1;
        reset();
        say("已停止观测，可在历史会话中回看。");
      }
    }
    await poll();
  } finally {
    working.value = false;
  }
}
function download() {
  // 报告不附带代码行、调用原始输入和返回正文
  const rows = events.value.map(
    (e) =>
      date(e.ts) +
      "  " +
      types[e.kind] +
      "  " +
      title(e) +
      "  " +
      (e.relation || "") +
      "  " +
      (e.alert || ""),
  );
  const blob = new Blob(
    [
      "AgentLens · 观测摘要 · " +
        (run.value?.providerName || "Codex") +
        "\n" +
        stats.value.map((s) => s[1] + " " + s[2]).join("  ") +
        "\n统计当前已载入的观测范围，风险提示仅为线索。\n\n" +
        rows.join("\n"),
    ],
    { type: "text/plain;charset=utf-8" },
  );
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "AgentLens-" + run.value?.id + ".txt";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
watch([tab, search], () => {
  selected.value = 0;
  limit.value = 100;
});
// 通知可从任意页面跳入对应的活动观测。
watch(jump, (id) => {
  if (id && !props.historyOnly) {
    archive.value = false;
    choose(id);
    jump.value = "";
  }
});
onMounted(async () => {
  if (jump.value && !props.historyOnly) {
    key.value = jump.value;
    jump.value = "";
    archive.value = false;
  }
  // 从评测页打开指定观测，不自动选择其他活动会话
  const linked = new URLSearchParams(location.search).get("observation");
  if (linked && /^[a-f0-9]{32}$/.test(linked)) {
    // 仅首次进入使用链接参数，离开后恢复正常的会话选择
    key.value = linked;
    history.replaceState(null, "", location.pathname + location.hash);
    archive.value = false;
  }
  // 慢请求返回前跳过下一轮，避免高频刷新造成请求积压
  let waiting = false;
  timer = window.setInterval(
    async () => {
      if (waiting || working.value) return;
      waiting = true;
      try {
        await poll();
      } finally {
        waiting = false;
      }
    },
    props.historyOnly ? 1500 : 400,
  );
  await poll();
  if (!props.historyOnly && !failed.value) {
    panel.value = !meta.value.current?.length;
    await discover();
  }
});
onUnmounted(() => {
  clearInterval(timer);
  pause();
});
</script>
<template>
  <section class="obs">
    <button
      v-if="historyOnly && !archive"
      class="link"
      @click="
        archive = true;
        pause();
      "
    >
      ← 返回历史会话
    </button>
    <div
      class="ob-band"
      v-if="!historyOnly || (!archive && run?.id === key && !live)"
    >
      <div class="ob-brand">
        <span><Radio /></span>
        <div>
          <strong>{{ historyOnly ? "会话回放" : "智能体观测台" }}</strong>
          <small>{{
            historyOnly
              ? (run?.providerName || "Codex") + " · " + observationTitle(run)
              : detected
                ? "已发现 " + detected
                : "选择本机智能体会话"
          }}</small>
        </div>
      </div>
      <div class="ob-actions">
        <b
          :class="{
            online: live && meta.state === '采集中' && !failed && !meta.error,
          }"
          >●
          {{
            failed
              ? "离线"
              : meta.error
                ? "异常"
                : live
                  ? meta.state
                  : run
                    ? "历史记录"
                    : "未连接"
          }}</b
        >
        <select
          v-if="!historyOnly && meta.current?.length > 1"
          aria-label="切换实时会话"
          :value="run?.id"
          @change="choose(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="h in meta.current" :value="h.id">
            {{ h.providerName || "Codex" }} · {{ h.state || "历史" }} ·
            {{ observationTitle(h) }} ·
            {{ date(h.started) }}
          </option>
        </select>
        <button v-if="live && run?.eventsOnly" @click="go(14)">
          管理任务对比
        </button>
        <template v-else-if="live"
          ><button
            :disabled="working"
            @click="change(meta.state === '暂停' ? 'resume' : 'pause')"
          >
            <component :is="meta.state === '暂停' ? Play : Pause" />{{
              meta.state === "暂停" ? "继续" : "暂停"
            }}</button
          ><button :disabled="working" @click="change('stop')">
            <Square />停止
          </button></template
        >
        <button v-else-if="meta.active" @click="go(11)">返回当前观测</button>
        <button
          v-if="!historyOnly"
          @click="
            panel = !panel;
            if (panel) discover();
          "
        >
          {{ panel ? "收起设置" : "+ 添加观测" }}
        </button>
      </div>
    </div>
    <p v-if="failed || meta.error" class="ob-warn">
      {{ failed || meta.error }}
      <a href="http://127.0.0.1:8767/#observe">打开新版</a>
    </p>
    <div class="row obsnav" v-if="!historyOnly">
      <button @click="go(12)">
        <History />历史会话 · {{ meta.totalPast || 0 }}
      </button>
      <button
        v-for="h in meta.current"
        :class="{ primary: h.id === run?.id }"
        @click="choose(h.id)"
      >
        {{ h.providerName || "Codex" }} · {{ observationTitle(h) }} ·
        {{ h.state }}
      </button>
      <small>{{
        run?.eventsOnly ? "同题任务 · 仅采集本轮工具与用量" : run?.directory
      }}</small>
    </div>
    <article class="ob-setup" v-if="archive">
      <div class="between">
        <h3>已结束的观测</h3>
        <button :disabled="!marked.length" @click="clearHistory">
          清理选中记录（{{ marked.length }}）
        </button>
      </div>
      <p v-if="!past.length">还没有已结束的观测。运行中的会话需先停止。</p>
      <div class="between" v-for="h in past">
        <label
          ><input type="checkbox" v-model="marked" :value="h.id" />{{
            h.providerName || "Codex"
          }}
          · {{ observationTitle(h) }} · {{ date(h.started) }} ·
          {{ h.count }} 条事件</label
        ><button @click="choose(h.id)">回看</button>
      </div>
      <div class="row">
        <button
          :disabled="historyPage <= 1"
          @click="
            historyPage--;
            poll();
          "
        >
          上一页</button
        >{{ historyPage }} / {{ Math.max(1, Math.ceil(meta.totalPast / 8))
        }}<button
          :disabled="historyPage * 8 >= meta.totalPast"
          @click="
            historyPage++;
            poll();
          "
        >
          下一页
        </button>
      </div>
    </article>
    <p v-if="!historyOnly && !run && !panel && !failed">
      当前没有正在观测的会话。点击“添加观测”开始，或前往历史会话回看。
    </p>
    <p class="ob-warn" v-if="meta.current && !meta.analysisVersion">
      后端仍在使用旧版采集器。请关闭原启动窗口，重新运行
      start.bat，再刷新页面。当前仅分析最近一页，缺少新版安全和用量数据。
    </p>
    <SessionPicker
      v-if="panel"
      :providers="sources.providers || []"
      :sessions="sources.sessions"
      :current="meta.current || []"
      :working="working"
      :loading="loading"
      @refresh="discover"
      @start="startSession"
    />
    <template
      v-if="run && !archive && (!historyOnly || (run.id === key && !live))"
    >
      <RunHealth
        v-if="
          live &&
          !historyOnly &&
          cursor < 0 &&
          meta.state === '采集中' &&
          !meta.error &&
          !failed
        "
        :key="run.id"
        :id="run.id"
        :count="run.events.length"
        @locate="locate"
      />
      <div class="ob-section">
        {{ cursor >= 0 ? "回放统计" : "本次观测"
        }}<small>点击卡片查看明细</small>
      </div>
      <div class="ob-stats">
        <button
          v-for="[icon, label, num, filter, hint] in stats"
          :class="{
            chosen: mode === filter || (mode === '时间线' && tab === filter),
          }"
          @click="openStat(filter)"
        >
          <span><component :is="icon" /></span>
          <div>
            <small>{{ label }}</small><strong
              >{{ num }}
              <em>{{
                filter === "文件"
                  ? "个"
                  : filter === "安全分析"
                    ? "条"
                    : filter === "资源消耗"
                      ? ""
                      : "次"
              }}</em></strong
            ><small class="ob-hint">{{ hint }}</small>
          </div>
          <ChevronRight />
        </button>
      </div>
      <div class="lens-nav" role="group" aria-label="分析视图">
        <b>分析视图</b>
        <button
          v-for="[m, label, icon] in views"
          :key="m"
          :class="{ active: mode === m }"
          :aria-pressed="mode === m"
          @click="switchMode(m)"
        >
          <component :is="icon" />{{ label }}
        </button>
        <small v-if="cursor >= 0"
          >回放至 {{ cursor }} / {{ dataset.length }}</small
        >
        <small v-else-if="run.events.length < run.count"
          >已载入 {{ run.events.length }} / {{ run.count }}</small
        >
        <small v-else-if="tools.length || insight.orphan">
          {{
            tools.length - insight.paired
              ? tools.length - insight.paired + " 次调用未见返回"
              : tools.length
                ? "所有调用均已返回"
                : ""
          }}
          {{
            insight.orphan
              ? (tools.length ? " · " : "") +
                insight.orphan +
                " 条返回找不到对应调用"
              : ""
          }}
        </small>
      </div>
      <!-- 保留当前会话的审计快照，定位证据后返回仍能继续查看。 -->
      <SecurityPanel
        v-show="mode === '安全分析'"
        :key="run.id"
        v-model="boundary"
        :events="events"
        :data="insight"
        @locate="locate"
      />
      <ObservationPanels
        v-if="mode !== '安全分析'"
        :data="insight"
        :run="run"
        @locate="locate"
        :mode="mode"
      />
      <div v-if="mode === '时间线'" class="ob-grid">
        <section class="ob-log">
          <div class="ob-head">
            <h3><Clock3 />事件记录</h3>
            <button
              :disabled="!dataset.length || waiting"
              @click="controlReplay"
            >
              <component :is="playing ? Pause : History" />{{
                playing ? "暂停回放" : "逐步回放"
              }}
            </button>
            <button v-if="cursor >= 0" @click="reset">退出回放</button>
            <button
              title="导出观测摘要"
              aria-label="导出观测摘要"
              @click="download"
            >
              <Download />
            </button>
          </div>
          <div v-if="cursor >= 0" class="ob-slider">
            <input
              aria-label="回放进度"
              type="range"
              min="1"
              :max="dataset.length"
              v-model.number="cursor"
              @input="
                pause();
                selected = 0;
              "
            />
            {{ cursor }} / {{ dataset.length }}
          </div>
          <div class="ob-tools">
            <b><ListFilter />筛选事件</b>
            <input
              v-model.trim="search"
              placeholder="搜索工具或路径"
              aria-label="搜索事件"
            />
          </div>
          <div class="ob-filters" role="group" aria-label="筛选事件">
            <button
              v-for="(label, t) in filters"
              :key="t"
              :class="{ on: tab === t }"
              :aria-pressed="tab === t"
              @click="
                tab = String(t);
                follow();
              "
            >
              {{ label }}
            </button>
          </div>
          <div class="ob-groups" v-if="tab === '工具'">
            <button
              v-for="[name, n] in groups"
              :class="{ chosen: search === name }"
              @click="search = search === name ? '' : name"
            >
              {{ name }} · {{ n }}
            </button>
          </div>
          <div class="ob-scroll" ref="logBox">
            <button
              v-for="e in list.slice(0, limit)"
              :key="e.id"
              class="ob-event"
              :class="{ current: focus?.id === e.id }"
              @click="selected = e.id"
            >
              <time>{{ fmt(e.ts) }}</time><em
                :class="flagged.has(e.id) ? 'risk' : e.kind"
                >{{ types[e.kind] }}</em
              >
              <div>
                <strong>{{ title(e) }}</strong><small>{{
                  e.alert ||
                  e.relation ||
                  (e.kind === "tool" ? e.title : e.note) ||
                  (e.elapsed != null ? e.elapsed + " ms" : "事件 #" + e.id)
                }}</small>
              </div>
              <ChevronRight />
            </button>
            <button v-if="list.length > limit" @click="limit += 100">
              加载更早事件 · 剩余 {{ list.length - limit }} 条
            </button>
            <div class="ob-wait" v-if="waiting && !search && tab === '全部'">
              <Radio /><strong>已连接，等待智能体操作</strong
              ><small
                >在
                {{ run.providerName || "智能体" }}
                的这个会话中发送任务，工具调用和文件变化会自动显示在这里。</small
              >
            </div>
            <p v-else-if="!list.length">
              {{
                !dataset.length
                  ? live
                    ? "等待智能体执行操作，新的工具调用和文件变更会显示在这里。"
                    : "这段观测没有记录到事件。"
                  : "暂无匹配事件，请调整筛选或等待新事件。"
              }}
            </p>
          </div>
        </section>
        <section class="ob-detail">
          <div class="ob-head">
            <h3>事件详情</h3>
            <button @click="follow" :class="{ follow: !selected }">
              {{ selected ? "跟随最新" : "● 自动跟随" }}
            </button>
          </div>
          <div class="ob-body" v-if="focus" :key="focus.id">
            <small>#{{ focus.id }}　 {{ date(focus.ts) }}</small>
            <h2>{{ title(focus) }}</h2>
            <div v-if="focus.title === '建立工作区基线'" class="ob-guide">
              <p>
                接入时已记录文件状态，后续变化会与它对比。已索引的文件不计入变更数。
              </p>
              <b>怎么看这次观测？</b>
              <p>在「执行轨迹」展开阶段，点击任一步查看对应事件。</p>
              <p>
                在「安全分析」查看越权、敏感信息、异常和危险操作。只预警，不拦截。
              </p>
              <p>查看 Token 和耗时，选「资源消耗」。</p>
            </div>
            <p class="ob-warn" v-for="r in focusRisks">
              {{ r.title }} · {{ r.why }}。{{ r.tip }}。
            </p>
            <p
              class="ob-warn"
              v-if="focus.alert && !focus.risks?.length && !focusRisks.length"
            >
              {{ focus.alert }}。
            </p>
            <p v-if="focus.kind === 'usage' && focus.total != null">
              累计 {{ focus.total.toLocaleString() }} Token ·
              {{
                focus.increment
                  ? "本步 " + focus.increment.total.toLocaleString()
                  : "可能包含接入前用量"
              }}
            </p>

            <template v-if="focus.kind === 'file'">
              <p>
                {{ focus.origin ? "原路径 " + focus.origin + " · " : ""
                }}{{ focus.relation }}。仅凭时间和路径无法确认修改者。
              </p>
              <div v-if="focus.diff" class="ob-diff">
                <b
                  >+{{ focus.plus }}　 <span>−{{ focus.minus }}</span></b
                >
                <pre><code v-for="line in focus.diff" :class="{add:line.startsWith('+'),del:line.startsWith('-')}">{{line||' '}}</code></pre>
                <small v-if="focus.truncated">仅展示前 100 行差异</small>
              </div></template
            >
            <template v-else-if="focus.kind === 'tool'"
              ><p>
                工具名称 · {{ focus.tool }}<br />请求中识别到 ·
                {{ focus.title }}
              </p>
              <small v-if="focus.refs.length">提及路径，实际访问需核实</small>
              <div class="ob-path" v-for="f in focus.refs">
                {{ f }}
              </div>
              <p>
                动作标签来自请求文本，可能包含示例。已返回只表示收到工具响应。
              </p></template
            >
            <p v-if="focus.note && focus.title !== '建立工作区基线'">
              {{ focus.note }}
            </p>
            <p v-if="focus.elapsed != null">
              请求至返回 · {{ focus.elapsed }} ms。返回事件不代表任务验收通过。
            </p>
            <template v-if="related.length"
              ><h4>关联事件</h4>
              <button
                class="ob-link"
                v-for="e in related"
                @click="
                  tab = '全部';
                  search = '';
                  locate(e.id);
                "
              >
                #{{ e.id }}　{{ title(e) }} <ChevronRight /></button
            ></template>
          </div>
          <p v-else>点击左侧事件，查看工具与文件差异。</p>
        </section>
      </div>
      <p class="ob-foot">
        已索引 {{ run.tracked }} 份源码 · {{ run.count }} 条事件 ·
        文件按目录采样，仅凭时间与路径无法确认修改者。暂停期间不采集。
      </p>
    </template>
  </section>
</template>
