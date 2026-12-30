<script setup lang="ts">
// 视图只消费已脱敏的结构化分析，点击任一证据可返回时间线。
import TokenPeriods from "./TokenPeriods.vue";
import { computed } from "vue";
import type { Row } from "./state";
import { ChevronRight, GitBranch, Timer } from "lucide-vue-next";
const p = defineProps<{ mode: string; data: Row; run: Row }>();
const emit = defineEmits<{ locate: [id: number] }>();
const last = computed(() => p.data.samples.at(-1));
const num = (v?: number) => (v == null ? "未上报" : v.toLocaleString());
const clock = (ts: number) =>
  new Date(ts * 1000).toLocaleTimeString("zh-CN", { hour12: false });
</script>
<template>
  <!-- 阶段索引和事件明细共用同一份轨迹，默认收起以保留实时事件空间。 -->
  <details
    class="lens-panel phase-index"
    v-if="mode === '时间线' && data.phases.length"
    :key="run.id"
  >
    <summary>
      <GitBranch /> 按阶段查看 · {{ data.phases.length }} 个阶段
      <small>最近一步 · {{ data.phases.at(-1)?.name }}</small
      ><ChevronRight />
    </summary>
    <div class="lens-flow">
      <details v-for="(g, i) in data.phases" :key="g.id">
        <summary>
          <b>{{ Number(i) + 1 }}</b>{{ g.name }}
          <small>{{ clock(g.ts) }} · {{ g.steps.length }} 次调用</small
          ><strong v-if="g.errors">{{ g.errors }} 次异常</strong
          ><ChevronRight />
        </summary>
        <button v-for="s in g.steps" @click="emit('locate', s.id)">
          <span>#{{ s.id }}　{{ s.action || s.title }}</span
          ><small :class="{ bad: s.result?.alert }"
            >{{ s.result?.title || "未见返回" }}
            {{
              s.result?.elapsed != null ? s.result.elapsed + " ms" : ""
            }}</small
          >
        </button>
      </details>
    </div>
  </details>
  <section v-else-if="mode === '资源消耗'" class="lens-panel">
    <h3>
      <Timer />资源消耗
      <small>{{
        last?.increment
          ? "本次观测累计 · 含缓存命中"
          : "客户端累计读数，可能包含接入前的用量"
      }}</small>
    </h3>
    <div class="lens-metrics">
      <div
        v-for="[k, v] in [
          ['累计 Token', last?.total ?? run.total],
          ['输入', last?.input],
          ['其中缓存命中', last?.cached],
          ['输出', last?.output],
        ]"
      >
        {{ k }}<b>{{ num(v) }}</b>
      </div>
    </div>
    <p v-if="last?.window">
      最近一次用量 / 上下文窗口约 {{ num(last.context) }} /
      {{ num(last.window) }}
      {{
        last.context != null
          ? "（" + ((100 * last.context) / last.window).toFixed(1) + "%）"
          : ""
      }}
      · 记录到 {{ data.compactions }} 次压缩
    </p>
    <p v-else>客户端未提供上下文窗口信息。未上报的用量不按零计算。</p>
    <TokenPeriods
      :key="run.id"
      :samples="data.samples"
      @locate="emit('locate', $event)"
    />
    <h4>最耗时的调用 · 前五项</h4>
    <p v-if="!data.elapsed.length">暂无可配对的耗时数据。</p>
    <button
      class="lens-time"
      v-for="e in data.elapsed.slice(0, 5)"
      @click="emit('locate', e.id)"
    >
      <span>#{{ e.id }}　{{ e.tool }} · {{ clock(e.ts) }}</span
      ><i
        :style="{
          width: (100 * e.elapsed) / (data.elapsed[0].elapsed || 1) + '%',
        }"
      ></i
      >{{ num(e.elapsed) }} ms <ChevronRight />
    </button>
    <!-- 概览按工具归组。点击异常直接定位证据，无需再翻找时间线。 -->
    <details v-if="data.toolStats.length" class="ob-summary">
      <summary>工具调用明细 · {{ data.toolStats.length }} 类</summary>
      <div>
        <table>
          <thead>
            <tr>
              <th>工具</th>
              <th>调用</th>
              <th>未见返回</th>
              <th>异常返回</th>
              <th>平均耗时</th>
              <th>定位</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in data.toolStats" :key="r.name">
              <td>{{ r.name }}</td>
              <td>{{ r.count }}</td>
              <td>{{ r.count - r.returned }}</td>
              <td :class="{ bad: r.errors }">{{ r.errors }}</td>
              <td>
                {{
                  r.timed
                    ? Math.round(r.time / r.timed).toLocaleString() + " ms"
                    : "—"
                }}
              </td>
              <td>
                <button @click="emit('locate', r.lastError ?? r.latest)">
                  {{ r.lastError ? "最近异常" : "最近调用" }}<ChevronRight />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <small
        >平均耗时只统计已记录时长的调用。未见返回可能是执行中或日志不完整。</small
      >
    </details>
  </section>
</template>
<style scoped>
/* 点击一整行即可展开，图标随展开状态旋转。 */
.phase-index {
  margin-bottom: 12px;
  padding: 0 18px;
}
.phase-index > summary {
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  font-weight: 600;
  padding: 14px 0;
}
.phase-index > summary svg {
  color: #3862b3;
}
.phase-index > summary svg:last-child {
  margin-left: auto;
}
.phase-index[open] > summary svg:last-child {
  transform: rotate(90deg);
}
.lens-flow {
  max-height: 320px;
  overflow: auto;
  padding-bottom: 12px;
}
@media (max-width: 600px) {
  .phase-index > summary small {
    display: none;
  }
}
</style>
