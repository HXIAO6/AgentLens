<script setup lang="ts">
import { computed, ref, watch } from "vue";
import TokenChart from "./TokenChart.vue";
import type { Row } from "./state";
import { tokenPeriods } from "./tokenPeriods";
const props = defineProps<{ samples: Row[] }>();
const emit = defineEmits<{ locate: [id: number] }>();
// 空白边界跟随观测数据，手动指定时按浏览器本地时间解释，结束分钟不计入。
const minutes = ref(5),
  from = ref(""),
  to = ref(""),
  limit = ref(8);
const start = computed(() =>
  from.value ? Date.parse(from.value) / 1000 : -Infinity,
);
const end = computed(() => (to.value ? Date.parse(to.value) / 1000 : Infinity));
const report = computed(() =>
  tokenPeriods(props.samples, minutes.value, start.value, end.value),
);
const peak = computed(() =>
  report.value.rows.reduce((n, r) => Math.max(n, r.total), 1),
);
watch([minutes, from, to], () => (limit.value = 8));
const fmt = (n: number | null) => (n == null ? "—" : n.toLocaleString("zh-CN"));
const time = (t: number) =>
  new Date(t * 1000).toLocaleTimeString("zh-CN", {
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
  });
const date = (t: number) => new Date(t * 1000).toLocaleDateString("zh-CN");
</script>
<template>
  <section class="periods">
    <div class="period-heading">
      <h4>分时 Token 消耗</h4>
      <div role="group" aria-label="统计间隔">
        <button
          v-for="n in [1, 5, 15, 60]"
          :aria-pressed="minutes === n"
          @click="minutes = n"
        >
          {{ n === 60 ? "1 小时" : n + " 分钟" }}
        </button>
      </div>
    </div>
    <p v-if="!samples.length">
      尚未收到带时间的 Token 读数，无法计算分时用量。
    </p>
    <template v-else>
      <div class="range">
        <label
          >从 <input type="datetime-local" v-model="from" aria-label="开始时间"
        /></label>
        <label
          >到 <input type="datetime-local" v-model="to" aria-label="结束时间"
        /></label>
        <button
          @click="
            from = '';
            to = '';
          "
          :disabled="!from && !to"
        >
          全部时段
        </button>
      </div>
      <p v-if="!(start < end)" role="alert">结束时间要晚于开始时间。</p>
      <template v-else>
        <div class="totals">
          <span
            >{{ from || to ? "所选时段" : "本次观测" }}已统计
            <b>{{ report.count ? fmt(report.total) : "—" }}</b> Token</span
          ><small
            >最近上报 {{ date(samples.at(-1)!.ts) }}
            {{ time(samples.at(-1)!.ts) }}</small
          >
        </div>
        <!-- 优先看趋势，保留按时间查数的明细表和键盘定位入口。 -->
        <TokenChart
          v-if="report.count"
          :rows="report.rows"
          :minutes="minutes"
          @locate="emit('locate', $event)"
        />
        <p v-else-if="report.rows.length">
          目前仅有基线，收到下一次有效读数后将显示柱状图。
        </p>
        <p v-else>该时段没有用量上报，请调整时间范围。</p>
        <details v-if="report.rows.length" class="period-details">
          <summary>查看分时明细 · {{ report.rows.length }} 个时段</summary>
          <div class="period-table">
            <table>
              <thead>
                <tr>
                  <th>本地时间 · 最新在前</th>
                  <th>消耗量</th>
                  <th>输入</th>
                  <th>其中缓存命中</th>
                  <th>输出</th>
                  <th>查看读数</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row of report.rows.slice(0, limit)" :key="row.start">
                  <td>
                    <small>{{ date(row.start) }}</small>{{ time(row.start) }} –
                    {{
                      date(row.start) === date(row.end)
                        ? ""
                        : date(row.end) + " "
                    }}{{ time(row.end)
                    }}<sup v-if="row.cross" title="含跨时段上报"> *</sup>
                  </td>
                  <template v-if="row.count">
                    <td>
                      <div class="measure">
                        <i
                          :style="{ width: (100 * row.total) / peak + '%' }"
                        ></i
                        ><b>{{ fmt(row.total) }}</b>
                      </div>
                    </td>
                    <td>{{ fmt(row.input) }}</td>
                    <td>{{ fmt(row.cached) }}</td>
                    <td>{{ fmt(row.output) }}</td>
                    <td>
                      <button @click="emit('locate', row.id)">末次上报</button>
                    </td>
                  </template>
                  <td v-else colspan="5">仅有基线，暂无法计算</td>
                </tr>
              </tbody>
            </table>
          </div>
          <button v-if="limit < report.rows.length" @click="limit += 12">
            查看更早时段
          </button>
        </details>
        <small class="note"
          >按上报时间统计，含开始、不含结束。*
          表示含跨时段的增量，无法精确拆分。无上报的时段留白，长间隔用省略号表示，缺少读数用
          — 表示。<template v-if="report.baselines"
            >有 {{ report.baselines }} 次读数仅作基线，未计入消耗。</template
          ></small
        >
      </template>
    </template>
  </section>
</template>
<style scoped>
/* 用量条共用同一最大值，保留可直接对照的数字。窄屏只横向滚动表格。 */
.periods {
  margin-top: 20px;
  border-top: 1px solid #e1e9f4;
  padding-top: 16px;
  min-width: 0;
}
.period-heading,
.range,
.range label,
.totals {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}
.period-heading,
.totals {
  justify-content: space-between;
}
.periods h4 {
  margin: 0;
}
.period-heading div {
  background: #eef3fa;
  border-radius: 10px;
  padding: 3px;
}
.periods button {
  padding: 6px 10px;
  font-size: 12px;
}
.period-heading button {
  background: transparent;
  border: 0;
}
.period-heading button[aria-pressed="true"] {
  background: #244573;
  color: white;
}
.range {
  margin: 14px 0;
  color: #526582;
  font-size: 13px;
}
.range input {
  width: auto;
  max-width: 100%;
  font-size: 13px;
  padding: 7px;
}
.totals {
  background: linear-gradient(100deg, #edf4ff, #effaf9);
  padding: 12px 14px;
  border-radius: 10px;
}
.totals b {
  font-size: 21px;
  color: #214fc9;
  margin: 0 6px;
}
.period-details summary {
  cursor: pointer;
  color: #2956bd;
  font-size: 13px;
  font-weight: 600;
  padding: 10px 0;
}
.period-table {
  overflow: auto;
  max-height: 440px;
  margin: 12px 0;
}
table {
  width: 100%;
  min-width: 690px;
  font-variant-numeric: tabular-nums;
}
.periods td,
.periods th {
  text-align: right;
  white-space: nowrap;
  padding: 9px;
}
.periods td:first-child,
.periods th:first-child {
  text-align: left;
}
td small {
  display: block;
}
.measure {
  min-width: 100px;
  position: relative;
  padding: 6px 8px;
}
.measure i {
  position: absolute;
  inset: 0 auto 0 0;
  background: #d9efef;
  border-radius: 6px;
}
.measure b {
  position: relative;
  color: #116966;
}
.note {
  display: block;
  margin-top: 8px;
}
sup {
  color: #ad5806;
}
</style>
