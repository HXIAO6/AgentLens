<script setup lang="ts">
// 共享紧凑卡片，选择状态由当前页面维护
import ChoiceCard from "./ChoiceCard.vue";
// 同一个入口路由到不同结果视图，保留历史模型批次的收藏地址
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import {
  ChartNoAxesCombined,
  Database,
  Workflow,
  Trash2,
  RotateCcw,
  ChevronRight,
  Search,
} from "lucide-vue-next";
import { approveJudge } from "./judging";
import { db, api, batch, go, say, stamp, refresh, type Row } from "./state";
import { pages } from "./navigation";
import Records from "./Records.vue";
import Bench from "./Bench.vue";
const props = defineProps<{ compact?: boolean }>();
const list = ref<Row[]>([]),
  keyword = ref(""),
  kind = ref(0),
  removed = ref(false),
  limit = ref(10),
  error = ref(""),
  pending = ref(false);
const icons: Record<number, any> = {
  3: ChartNoAxesCombined,
  13: Database,
  14: Workflow,
};
const current = computed(() => (props.compact ? "" : batch.value));
const cards = computed(() =>
  list.value.filter((c) => c.hidden === removed.value),
);
const shown = computed(() =>
  cards.value.filter(
    (c) =>
      (!kind.value || kind.value === c.kind) &&
      [c.name, ...c.models]
        .join(" ")
        .toLowerCase()
        .includes(keyword.value.trim().toLowerCase()),
  ),
);
// 全选覆盖当前筛选下所有可删除批次，切换条件时清空勾选，避免误删不可见记录
const checked = ref<string[]>([]);
const eligible = (c: Row) =>
  !c.pending && !c.judge?.active && c.status !== "运行中";
const deletable = computed(() => shown.value.filter(eligible));
const chosen = computed(() =>
  deletable.value.filter((c) => checked.value.includes(c.id)),
);
watch([kind, keyword, removed, current], () => {
  limit.value = 10;
  checked.value = [];
});
watch(deletable, () => {
  checked.value = chosen.value.map((c) => c.id);
});
async function eraseSelected(rows: Row[]) {
  if (!rows.length || pending.value) return;
  if (!db.bulkResults) return say("请重启后台后使用批量永久删除");
  const total = rows.reduce((n, c) => n + c.count, 0);
  const names =
    rows
      .slice(0, 5)
      .map((c) => c.name)
      .join("、") + (rows.length > 5 ? " 等" : "");
  if (
    !confirm(
      "永久删除 " +
        rows.length +
        " 个批次，共 " +
        total +
        " 条记录？\n" +
        names +
        "\n将删除对应的评分、运行记录和轨迹，保留源数据集、独立观测会话及工作区文件。无法撤销。",
    )
  )
    return;
  pending.value = true;
  try {
    await api("results/delete-selected", {
      confirm: true,
      items: Object.fromEntries(rows.map((c) => [c.id, c.count])),
    });
    checked.value = [];
    await refresh();
    await load();
    say("已永久删除 " + rows.length + " 个批次");
  } catch (e) {
    say(String(e));
    await load();
  } finally {
    pending.value = false;
  }
}
let timer = 0,
  serial = 0;
async function load() {
  clearTimeout(timer);
  const mark = ++serial;
  if (current.value) return;
  try {
    const data = await api("results");
    if (mark !== serial) return;
    list.value = data;
    error.value = "";
    if (list.value.some((c) => c.pending || c.judge?.active))
      timer = window.setTimeout(load, 2000);
  } catch (e) {
    if (mark === serial) error.value = String(e);
  }
}
onMounted(load);
watch(current, load);
onUnmounted(() => {
  serial++;
  clearTimeout(timer);
});
function open(id: string) {
  if (props.compact) go(6);
  batch.value = id;
  window.scrollTo(0, 0);
}
// 永久删除只走新接口。旧服务没有该能力时不能用隐藏冒充删除
async function changeResult(c: Row, restore = false) {
  if (pending.value) return;
  if (!restore) {
    if (!db.permanentDelete)
      return say("请先重启后台，当前版本不支持永久删除批次。");
    const detail = c.passive
      ? "仅删除本次对比，源记录可在历史会话中单独删除。"
      : c.kind === 14
        ? "将删除该批次的任务结果和轨迹，保留工作区文件。"
        : "将删除该批次的运行记录、轨迹和评分，保留原始数据集。";
    if (
      !confirm(
        "永久删除「" +
          c.name +
          "」共 " +
          c.count +
          " 条记录？\n" +
          detail +
          "此操作不可撤销。",
      )
    )
      return;
  }
  pending.value = true;
  try {
    const key = "results/" + encodeURIComponent(c.id);
    await api(
      key +
        (restore
          ? "/visibility?hidden=false"
          : "/delete?confirm=true&count=" + c.count),
      {},
    );
    await refresh();
    await load();
    say(restore ? "已恢复该批次" : "已永久删除该批次");
  } catch (e) {
    say(String(e));
  } finally {
    pending.value = false;
  }
}
async function repeat(c: Row, repair = false) {
  if (pending.value) return;
  pending.value = true;
  try {
    // 外部智能体只允许被动观测。
    if (c.kind === 14) return;
    // 修订重测只取有问题的题，确认实际题量，防止旧服务忽略选项后提交全卷
    const spec = await api(
      "results/" + c.id + "/repeat" + (repair ? "?repair=true" : ""),
    );
    if (
      repair &&
      (spec.cases.length !== c.repairCount ||
        spec.cases.some((q: Row) => !["3.1", "3.2"].includes(q.probe?.version)))
    )
      throw Error("修订题目已变化，请刷新批次");
    if (
      !confirm(
        (repair
          ? "仅重测 " + spec.cases.length + " 道受影响题，使用新版题库。"
          : "") +
          "按当前模型配置重新执行「" +
          c.name +
          "」，可能产生费用，结果另存为新批次。",
      )
    )
      return;
    // 重新执行模型批次也需要确认固定裁判，外部智能体走独立验收
    if (
      !approveJudge(
        db.agents.filter((a) => spec.agents.includes(a.id)).map((a) => a.model),
      )
    )
      return;
    const id = await api("batch", {
      ...spec,
      name: c.name.slice(0, 52) + (repair ? " · 修订题重测" : " · 重测"),
      judge_id: db.judge.id,
    });
    await refresh();
    open(id);
  } catch (e) {
    say(String(e));
  } finally {
    pending.value = false;
  }
}
function best(c: Row) {
  if (!c.scores.length) return "暂无共同成绩";
  const max = Math.max(...c.scores.map((m: Row) => m.score));
  const leaders = c.scores.filter((m: Row) => m.score === max);
  return (
    (leaders.length === 1 ? leaders[0].name : leaders.length + " 方并列") +
    " · " +
    max +
    " 分"
  );
}
</script>
<template>
  <template v-if="!current">
    <div class="library" :class="{ compact }">
      <div class="between bar" v-if="compact">
        <h3>最近评测</h3>
        <button class="link" @click="go(6)">{{ pages[6][0] }} →</button>
      </div>
      <template v-else>
        <div class="tabs" role="group" aria-label="评测分类">
          <ChoiceCard
            v-for="id in [0, 3, 13, 14]"
            :key="id"
            button
            :selected="kind === id"
            :icon="
              id === 0
                ? 'radar'
                : id === 3
                  ? 'chart'
                  : id === 13
                    ? 'data'
                    : 'flow'
            "
            :heading="id ? pages[id][0] : '全部评测'"
            :detail="
              cards.filter((c) => !id || c.kind === id).length + ' 个批次'
            "
            @click="kind = id"
          />
        </div>
        <div class="between bar">
          <div class="row">
            <label
              ><Search /><input
                type="search"
                v-model="keyword"
                placeholder="搜索批次、模型或智能体" /></label
            ><small>最新优先 · {{ shown.length }} 个批次</small>
          </div>
          <button
            v-if="removed || list.some((c) => c.hidden)"
            class="link"
            @click="
              removed = !removed;
              kind = 0;
              keyword = '';
            "
          >
            <Trash2 />{{ removed ? "返回全部" : "旧版回收站" }}
          </button>
        </div>
        <div class="bulk row" v-if="shown.length">
          <label
            ><input
              type="checkbox"
              aria-label="全选可删除批次"
              :checked="
                !!deletable.length && chosen.length === deletable.length
              "
              :indeterminate="
                chosen.length > 0 && chosen.length < deletable.length
              "
              :disabled="pending || !deletable.length"
              @change="
                checked =
                  chosen.length === deletable.length
                    ? []
                    : deletable.map((c) => c.id)
              "
            />全选可删除批次（{{ deletable.length }}）</label
          >
          <small v-if="shown.length > deletable.length"
            >已跳过执行或判分中的批次</small
          >
          <small v-if="deletable.length > limit">含未展开的批次</small>
          <div class="row">
            <button
              class="discard"
              :disabled="pending || !chosen.length"
              @click="eraseSelected(chosen)"
            >
              <Trash2 />删除选中批次（{{ chosen.length }}）
            </button>
            <button
              class="discard"
              :disabled="pending || !deletable.length"
              @click="eraseSelected(deletable)"
            >
              {{ keyword.trim() || kind ? "删除筛选结果" : "删除全部批次" }}
            </button>
          </div>
        </div>
      </template>
      <p v-if="error">{{ error }} <button @click="load">重试</button></p>
      <p v-else-if="!shown.length">暂无匹配的评测批次。</p>
      <article
        v-for="c in shown.slice(0, compact ? 3 : limit)"
        :key="c.id"
        class="result"
        :class="{ picked: checked.includes(c.id) }"
      >
        <div class="line">
          <div class="marker">
            <input
              v-if="!compact"
              type="checkbox"
              v-model="checked"
              :value="c.id"
              :aria-label="'选择批次 ' + c.name"
              :disabled="pending || !eligible(c)"
            />
            <span :class="'symbol k' + c.kind"
              ><component :is="icons[c.kind]"
            /></span>
          </div>
          <div class="name">
            <small
              >{{ pages[c.kind][0] }}　·　{{
                c.kind === 14 ? "" : c.ai ? "AI 主评 · " : "历史评分 · "
              }}{{ stamp(c.created) }}</small
            >
            <!-- 旧成绩保留原判分口径 -->
            <h3>{{ c.name }}</h3>
            <small
              >{{ c.models.join(" / ") }}　·　{{ c.questions }}
              {{ c.kind === 14 ? "项任务" : "道共同题" }}</small
            >
          </div>
          <div class="metric">
            <!-- 模型批次只提示完成度和对比入口 -->
            <template v-if="c.kind !== 14"
              ><small>任务质量 · 效率 · 风险</small
              ><b>{{
                c.pending
                  ? "已结束 " + (c.count - c.pending) + " / " + c.count
                  : c.judge?.active
                    ? "已保存 " + c.judge.done + " / " + c.judge.total + " 条"
                    : "可共同判定 " + c.common + " / " + c.questions + " 题"
              }}</b></template
            >
            <template v-else-if="c.passive"
              ><small>已关联 {{ c.observed }} / {{ c.count }} 份轨迹</small
              ><b>{{
                c.status === "完成" ? "可查看行为对比" : c.status
              }}</b></template
            >
            <template v-else
              ><small>最高验收均分 · 共同比较 {{ c.common }} 项</small
              ><b>{{
                c.pending
                  ? "已结束 " + (c.count - c.pending) + " / " + c.count
                  : best(c)
              }}</b></template
            >
          </div>
          <span class="tag" :class="{ warn: c.failed || c.review }"
            >{{ c.status.replace("需人工判分", "部分未计分")
            }}{{
              c.review && !c.judge?.active ? " " + c.review + " 次" : ""
            }}</span
          >
          <!-- 常用操作直接显示，避免用户展开详情后才能找到删除 -->
          <div class="batch-actions">
            <button v-if="removed" @click="changeResult(c, true)">
              <RotateCcw />恢复
            </button>
            <button v-else @click="open(c.id)">
              {{ c.pending ? "查看进度" : "查看分析" }}<ChevronRight />
            </button>
            <button
              v-if="!compact"
              class="discard"
              :disabled="pending || !!c.pending || c.judge?.active"
              :title="
                c.pending || c.judge?.active
                  ? '评测和判分结束后可删除'
                  : '永久删除，无法恢复'
              "
              @click="changeResult(c)"
            >
              <Trash2 />永久删除
            </button>
          </div>
        </div>
        <details v-if="!compact && !removed && !c.passive">
          <summary>展开成绩与批次操作</summary>
          <div class="between">
            <div class="row">
              <b v-for="m in c.scores">{{ m.name }}　{{ m.score }} 分</b
              ><small v-if="!c.scores.length">暂无共同可判定样本</small>
            </div>
            <div class="row">
              <button
                :disabled="!!c.pending || c.judge?.active || pending"
                v-if="c.kind !== 14"
                @click="repeat(c)"
              >
                重新评测
              </button>
              <button
                v-if="c.repairCount"
                class="primary"
                :disabled="!!c.pending || c.judge?.active || pending"
                @click="repeat(c, true)"
              >
                只重测受影响的 {{ c.repairCount }} 题
              </button>
            </div>
          </div>
        </details>
      </article>
      <button v-if="!compact && limit < shown.length" @click="limit += 10">
        显示更多
      </button>
    </div>
  </template>
  <Bench
    v-else-if="current.startsWith('task-')"
    :key="current"
    :result-id="current.slice(5)"
  />
  <Records v-else :key="current" />
</template>
<style scoped>
/* 类型用文字与图标同时区分，长批次名和窄屏允许换行 */
.bar {
  margin: 12px 0 16px;
}
.tabs {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
@media (max-width: 1080px) {
  .tabs {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
}
@media (max-width: 420px) {
  .tabs :deep(.glyph) {
    display: none;
  }
}
.result {
  margin: 10px 0;
  padding: 16px 20px;
  overflow-wrap: anywhere;
}
.bulk {
  padding: 12px 16px;
  border: 1px solid #dce5f3;
  background: #fff;
  border-radius: 12px;
}
.bulk label,
.marker {
  display: flex;
  align-items: center;
  gap: 9px;
  margin: 0;
}
.bulk > .row {
  margin-left: auto;
}
.bulk input,
.marker input {
  margin: 0;
  cursor: pointer;
}
.result.picked {
  background: #f1f7ff;
  border-color: #6597ec;
}
.line {
  display: grid;
  align-items: center;
  grid-template-columns:
    auto minmax(180px, 1.6fr) minmax(135px, 1fr)
    118px auto;
  gap: 15px;
}
/* 固定一组操作，窄屏随卡片换行 */
.batch-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.discard {
  color: #b43843;
  border-color: #f2d6dc;
  background: #fffafa;
}
.discard:hover:not(:disabled) {
  background: #ffebef;
  border-color: #e698a5;
}
.symbol {
  display: grid;
  /* 勾选框与图标共用首列，固定宽度防止图标被挤成长条 */
  width: 42px;
  place-items: center;
  height: 42px;
  background: #ebf0ff;
  color: #345ad4;
  border-radius: 13px;
}
.symbol svg {
  width: 22px;
  height: 22px;
}
.k13 {
  background: #e4f7f3;
  color: #067764;
}
.k14 {
  background: #f4edff;
  color: #7751c2;
}
h3 {
  margin: 5px 0;
}
.metric b {
  display: block;
  margin-top: 5px;
}
.tag {
  font-size: 12px;
  color: #087868;
  background: #eaf8f5;
  padding: 5px 10px;
  border-radius: 14px;
  justify-self: start;
}
.warn {
  color: #a85415;
  background: #fff2dc;
}
summary {
  font-size: 12px;
  color: #657590;
  padding: 8px 0 0;
  cursor: pointer;
}
details {
  margin-left: 82px;
}
details .between {
  margin-top: 12px;
  border-top: 1px solid var(--line);
  padding-top: 10px;
}
.compact {
  margin-top: 22px;
}
.compact .result {
  padding: 12px 16px;
}
@media (max-width: 1150px) {
  .line {
    grid-template-columns: auto 1fr auto;
  }
  .metric {
    grid-column: 2;
  }
  .tag {
    grid-column: 3;
    grid-row: 1;
  }
}
@media (max-width: 680px) {
  .line {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }
  .name,
  .metric {
    flex: 1 1 70%;
  }
  .bar label {
    max-width: 100%;
  }
  details {
    margin-left: 0;
  }
  .result {
    padding: 12px;
  }
}
</style>
