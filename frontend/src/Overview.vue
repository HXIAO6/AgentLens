<script setup lang="ts">
// 图表仅依赖筛选后的运行摘要，窗口变化时重新适配容器
import { computed, ref, onMounted, onUnmounted, watch } from "vue";
import { init, use } from "echarts/core";
import { LineChart, PieChart } from "echarts/charts";
import { TooltipComponent, GridComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { Layers, CheckCheck, Timer, ShieldAlert } from "lucide-vue-next";
import { runs, stats, db } from "./state";
use([LineChart, PieChart, TooltipComponent, GridComponent, CanvasRenderer]);
const s = computed(() => stats(runs.value)),
  line = ref(),
  pie = ref();
const colors = ["#4169f6", "#24b6aa", "#8c73ec", "#ffaf58", "#dce4f1"];
const span = ref(7);
const tools = computed(() => {
  const counts = new Map<string, number>();
  for (const r of runs.value)
    for (const k of r.calls) counts.set(k, (counts.get(k) || 0) + 1);
  const list = [...counts.entries()]
    .sort((a, b) => b[1] - a[1])
    .map(([k, value]) => ({
      name: db.tools.find((t) => t.id === k)?.title || k,
      value,
    }));
  if (list.length > 5)
    list.splice(4, Infinity, {
      name: "其他工具",
      value: list.slice(4).reduce((n, t) => n + t.value, 0),
    });
  return list;
});
const total = computed(() => tools.value.reduce((n, t) => n + t.value, 0));
let a: any, b: any, observer: ResizeObserver;
function draw() {
  if (!a) return;
  const dates = Array.from({ length: span.value }, (_, i) => {
    let d = new Date();
    d.setDate(d.getDate() + i - span.value + 1);
    return (
      d.getFullYear() +
      "-" +
      String(d.getMonth() + 1).padStart(2, "0") +
      "-" +
      String(d.getDate()).padStart(2, "0")
    );
  });
  const data = dates.map((d) => runs.value.filter((r) => r.date.startsWith(d)));
  a.setOption({
    color: [colors[0], colors[1]],
    grid: { top: 16, left: 29, right: 20, bottom: 28 },
    tooltip: { trigger: "axis", renderMode: "richText" },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: dates.map((d) => d.slice(5).replace("-", "/")),
      axisLabel: { color: "#8794a8", margin: 13 },
      axisLine: { show: false },
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      minInterval: 1,
      splitNumber: 4,
      axisLabel: { color: "#8794a8" },
      splitLine: { lineStyle: { type: "dashed", color: "#e7ebf3" } },
    },
    series: ["执行任务", "验收通过"].map((name, i) => ({
      name,
      type: "line",
      smooth: 0.32,
      symbol: "circle",
      symbolSize: 6,
      lineStyle: { width: 2.6 },
      itemStyle: { borderColor: "white", borderWidth: 1.4 },
      data: data.map((x) => (i ? stats(x).passed : x.length)),
      areaStyle: i
        ? undefined
        : {
            color: {
              type: "linear",
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: "#4169f644" },
                { offset: 1, color: "#4169f600" },
              ],
            },
          },
    })),
  });
  b.setOption({
    color: colors,
    tooltip: { renderMode: "richText" },
    series: [
      {
        type: "pie",
        radius: ["68%", "91%"],
        label: { show: false },
        itemStyle: { borderWidth: 3, borderColor: "white", borderRadius: 4 },
        data: tools.value,
      },
    ],
  });
}
onMounted(() => {
  a = init(line.value);
  b = init(pie.value);
  observer = new ResizeObserver(() => {
    a.resize();
    b.resize();
  });
  observer.observe(line.value);
  observer.observe(pie.value);
  draw();
});
watch([runs, span], draw);
onUnmounted(() => {
  observer?.disconnect();
  a?.dispose();
  b?.dispose();
});
</script>
<template>
  <div class="metrics">
    <article
      v-for="(m, i) in [
        ['执行任务', s.count, Layers, '全部运行记录'],
        ['任务通过率', s.rate, CheckCheck, s.valid + ' 条已判定'],
        ['平均耗时', s.time, Timer, '单位 · 秒'],
        ['异常任务', s.alerts, ShieldAlert, '命中检测规则'],
      ]"
      :key="i"
    >
      <div class="between">
        <span>{{ m[0] }}</span><component
          :is="m[2]"
          class="tile"
          :class="'c' + i"
        />
      </div>
      <strong>{{ m[1] }}</strong><small>{{ m[3] }}</small>
    </article>
  </div>
  <div class="charts">
    <article>
      <div class="between">
        <h3>执行趋势</h3>
        <select v-model="span">
          <option :value="7">近 7 天</option>
          <option :value="30">近 30 天</option>
        </select>
      </div>
      <div class="row legend">
        <i />执行任务<i style="background: #24b6aa" />验收通过
      </div>
      <div ref="line" style="height: 184px"></div>
    </article>
    <article>
      <h3>工具调用分布</h3>
      <div class="distribution">
        <div class="ring">
          <div ref="pie" style="height: 180px"></div>
          <div>
            <strong>{{ total }}</strong><small>调用次数</small>
          </div>
        </div>
        <section>
          <div v-for="(t, i) in tools" :key="i" class="row legend">
            <i :style="{ background: colors[i] }" /><span class="cut">{{
              t.name
            }}</span
            ><b>{{ t.value }}</b>
          </div>
          <small v-if="!total">暂无调用</small>
        </section>
      </div>
    </article>
  </div>
</template>
