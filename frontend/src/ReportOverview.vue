<script setup lang="ts">
// 雷达图只画五项均有共同样本的批次，悬空维度不当作零分
import { Download } from "lucide-vue-next";
import VerdictSummary from "./VerdictSummary.vue";
import type { Row } from "./state";
const emit = defineEmits<{ locate: [number] }>();
import type { Analysis } from "./reporting";
const props = defineProps<{ report: Analysis; questions?: Row[] }>();
const colors = [
  "#3864df",
  "#079887",
  "#b86a20",
  "#945ecc",
  "#466d92",
  "#bf5170",
];
function xy(i: number, r: number) {
  const a = (i * 2 * Math.PI) / 5;
  return [170 + Math.sin(a) * r, 120 - Math.cos(a) * r];
}
function points(values: number[]) {
  return values.map((v, i) => xy(i, v * 0.89).join(",")).join(" ");
}
function download() {
  const r = props.report;
  const lines = [
    r.title + " · 自动评测报告",
    r.conclusion,
    ...r.metrics.map(
      (m) =>
        m.name +
        "　" +
        r.unit +
        " " +
        (m.value == null
          ? "—"
          : m.value + (r.unit === "全达标率" ? "%" : " 分")) +
        "　平均 " +
        (m.seconds ?? "—") +
        " 秒　平均 Token " +
        (m.tokens ?? "—") +
        "　" +
        m.note,
    ),
    ...r.lines,
  ];
  const url = URL.createObjectURL(
    new Blob(["\uFEFF" + lines.join("\n\n")], {
      type: "text/plain;charset=utf-8",
    }),
  );
  const a = document.createElement("a");
  a.href = url;
  // 用批次名区分多份报告，替换文件名禁用字符
  a.download =
    r.title.replace(/[\\/:*?"<>|]/g, "_").slice(0, 65) + "-评测报告.txt";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
</script>
<template>
  <section class="review">
    <div class="between">
      <h3>{{ questions ? "分项表现 · 效率与风险" : "评测结论" }}</h3>
      <button @click="download">
        <Download />{{ questions ? "下载整批报告" : "下载报告" }}
      </button>
    </div>
    <p class="lead">{{ report.conclusion }}</p>
    <!-- 详细数表和雷达图按需展开，不占用模型结论首屏 -->
    <VerdictSummary
      v-if="questions"
      :report="report"
      :questions="questions"
      @locate="(n) => emit('locate', n)"
    />
    <component
      :class="{ 'result-fold': questions }"
      :is="questions ? 'details' : 'div'"
      ><summary v-if="questions">补充统计与能力雷达图</summary>
      <div class="plot">
        <svg
          v-if="report.axes.length"
          viewBox="0 0 340 235"
          aria-label="五项能力综合均分雷达图"
          role="img"
        >
          <polygon
            v-for="v in [25, 50, 75, 100]"
            :points="points(Array(5).fill(v))"
            stroke="#dee6f2"
            fill="none"
          />
          <g v-for="(k, i) in report.axes">
            <line
              x1="170"
              y1="120"
              :x2="xy(i, 89)[0]"
              :y2="xy(i, 89)[1]"
              stroke="#dee6f2"
            />
            <text
              :x="xy(i, 123)[0]"
              :y="xy(i, 109)[1] + 4"
              text-anchor="middle"
              font-size="12"
              fill="#546885"
            >
              {{ k }}
            </text>
          </g>
          <polygon
            v-for="(m, i) in report.metrics"
            :points="points(m.axes)"
            :fill="colors[i]"
            fill-opacity=".08"
            :stroke="colors[i]"
            stroke-width="2"
          >
            <title>{{ m.name }} · {{ m.axes.join(" / ") }} 分</title>
          </polygon>
        </svg>
        <div class="bars">
          <div v-for="(m, i) in report.metrics" :style="{ '--hue': colors[i] }">
            <div class="between">
              <b>{{ m.name }}</b><strong
                >{{ report.unit }} {{ m.value ?? "—"
                }}{{ m.value != null ? " 分" : "" }}</strong
              >
            </div>
            <div class="rail">
              <div :style="{ width: (m.value || 0) + '%' }"></div>
            </div>
            <!-- 同屏列出命中数和分母，避免小样本百分比被误读 -->
            <div v-if="m.breakdown" class="breakdown">
              <span v-for="d in m.breakdown"
                >{{ d.name }}<strong>{{ d.value }}</strong></span
              >
            </div>
            <small
              >{{ m.note }}　·　平均 {{ m.seconds ?? "—" }} 秒　·　{{
                m.tokens ?? "—"
              }}
              Token</small
            >
          </div>
        </div>
      </div>
    </component>
    <details class="result-fold">
      <summary>自动评测报告 · 查看依据与差异</summary>
      <p v-for="line in report.lines">{{ line }}</p>
    </details>
  </section>
</template>
<style scoped>
/* 每行同时提供数值和色条，窄屏保留相同判读顺序 */
.review {
  margin: 14px 0 18px;
  overflow-wrap: anywhere;
}
.lead {
  color: #22416d;
  background: #f2f6ff;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 14px;
}
.plot {
  display: flex;
  align-items: center;
  gap: 24px;
  flex-wrap: wrap;
}
.plot svg {
  width: min(340px, 100%);
  height: auto;
  margin: auto;
}
.bars {
  flex: 1 1 330px;
  display: grid;
  gap: 17px;
  min-width: 0;
}
.bars b {
  color: var(--hue);
}
.bars strong {
  font-size: 13px;
}
.breakdown {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
  gap: 6px;
  background: #f6f9fd;
  border-radius: 10px;
  padding: 10px 12px;
  margin: 10px 0;
  color: #516681;
  font-size: 12px;
}
.breakdown strong {
  display: block;
  color: #193450;
  font-variant-numeric: tabular-nums;
  margin-top: 4px;
}
.rail {
  background: #edf1f7;
  border-radius: 8px;
  height: 8px;
  margin: 8px 0;
  overflow: hidden;
}
.rail div {
  height: 100%;
  background: var(--hue);
}
details {
  margin-top: 14px;
  border-top: 1px solid var(--line);
  padding-top: 5px;
}
summary {
  color: #315bcc;
  font-size: 13px;
  cursor: pointer;
}
</style>
