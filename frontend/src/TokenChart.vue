<script setup lang="ts">
// 只绘制分时增量，缓存命中包含在输入内，不重复叠加。
import { computed, ref, onMounted, onUnmounted, watch } from "vue";
import { graphic, init, use } from "echarts/core";
import { BarChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  DataZoomSliderComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { Row } from "./state";
use([
  BarChart,
  GridComponent,
  TooltipComponent,
  DataZoomSliderComponent,
  CanvasRenderer,
]);
// 渐变相对每根柱子计算，短柱也能呈现完整的翡翠绿层次。
function emerald(top: string, bottom: string) {
  return new graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: top },
    { offset: 1, color: bottom },
  ]);
}
const props = defineProps<{ rows: Row[]; minutes: number }>();
const emit = defineEmits<{ locate: [id: number] }>();
const host = ref<HTMLDivElement>();
let chart: ReturnType<typeof init> | undefined,
  observer: ResizeObserver | undefined;
const clock = (s: number) =>
  new Date(s * 1000).toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
const day = (s: number) =>
  new Date(s * 1000).toLocaleDateString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
  });
const fmt = (value: number | null) =>
  value == null ? "—" : value.toLocaleString("zh-CN");
// 空时段留白，不填零。长时间离线只留一段断点，避免生成数万空柱。
const slots = computed(() => {
  const result: Row[] = [];
  const size = props.minutes * 60;
  for (const row of [...props.rows].reverse()) {
    const prev = result.at(-1);
    if (prev && row.start > prev.end) {
      if (row.start - prev.end > size * 48)
        result.push({ start: prev.end, end: row.start, gap: true });
      else
        for (let t = prev.end; t < row.start; t += size)
          result.push({ start: t, end: t + size });
    }
    result.push(row);
  }
  return result;
});
function tooltip(i: number) {
  const r = slots.value[i];
  if (!r) return "";
  const when =
    day(r.start) +
    " " +
    clock(r.start) +
    " – " +
    (day(r.start) === day(r.end) ? "" : day(r.end) + " ") +
    clock(r.end);
  const head = "<b>" + when + "</b><br/>";
  if (!r.count)
    return head + (r.baselines ? "仅有基线，暂无法计算" : "没有用量上报");
  return (
    head +
    [
      ["总计", r.total],
      ["输入", r.input],
      ["其中缓存命中", r.cached],
      ["输出", r.output],
    ]
      .map(
        ([k, v]) =>
          '<div style="display:flex;justify-content:space-between;gap:32px">' +
          k +
          "<b>" +
          fmt(v) +
          "</b></div>",
      )
      .join("") +
    (r.cross ? "含跨时段上报 *" : "")
  );
}
function draw() {
  if (!chart) return;
  const data = slots.value;
  const zoom = data.length > 36;
  chart.setOption(
    {
      animation: false,
      grid: {
        left: 12,
        right: 18,
        top: 20,
        bottom: zoom ? 60 : 16,
        containLabel: true,
      },
      tooltip: {
        trigger: "axis",
        confine: true,
        axisPointer: { type: "shadow", shadowStyle: { color: "#109c7710" } },
        formatter: (p: any[]) => tooltip(p[0]?.dataIndex),
        textStyle: { fontSize: 13, color: "#223651" },
        extraCssText: "border-radius:10px;line-height:23px;",
      },
      xAxis: {
        type: "category",
        data: data.map((r) => String(r.start)),
        axisLabel: {
          hideOverlap: true,
          color: "#52637c",
          formatter: (_: string, i: number) =>
            data[i].gap
              ? "…"
              : day(data[i].start) + "\n" + clock(data[i].start),
          lineHeight: 17,
        },
        axisTick: { alignWithLabel: true },
        axisLine: { lineStyle: { color: "#95a5bc" } },
      },
      yAxis: {
        type: "value",
        minInterval: 1,
        splitNumber: 4,
        axisLabel: { color: "#52637c" },
        splitLine: { lineStyle: { color: "#e9eef5" } },
      },
      dataZoom: zoom
        ? [
            {
              type: "slider",
              height: 20,
              bottom: 8,
              startValue: data.length - 36,
              endValue: data.length - 1,
              filterMode: "none",
              showDetail: false,
            },
          ]
        : [],
      series: [
        {
          type: "bar",
          name: "Token",
          barMaxWidth: 46,
          barWidth: "62%",
          itemStyle: {
            color: emerald("#51dca8", "#099c76"),
            borderRadius: [4, 4, 0, 0],
          },
          emphasis: { itemStyle: { color: emerald("#25c990", "#04765e") } },
          data: data.map((r) => (r.count ? r.total : null)),
        },
      ],
    },
    { notMerge: true },
  );
}
onMounted(() => {
  chart = init(host.value!);
  chart.on("click", (p) => {
    const row = slots.value[p.dataIndex];
    if (row?.id) emit("locate", row.id);
  });
  observer = new ResizeObserver(() => chart?.resize());
  observer.observe(host.value!);
  draw();
});
// 会话每次轮询会产生新数组，用量未改变时不打断用户的悬停与缩放。
watch(() => JSON.stringify(slots.value), draw);
onUnmounted(() => {
  observer?.disconnect();
  chart?.dispose();
  chart = undefined;
});
</script>
<template>
  <div
    class="token-chart"
    ref="host"
    role="img"
    aria-label="按本地时间从早到晚排列的 Token 消耗柱状图，详细数值可在下方表格查看"
  ></div>
  <div class="token-caption">
    <i />Token 消耗量 <span>悬停查看明细，点击柱子定位上报记录</span>
  </div>
</template>
<style scoped>
/* 保留固定图高，避免时间范围切换时页面跳动。 */
.token-chart {
  height: 280px;
  width: 100%;
  margin-top: 10px;
}
.token-caption {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 7px;
  font-size: 13px;
  color: #354660;
  margin: 4px 0 16px;
}
.token-caption i {
  height: 11px;
  width: 11px;
  background: linear-gradient(#51dca8, #099c76);
  border-radius: 2px;
}
.token-caption span {
  font-size: 12px;
  color: #677994;
}
</style>
