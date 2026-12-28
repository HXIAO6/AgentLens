<script setup lang="ts">
// 与导航共用入口名称，保持旧链接和记录可用
import { pages } from "./navigation";
// 首页和结果页共用批次汇总。多模型只按智能体版本分组，不使用可重名的显示名
import { computed, ref, watch } from "vue";
import { db, runs, busy, go, batch, source, stamp, type Row } from "./state";
import { ArrowUpRight, Layers3 } from "lucide-vue-next";
const props = defineProps<{ compact?: boolean }>();
const limit = ref(10);
const groups = computed(() => {
  // 先筛选出命中的批次，再用完整记录汇总，避免搜索一个模型后把对比组显示成单模型
  const selected = new Set(runs.value.map((row) => row.batch));
  const map = new Map<string, Row[]>();
  for (const row of db.runs) {
    if (!selected.has(row.batch)) continue;
    if (props.compact && row.source === "演示") continue;
    if (!map.has(row.batch)) map.set(row.batch, []);
    map.get(row.batch)!.push(row);
  }
  return (
    [...map.values()]
      // 纯观测与临时执行不占用首页，仍能从运行明细检索原始记录
      .filter(
        (rows) =>
          !props.compact ||
          rows.some((r) => r.passed != null || r.assessment || busy(r)),
      )
      .map((rows) => {
        const r = rows[0],
          models = new Set(rows.map((t) => t.agent.id + "-" + t.agent.version)),
          pending = rows.filter(busy).length;
        return {
          id: r.batch,
          title:
            r.source === "演示"
              ? "系统演示"
              : r.batch_name ||
                (models.size > 1
                  ? [...new Set(rows.map((t) => t.agent.model))].join(" / ")
                  : r.agent.name),
          models: models.size,
          total: rows.length,
          date: stamp(r.date),
          pending,
          failed: rows.filter((t) => t.status === "失败").length,
          review: rows.filter((t) => t.assessment === "待复核").length,
          demo: r.source === "演示",
        };
      })
      .sort((a, b) => b.date.localeCompare(a.date))
  );
});
watch(groups, () => {
  if (limit.value > groups.value.length + 10) limit.value = 10;
});
function open(g: Row, details = false) {
  go(details || g.pending || g.demo ? 4 : 6);
  if (g.demo) source.value = "演示";
  batch.value = g.id;
}
</script>
<template>
  <article class="batches">
    <div class="between">
      <h3>{{ compact ? "最近评测" : "评测批次" }}</h3>
      <button v-if="compact" class="link" @click="go(6)">
        {{ pages[6][0] }} <ArrowUpRight /></button
      ><small v-else>共 {{ groups.length }} 个批次</small>
    </div>
    <p v-if="!compact">筛选用于查找批次，点开后显示整批结果。</p>
    <div
      v-for="g in groups.slice(0, compact ? 3 : limit)"
      :key="g.id"
      class="entry"
    >
      <Layers3 class="tile" />
      <div class="name">
        <strong>{{ g.title }}</strong><small
          >{{ g.date }}　·　{{ g.models }} 个智能体　·　{{
            g.total
          }}
          次任务</small
        >
      </div>
      <span :class="['outcome', { warn: g.failed || g.pending }]"
        >{{
          g.pending
            ? "进行中 " + (g.total - g.pending) + "/" + g.total
            : g.failed
              ? g.failed + " 次执行失败"
              : "已结束"
        }}{{ g.review ? " · " + g.review + " 暂不计分" : "" }}</span
      >
      <button
        v-if="!compact && !g.pending && !g.demo"
        class="plain"
        @click="open(g, true)"
      >
        运行明细
      </button>
      <button @click="open(g)">
        {{
          g.pending
            ? "查看进度"
            : g.demo
              ? "运行明细"
              : g.models > 1
                ? "查看对比"
                : "查看结果"
        }}
        <ArrowUpRight />
      </button>
    </div>
    <p v-if="!groups.length">
      {{
        compact
          ? "还没有实际评测。选择一个智能体，勾选内置用例即可开始。"
          : "没有匹配的批次，请调整筛选条件。"
      }}
    </p>
    <button
      v-if="!compact && groups.length > limit"
      class="link"
      @click="limit += 10"
    >
      加载更多批次
    </button>
  </article>
</template>
<style scoped>
/* 同行排列日期、模型数和进度，窄屏时操作换行 */
.batches {
  margin-top: 20px;
}
.entry {
  display: flex;
  align-items: center;
  gap: 16px;
  border-top: 1px solid var(--line);
  padding: 17px 0;
  flex-wrap: wrap;
}
.entry:last-child {
  padding-bottom: 0;
}
.between {
  margin-bottom: 15px;
}
.name {
  flex: 1;
  min-width: min(230px, 100%);
  overflow-wrap: anywhere;
}
.name small {
  display: block;
  margin-top: 7px;
  font-size: 12px;
}
.outcome {
  font-size: 12px;
  color: #087666;
  background: #ebf8f4;
  border-radius: 7px;
  padding: 6px 9px;
}
.warn {
  color: #965719;
  background: #fff5e7;
}
.entry button svg {
  width: 15px;
}
@media (max-width: 650px) {
  .entry {
    gap: 10px;
  }
  .entry > .tile {
    display: none;
  }
  .name {
    flex-basis: 100%;
  }
  .outcome {
    margin-right: auto;
  }
}
</style>
