<script setup lang="ts">
// 合并明确配对的开始与结束事件，保留未返回的请求和独立任务节点
import { computed, ref } from "vue";
import { Cpu, Wrench, Flag, ChevronDown } from "lucide-vue-next";
import { db, type Row, busy } from "./state";
const props = defineProps<{ run: Row }>();
const names: Record<string, string> = {
  "thread.started": "创建会话",
  "turn.started": "开始本轮任务",
  "turn.completed": "本轮完成",
  "turn.failed": "本轮失败",
  read_file: "读取文件",
  list_files: "列出授权文件",
  evaluate_csv: "统计实验数据",
  error: "执行异常",
};
const labels: Record<string, string> = {
  ok: "成功",
  error: "失败",
  invalid: "参数异常",
  denied: "未授权",
  waiting: "等待返回",
  unknown: "未收到结束事件",
};
const steps = computed(() => {
  const out: Row[] = [];
  for (const raw of props.run.events) {
    const e = { ...raw };
    // 启动进程与会话已建立是两个里程碑，不能把启动事件当作缺失的工具返回
    if (e.name === "开始 · 启动 Codex CLI") {
      e.name = "启动 Codex CLI";
      e.status = props.run.events.some((x: Row) => x.name === "thread.started")
        ? "ok"
        : busy(props.run)
          ? "waiting"
          : "unknown";
      out.push(e);
      continue;
    }
    if (e.name.startsWith("开始 · ")) {
      out.push({
        ...e,
        name: e.name.slice(5),
        start: true,
        status: busy(props.run) ? "waiting" : "unknown",
      });
      continue;
    }
    const paired = out.find(
      (s) =>
        s.start &&
        s.name === e.name &&
        (s.input === e.input ||
          !props.run.managed ||
          props.run.source !== "Codex"),
    );
    if (paired)
      Object.assign(paired, e, {
        start: false,
        intent: paired.input,
        at: paired.at,
      });
    else out.push(e);
  }
  return out;
});
const expanded = ref<number[]>([]);
const all = computed(() => steps.value.length === expanded.value.length);
function toggle(i: number) {
  expanded.value = expanded.value.includes(i)
    ? expanded.value.filter((n) => n !== i)
    : [...expanded.value, i];
}
function label(e: Row) {
  return (
    names[e.name] || db.tools.find((t) => t.id === e.name)?.title || e.name
  );
}
</script>
<template>
  <div class="between flowtitle">
    <h3>
      执行过程 · {{ steps.length }} 步<small
        >　{{ run.events.length }} 条原始事件</small
      >
    </h3>
    <button
      class="link"
      type="button"
      @click="expanded = all ? [] : steps.map((_, i) => i)"
    >
      {{ all ? "全部收起" : "全部展开" }}
    </button>
  </div>
  <div class="flow">
    <section
      v-for="(e, i) in steps"
      :key="i"
      :class="{
        problem: !['ok', 'waiting'].includes(e.status),
        model: e.type === '模型',
        tool: e.type === '工具',
      }"
    >
      <span>{{ i + 1 }}</span>
      <div class="unit">
        <button
          type="button"
          :aria-expanded="expanded.includes(i)"
          @click="toggle(i)"
        >
          <component
            :is="e.type === '模型' ? Cpu : e.type === '工具' ? Wrench : Flag"
          />
          <div>
            <b>{{ label(e) }}</b><small
              >{{ e.type }} {{ e.at?.slice(11, 19) }}
              {{ !run.external && e.ms > 0 ? " · " + e.ms + " ms" : "" }}</small
            >
          </div>
          <em>{{ labels[e.status] || e.status }}</em><ChevronDown
            :class="{ flip: expanded.includes(i) }"
          />
        </button>
        <div class="more" v-if="expanded.includes(i)">
          <small v-if="label(e) !== e.name">接口 · {{ e.name }}</small>
          <template v-if="e.intent && e.intent !== e.input"
            ><h4>目的</h4>
            <pre>{{ e.intent }}</pre>
          </template>
          <h4>输入</h4>
          <pre>{{ e.input || "未提供" }}</pre>
          <h4>返回结果</h4>
          <pre>{{ e.output || "暂无输出" }}</pre>
        </div>
      </div>
    </section>
  </div>
</template>
<style scoped>
/* 序号和连接线表达先后顺序，状态同时提供文字标记 */
.flowtitle {
  margin: 20px 0 12px;
}
.flow section {
  padding: 0 0 15px 44px;
  position: relative;
  --ink: #4866a4;
  --bg: #edf3fc;
}
.flow section:not(:last-child):before {
  content: "";
  position: absolute;
  left: 14px;
  top: 27px;
  bottom: -29px;
  border-left: 2px solid #dae5f6;
}
.flow .tool {
  --ink: #09836c;
  --bg: #e3f8f0;
}
.flow .model {
  --ink: #7352ce;
  --bg: #f1edff;
}
.flow .problem {
  --ink: #b14a27;
  --bg: #fff0e8;
}
.flow section > span {
  position: absolute;
  top: 17px;
  left: 0;
  display: grid;
  place-items: center;
  border-radius: 50%;
  width: 30px;
  height: 30px;
  background: var(--bg);
  color: var(--ink);
  font-weight: bold;
}
.unit {
  border: 1px solid #dfe6f1;
  border-radius: 12px;
  overflow: hidden;
}
.unit button {
  border: 0;
  padding: 14px;
  display: flex;
  justify-content: flex-start;
  width: 100%;
  text-align: left;
  white-space: normal;
}
.unit button > div {
  flex: 1;
  overflow-wrap: anywhere;
}
.unit small {
  display: block;
  margin-top: 4px;
}
.unit svg,
.unit em {
  color: var(--ink);
  flex: none;
}
.unit em {
  background: var(--bg);
  padding: 5px;
  border-radius: 6px;
  font-style: normal;
}
.flip {
  transform: rotate(180deg);
}
.more {
  padding: 6px 16px 16px;
  border-top: 1px solid #ecf0f7;
}
.more h4 {
  margin: 10px 0 5px;
}
.more pre {
  margin: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 250px;
  overflow: auto;
  background: #f5f8fc;
  color: #243e60;
  border-radius: 8px;
  padding: 12px;
}
@media (max-width: 550px) {
  .unit button {
    padding: 9px;
    gap: 5px;
  }
  .unit svg:first-child {
    display: none;
  }
  .unit em {
    font-size: 11px;
  }
}
</style>
