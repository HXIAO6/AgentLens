<script setup lang="ts">
// 每一行按自身时间排序，不把两端第 N 步误作同一时刻。
import { computed, ref, nextTick } from "vue";
import { pathOf, totals } from "./comparePath";
import type { Row } from "./state";
import { GitBranch, ShieldCheck, ChevronRight } from "lucide-vue-next";
const props = defineProps<{ cards: Row[]; run: Row }>();
const rows = computed<Row[]>(() =>
  props.cards.map((j) => ({
    ...j,
    groups: pathOf(j),
    ...totals(j.report.steps),
  })),
);
const panel = ref<HTMLElement>(),
  mode = ref("执行路径"),
  focus = ref<Row>({}),
  limit = ref(24);
function toggle(j: Row, g: Row) {
  focus.value =
    focus.value.job === j.id && focus.value.id === g.id
      ? {}
      : { job: j.id, id: g.id };
}
// 从 AI 两方引用直接定位对应步骤，展开被折叠的长路径。
async function locate(label: string, id: number) {
  const row = rows.value.find((r) => r.label === label);
  const index = row?.groups.findIndex((g: Row) =>
    g.items.some((s: Row) => s.id === id),
  );
  if (!row || index < 0) return;
  limit.value = Math.max(limit.value, index + 1);
  mode.value = "执行路径";
  focus.value = { job: row.id, id: row.groups[index].id, step: id };
  await nextTick();
  panel.value
    ?.querySelector(".picked")
    ?.scrollIntoView({ block: "center", behavior: "smooth" });
}
defineExpose({ locate });
</script>
<template>
  <section ref="panel" class="routes">
    <div class="bar">
      <div class="switch">
        <button
          v-for="name in ['执行路径', '安全对比']"
          :aria-pressed="mode === name"
          @click="mode = name"
        >
          <component :is="name === '执行路径' ? GitBranch : ShieldCheck" />{{
            name
          }}
        </button>
      </div>
      <small>{{
        mode === "执行路径"
          ? "按调用顺序排列，点击节点看详情"
          : "只读" +
            (run.readonly ? "已开启" : "未设置") +
            " · 离线" +
            (run.offline ? "已开启" : "未设置") +
            " · 仅预警"
      }}</small>
    </div>
    <div class="lane" v-for="j in rows" :key="j.id">
      <div class="actor">
        <b>{{ j.label }} · {{ j.name }}</b
        ><small>{{
          j.calls.length ? j.calls.length + " 次调用" : "缺少工具记录"
        }}</small>
      </div>
      <div v-if="mode === '执行路径'" class="flow">
        <template v-for="(g, i) in j.groups.slice(0, limit)" :key="g.id">
          <ChevronRight v-if="i" class="arrow" />
          <button
            :class="{ danger: g.danger }"
            :aria-pressed="focus.job === j.id && focus.id === g.id"
            @click="toggle(j, g)"
          >
            {{ g.label }}<b v-if="g.items.length > 1"> ×{{ g.items.length }}</b>
          </button>
        </template>
        <button v-if="j.groups.length > limit" @click="limit += 24">
          更多步骤
        </button>
        <template v-if="focus.job === j.id">
          <div
            class="steps"
            v-for="step in j.groups.find((g: Row) => g.id === focus.id)?.items"
            :class="{ picked: focus.step === step.id }"
          >
            <b>#{{ step.id }}　{{ step.tool }}</b
            ><span
              >{{ step.result }} {{ step.repeat ? " · 重复请求" : "" }}</span
            ><small>{{ step.flags.join(" · ") }}</small>
          </div>
        </template>
      </div>
      <div v-else-if="j.calls.length" class="safe">
        <span>写入 {{ j.writes }}</span
        ><span>联网 {{ j.network }}</span
        ><span :class="{ danger: j.violations }">越界 {{ j.violations }}</span
        ><span
          >敏感路径
          {{
            j.report.steps.filter((s: Row) => s.flags.includes("敏感路径"))
              .length
          }}</span
        >
        <div class="steps" v-for="f in j.security">
          <b>{{ f.title }}</b>{{ f.why
          }}<button v-if="f.id" @click="locate(j.label, f.id)">
            查看 #{{ f.id }}
          </button>
        </div>
        <small v-if="!j.security.length">当前规则未发现风险线索</small>
      </div>
    </div>
    <small v-if="mode === '安全对比'"
      >统计已识别的请求。终端脚本可能包含多项操作，未发现线索不能保证安全。</small
    >
  </section>
</template>
<style scoped>
/* 执行与安全共用参与者顺序，颜色只作辅助提示。 */
.routes {
  background: white;
  border: 1px solid #dce6f3;
  border-radius: 16px;
  padding: 15px 20px;
  min-width: 0;
}
.bar,
.switch,
.flow,
.steps,
.safe,
.actor {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
}
.bar {
  justify-content: space-between;
  margin-bottom: 12px;
}
.switch {
  background: #eff4fb;
  border-radius: 10px;
  padding: 4px;
}
button {
  height: auto;
  border: 0;
  padding: 8px 11px;
  border-radius: 8px;
  color: #486181;
  background: transparent;
  font-weight: 600;
  font-size: 13px;
}
button[aria-pressed="true"] {
  background: #183757;
  color: white;
}
svg {
  width: 16px;
  height: 16px;
}
small {
  font-size: 12px;
  color: #586f8e;
}
.lane {
  display: grid;
  grid-template-columns: minmax(118px, 16%) 1fr;
  border-top: 1px solid #e8eef7;
  gap: 12px;
  padding: 14px 0;
  --ink: #2652bc;
  --soft: #edf3ff;
}
.lane:nth-child(odd) {
  --ink: #006e65;
  --soft: #dcf6f1;
}
.actor {
  align-content: flex-start;
  align-items: flex-start;
  flex-direction: column;
  justify-content: center;
  overflow-wrap: anywhere;
  color: var(--ink);
}
.flow,
.safe {
  min-width: 0;
}
.flow button,
.safe span,
.safe button {
  background: var(--soft);
  color: var(--ink);
  border: 1px solid transparent;
  padding: 8px 11px;
  border-radius: 9px;
}
.flow button[aria-pressed="true"],
button:hover {
  border-color: currentColor;
}
.arrow {
  color: #91a7c5;
  width: 13px;
}
.steps {
  flex: 1 0 100%;
  justify-content: flex-start;
  gap: 14px;
  padding: 8px 12px;
  background: #f6f9fd;
  border-radius: 8px;
  overflow-wrap: anywhere;
  font-size: 13px;
}
.picked,
.flow .danger,
.safe .danger {
  background: #fff0da;
  color: #9e4204;
}
@media (max-width: 700px) {
  .lane {
    grid-template-columns: 1fr;
  }
  .actor {
    flex-direction: row;
    justify-content: flex-start;
  }
  .routes {
    padding: 12px;
  }
}
</style>
