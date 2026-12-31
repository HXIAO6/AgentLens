<script setup lang="ts">
// 本地记录直接驱动看板。切换图表、查看安全证据都不会请求云端模型。
import { computed, ref } from "vue";
import {
  Clock3,
  Coins,
  Blocks,
  ShieldCheck,
  Activity,
  CheckCircle2,
  AlertTriangle,
  CircleHelp,
  ArrowUpRight,
  ChevronDown,
} from "lucide-vue-next";
import {
  summaryOf,
  compareTime,
  dimensions,
  riskCell,
} from "./behaviorDashboard";
import type { Row } from "./state";
const props = defineProps<{ cards: Row[]; run: Row }>();
const rows = computed(() => props.cards.map(summaryOf));
const more = ref(false),
  active = ref("");
const alerts = computed(() =>
  rows.value.reduce((s, r) => s + r.findings.length, 0),
);
const riskTitle = computed(() =>
  alerts.value
    ? alerts.value + " 条风险与异常提示"
    : rows.value.some((r) => !r.full || !r.calls || r.missing)
      ? "部分记录不足"
      : "未发现风险或异常",
);
const charts = computed(() => {
  const fields = more.value
    ? [
        { key: "repeat", name: "重复调用", icon: Blocks, unit: "次" },
        { key: "errors", name: "异常返回", icon: AlertTriangle, unit: "次" },
        { key: "recovered", name: "重试成功", icon: CheckCircle2, unit: "次" },
      ]
    : [
        { key: "seconds", name: "执行耗时", icon: Clock3, unit: "秒" },
        { key: "tokens", name: "Token 消耗", icon: Coins, unit: "" },
        { key: "calls", name: "工具调用", icon: Blocks, unit: "次" },
      ];
  return fields.map((m) => {
    const values = rows.value.map((r: Row) => r[m.key] as number | null);
    const max = Math.max(0, ...values.map((v) => v ?? 0));
    const bars = rows.value.map((r, i) => {
      const n = values[i],
        label =
          n === null
            ? m.key === "tokens"
              ? r.tokenHint
              : "记录不足"
            : n.toLocaleString("zh-CN", {
                maximumFractionDigits: m.key === "seconds" ? 1 : 0,
              }) + m.unit;
      return { ...r, label, n, height: n && max ? (n / max) * 100 : 0 };
    });
    const context =
      m.key === "tokens"
        ? bars.some((r) => r.n === null)
          ? "缺少用量，无法完整对比"
          : bars.some((r) => r.partial)
            ? "仅统计可验证的增量"
            : "按客户端上报量统计"
        : m.key === "seconds"
          ? "从任务开始到结束"
          : m.key === "calls"
            ? "一次调用可包含多项操作"
            : m.key === "repeat"
              ? "同一工具与参数再次出现"
              : m.key === "errors"
                ? "工具明确返回失败"
                : "相同请求失败后成功";
    return { ...m, bars, context };
  });
});
function toggle(id: string) {
  active.value = active.value === id ? "" : id;
}
</script>
<template>
  <div class="dashboard">
    <div class="lead">
      <div>
        <small>本次对比</small>
        <h2>{{ compareTime(rows) }}</h2>
      </div>
      <span :class="{ notice: alerts }"><ShieldCheck />{{ riskTitle }}</span>
    </div>
    <div class="pane">
      <div class="top">
        <h3><Activity />执行效率</h3>
        <div class="selector">
          <button :aria-pressed="!more" @click="more = false">耗时与用量</button
          ><button :aria-pressed="more" @click="more = true">重复与重试</button>
        </div>
      </div>
      <div class="plots" :class="{ many: rows.length > 3 }">
        <div class="plot" v-for="m in charts" :key="m.key">
          <b><component :is="m.icon" />{{ m.name }}</b>
          <div class="bars">
            <div
              v-for="bar in m.bars"
              :key="bar.id"
              class="series"
              :style="{ '--ink': bar.color }"
            >
              <div class="scale">
                <div
                  class="column"
                  :class="{ absent: bar.n === null }"
                  :style="{ height: bar.height + '%' }"
                >
                  <strong>{{ bar.label }}</strong>
                </div>
              </div>
              <span>{{ bar.name }}</span>
            </div>
          </div>
          <small>{{ m.context }}</small>
        </div>
      </div>
      <small v-if="!run.prompt"
        >历史记录按各自的任务起止时间统计，请确认任务范围一致。</small
      >
    </div>
    <div class="pane">
      <div class="top">
        <h3><ShieldCheck />安全与可靠性</h3>
        <small
          >只读{{ run.readonly ? "已开启" : "未设置" }} · 离线{{
            run.offline ? "已开启" : "未设置"
          }}</small
        >
      </div>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>智能体</th>
              <th v-for="d in dimensions">{{ d }}</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="r in rows" :key="r.id">
              <tr>
                <th>
                  <b><i :style="{ background: r.color }" />{{ r.name }}</b>
                  <small>{{
                    r.calls
                      ? "联网 " + r.network + " 次 · 写入 " + r.writes + " 次"
                      : "缺少工具记录"
                  }}</small>
                </th>
                <td v-for="d in dimensions">
                  <button
                    v-for="cell in [riskCell(r, d)]"
                    :class="cell.level"
                    :disabled="!cell.items.length"
                    :aria-expanded="active === r.id + d"
                    @click="toggle(r.id + d)"
                  >
                    <component
                      :is="
                        cell.level === 'clear'
                          ? CheckCircle2
                          : cell.level === 'unknown'
                            ? CircleHelp
                            : AlertTriangle
                      "
                    />{{ cell.text }}<ChevronDown v-if="cell.items.length" />
                  </button>
                </td>
              </tr>
              <tr v-if="dimensions.some((d) => active === r.id + d)">
                <td colspan="5" class="detail">
                  <div
                    v-for="f in r.findings.filter(
                      (f) => active === r.id + f.dimension,
                    )"
                  >
                    <b>{{ f.title }} · {{ f.level }}</b> {{ f.why }}
                    <small>{{ f.tip }}</small><a
                      :href="
                        '?observation=' +
                        cards.find((j) => j.id === r.id)?.observation +
                        '#history'
                      "
                      target="_blank"
                      rel="noopener"
                      >查看轨迹
                      {{ (f.ids || []).map((id: number) => "#" + id).join(" ")
                      }}<ArrowUpRight
                    /></a>
                  </div>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
      <small
        >只统计日志中可识别的操作。{{
          alerts ? "点击风险提示查看原因。" : "联网和写入本身不代表违规。"
        }}</small
      >
    </div>
  </div>
</template>
<style scoped>
/* 独立零基线竖柱，未上报的记录只显示说明，避免暗示为零。 */
.dashboard {
  display: grid;
  gap: 14px;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  font-variant-numeric: tabular-nums;
}
.lead,
.top,
h3,
b,
.lead span,
.selector,
.plot b,
button,
.detail a {
  display: flex;
  align-items: center;
  gap: 8px;
}
.lead,
.top {
  justify-content: space-between;
  flex-wrap: wrap;
}
.lead {
  padding: 19px 24px;
  color: white;
  background:
    radial-gradient(ellipse at 90% 0%, #147b8166, transparent 58%),
    linear-gradient(108deg, #12294c, #14446b 60%, #0f575f);
  border-radius: 16px;
  overflow-wrap: anywhere;
}
.lead small {
  color: #a7dafd;
  font-size: 12px;
}
.lead h2 {
  margin: 5px 0 0;
  font-size: 22px;
  line-height: 1.4;
  color: white;
}
.lead span {
  background: #53ffcf14;
  border: 1px solid #98f6df55;
  color: #beffef;
  padding: 9px 13px;
  border-radius: 10px;
  font-weight: 600;
}
.lead span.notice {
  color: #ffdfaf;
  background: #f5aa3517;
  border-color: #f5aa3577;
}
.pane {
  background: white;
  border: 1px solid #dfe8f5;
  padding: 17px 20px;
  border-radius: 16px;
  min-width: 0;
}
.top {
  margin-bottom: 14px;
}
h3 {
  font-size: 17px;
  margin: 0;
}
svg {
  width: 17px;
  height: 17px;
  flex-shrink: 0;
}
h3 svg {
  color: #365de0;
  width: 20px;
  height: 20px;
}
.selector {
  padding: 3px;
  background: #eff4fb;
  border-radius: 10px;
  gap: 2px;
}
button {
  border: 0;
  box-shadow: none;
  padding: 6px 11px;
  background: transparent;
  border-radius: 7px;
  height: auto;
  color: #4a6082;
  font-size: 13px;
}
button[aria-pressed="true"] {
  background: white;
  color: #2056c4;
  box-shadow: 0 1px 4px #1b376a1c;
  font-weight: 600;
}
.plots {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 13px;
}
.plot {
  background: linear-gradient(165deg, #f5f8ff, #fcfdff);
  border: 1px solid #e3ebf8;
  padding: 15px 16px 11px;
  border-radius: 13px;
  min-width: 0;
  overflow: auto;
}
.plot b {
  font-size: 14px;
}
.plot b svg {
  color: #5678c5;
}
.bars {
  display: flex;
  margin: 38px 0 9px;
  min-height: 117px;
  gap: 4px;
}
.series {
  flex: 1;
  min-width: 75px;
  text-align: center;
}
.scale {
  height: 93px;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  background: repeating-linear-gradient(
    to top,
    #dce6f4 0 1px,
    transparent 1px 31px
  );
}
.column {
  width: 40%;
  max-width: 52px;
  border-radius: 7px 7px 0 0;
  background: linear-gradient(
    0deg,
    color-mix(in srgb, var(--ink) 72%, white),
    var(--ink)
  );
  position: relative;
}
strong {
  position: absolute;
  bottom: calc(100% + 5px);
  left: 50%;
  transform: translateX(-50%);
  white-space: nowrap;
  color: var(--ink);
  font-size: 16px;
}
.absent strong {
  color: #6a7c99;
  font-size: 13px;
  font-weight: 500;
}
.series span {
  display: block;
  margin-top: 8px;
  font-size: 13px;
  overflow-wrap: anywhere;
  color: var(--ink);
  font-weight: 600;
}
small {
  color: #647896;
  font-size: 12px;
  line-height: 1.6;
}
.pane > small {
  display: block;
  margin-top: 9px;
}
.plot small {
  display: block;
  text-align: center;
}
.scroll {
  overflow: auto;
}
table {
  width: 100%;
  border-collapse: collapse;
}
th,
td {
  text-align: center;
  padding: 9px 10px;
  border-bottom: 1px solid #e8eef8;
  white-space: nowrap;
}
th:first-child {
  text-align: left;
}
thead th {
  background: #f4f7fc;
  font-size: 13px;
  color: #4b6382;
}
th b {
  font-size: 14px;
}
th small {
  display: block;
  font-weight: 400;
  margin-top: 4px;
}
i {
  width: 9px;
  height: 9px;
  border-radius: 3px;
}
td button {
  margin: auto;
  font-weight: 600;
}
td button:disabled {
  opacity: 1;
  cursor: default;
}
.clear {
  color: #087962;
}
.unknown {
  color: #70809a;
}
.watch {
  background: #fff2df;
  color: #a34e05;
}
.high {
  background: #ffe8e8;
  color: #b12534;
}
.detail {
  white-space: normal;
  text-align: left;
  background: #f8faff;
  line-height: 1.8;
}
.detail a {
  display: inline-flex;
  margin-left: 8px;
}
.many {
  grid-template-columns: 1fr;
}
@media (max-width: 1080px) {
  .plots {
    grid-template-columns: 1fr;
  }
  .pane {
    padding: 14px;
  }
  .lead {
    padding: 16px;
  }
  .lead h2 {
    font-size: 19px;
  }
  .top {
    gap: 12px;
  }
}
</style>
