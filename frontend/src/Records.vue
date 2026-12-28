<script setup lang="ts">
// 与导航共用入口名称，保持旧链接和记录可用
import { pages } from "./navigation";
// 此页面独立管理交互状态，通过公共数据层访问后端

import CaseCompare from "./CaseCompare.vue";
import { ref, computed, watch } from "vue";
import { ChevronRight, Search, Download } from "lucide-vue-next";
import {
  db,
  write,
  stamp,
  batch,
  page,
  search,
  agent,
  status,
  source,
  days,
  runs,
  busy,
  reset,
  go,
  download,
  show,
} from "./state";
const exporting = ref(false),
  more = ref(false);
// 页面切换时收起辅助区，避免误导出其他批次
watch([page, batch], () => {
  exporting.value = false;
  more.value = false;
  alertsOnly.value = false;
});
// 切换分析页时保留批次和数据来源，避免把不同实验合并
function follow(i: number) {
  const group = batch.value;
  const filter = source.value;
  go(i);
  batch.value = group;
  source.value = filter;
}
// 在运行明细内切换异常筛选，保持原批次和来源
const alertsOnly = ref(false);
const batchRows = computed(() =>
  db.runs.filter((r) => r.batch === batch.value),
);
const remaining = computed(() => batchRows.value.filter(busy).length);
// 过往批次按本次实验的最早时间显示，编号仅供内部关联
const labels = computed(() => {
  const map = new Map<string, string>();
  const models = new Map<string, Set<string>>();
  const dates = new Map<string, string>();
  for (const r of db.runs) {
    if (!models.has(r.batch)) models.set(r.batch, new Set());
    models.get(r.batch)!.add(r.agent.model);
    dates.set(r.batch, stamp(r.date));
  }
  // 早期批次可能包含多个模型，不能借用某一个智能体的名字
  const used = new Map<string, number>();
  for (const r of db.runs) {
    if (map.has(r.batch)) continue;
    const modelSet = models.get(r.batch)!;
    const fallback =
      modelSet.size > 1
        ? "模型对比 · " + modelSet.size + " 个模型"
        : r.agent.name;
    let name =
      r.source === "演示"
        ? "系统演示"
        : r.batch_name || fallback + " · " + dates.get(r.batch);
    const n = (used.get(name) || 0) + 1;
    used.set(name, n);
    if (n > 1) name += " · " + dates.get(r.batch) + "（" + n + "）";
    map.set(r.batch, name);
  }
  return map;
});
async function rename() {
  const name = prompt("设置批次名称", labels.value.get(batch.value));
  if (name?.trim())
    await write(
      "batch-name/" + batch.value,
      { name: name.trim() },
      "已更新批次名称",
    );
}
const order = ref("new");
const index = ref(1);
const filtered = computed(() => {
  const list =
    page.value === 4 && alertsOnly.value
      ? runs.value.filter((r) => r.alerts.length)
      : runs.value;
  return order.value === "old" && page.value > 0 ? [...list].reverse() : list;
});
const rows = computed(() =>
  filtered.value.slice((index.value - 1) * 10, index.value * 10),
);
watch(
  [alertsOnly, search, source, agent, batch, status, days, page, order],
  () => (index.value = 1),
);
</script>
<template>
  <article v-if="page === 4 || !batch || more" class="row filters">
    <label
      ><Search /><input placeholder="搜索任务、模型、批次" v-model="search"
    /></label>
    <select aria-label="数据来源" v-model="source">
      <option value="默认">
        {{
          db.runs.some((r) => r.source !== "演示")
            ? "我的运行记录"
            : "内置演示记录"
        }}
      </option>
      <option value="">全部来源</option>
      <option v-for="s in new Set(db.runs.map((r) => r.source))">
        {{ s }}
      </option>
    </select>
    <button v-if="!batch || page === 4" class="link" @click="more = !more">
      {{ more ? "收起筛选" : "更多筛选" }}
    </button>
    <template v-if="more">
      <select v-model="agent">
        <option value="">全部智能体</option>
        <option v-for="a in db.agents" :value="a.id">{{ a.name }}</option>
      </select>
      <select v-model="days">
        <option :value="0">全部时间</option>
        <option :value="7">近 7 天</option>
        <option :value="30">近 30 天</option>
      </select>
      <select v-model="status">
        <option value="">全部状态</option>
        <option v-for="s in new Set(db.runs.map((r) => r.status))">
          {{ s }}
        </option>
      </select>
      <select
        aria-label="批次筛选"
        v-model="batch"
        style="max-width: min(310px, 100%)"
      >
        <option value="">全部批次</option>
        <option v-for="[id, name] in labels" :value="id">
          {{ name }}
        </option>
      </select>
      <select v-if="page === 4" v-model="order" aria-label="执行时间排序">
        <option value="new">最新执行优先</option>
        <option value="old">最早执行优先</option>
      </select>
    </template>
    <button v-if="batch && batch !== 'sample'" class="link" @click="rename">
      重命名批次
    </button>
    <button
      class="link"
      @click="
        reset();
        more = false;
        order = 'new';
        alertsOnly = false;
      "
    >
      重置
    </button>
  </article>
  <div class="between actions" v-if="page === 4 || batch">
    <div class="row">
      <template v-if="batch"
        ><strong>{{ labels.get(batch) || "批次不存在" }}</strong
        ><small
          >{{ batchRows.length - remaining }} /
          {{ batchRows.length }} 已结束</small
        ></template
      >
      <small v-if="batch && runs.length !== batchRows.length"
        >筛选后 {{ runs.length }} 条</small
      >
      <label v-if="page === 4"
        ><input type="checkbox" v-model="alertsOnly" />仅看异常</label
      >
    </div>
    <div class="row">
      <button v-if="page === 6 && batch" @click="more = !more">
        {{ more ? "收起筛选" : "筛选与重命名" }}
      </button>
      <button v-if="batch" class="primary" @click="follow(page === 4 ? 6 : 4)">
        {{ page === 4 ? "查看" + pages[6][0] : pages[4][0] }}
      </button>
      <button @click="exporting = !exporting">
        <Download />{{ page === 6 ? "导出原始记录" : "导出" }}
      </button>
    </div>
  </div>
  <article v-if="exporting">
    <h3>本次导出 · {{ filtered.length }} 条</h3>
    <p>
      HTML 适合浏览和打印，Excel 用于统计，JSON
      包含详细轨迹。分享前请检查敏感信息。
    </p>
    <div class="row">
      <button
        v-for="fmt in ['html', 'xlsx', 'json']"
        @click="download(fmt, filtered)"
        :disabled="!filtered.length"
      >
        <Download />{{ fmt.toUpperCase() }}
      </button>
    </div>
  </article>
  <!-- 明细筛选只影响原始记录，避免悄悄改变整批比较的样本 -->
  <CaseCompare v-if="page === 6 && batch" :rows="batchRows" :key="batch" />
  <article v-if="page === 4" class="records">
    <div class="between">
      <h3>{{ alertsOnly ? "异常任务" : "执行列表" }}</h3>
      <small>共 {{ filtered.length }} 条</small>
    </div>
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>任务指令</th>
            <th>来源</th>
            <th>智能体 / 模型</th>
            <th>状态</th>
            <th>{{ alertsOnly ? "告警" : "验收" }}</th>
            <th>耗时</th>
            <th>执行时间</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr class="click" v-for="r in rows" @click="show('执行轨迹', r)">
            <td>
              <b :title="r.prompt">{{ r.prompt }}</b><br /><small>{{
                labels.get(r.batch)
              }}</small>
            </td>
            <td>
              <em>{{ r.source }}</em>
            </td>
            <td :title="r.agent.name">
              {{ r.agent.name }}<br /><small>{{ r.agent.model }}</small>
            </td>
            <td>
              <span
                class="badge"
                :class="{
                  bad: r.status === '失败',
                  good: r.status === '完成',
                }"
                ><i />{{ r.status }}</span
              >
            </td>
            <td>
              {{
                alertsOnly
                  ? r.alerts.map((a) => a.name).join("、")
                  : r.manual != null
                    ? r.manual
                      ? "人工通过"
                      : "人工未通过"
                    : r.assessment ||
                      (r.passed == null
                        ? "待判定"
                        : r.passed
                          ? "通过"
                          : "未通过")
              }}
            </td>
            <td>
              {{ r.external ? "—" : r.ms + " ms" }}
            </td>
            <td>{{ r.date.slice(5, 19).replace("T", " ") }}</td>
            <td>
              <button class="plain" title="查看轨迹">
                <ChevronRight />
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="!rows.length">
      {{
        alertsOnly
          ? "当前范围没有命中规则的任务。切换来源或调整检测规则后，可在轨迹详情中重新分析。"
          : "没有匹配的记录，请调整筛选条件。"
      }}
    </p>
    <div class="row pager" v-if="page && filtered.length > 10">
      <button :disabled="index === 1" @click="index--">上一页</button
      >{{ index }} / {{ Math.ceil(filtered.length / 10)
      }}<button :disabled="index * 10 >= filtered.length" @click="index++">
        下一页
      </button>
    </div>
  </article>
</template>

<style scoped>
/* 关联操作紧邻当前批次，导出跟随筛选范围 */
.actions {
  margin: 16px 0;
  gap: 12px;
  flex-wrap: wrap;
}
.actions .row {
  flex-wrap: wrap;
}
.actions label {
  font-size: 13px;
}
.records {
  margin-top: 15px;
}
</style>
