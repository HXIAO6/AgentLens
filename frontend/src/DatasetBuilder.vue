<script setup lang="ts">
// 构建、浏览和评测分开显示。已保存的题目按数据集名称分组，不改变原有存储。
import { ref, computed, watch } from "vue";
import {
  Sparkles,
  Table2,
  Layers3,
  ChevronRight,
  Trash2,
  Play,
} from "lucide-vue-next";
import { db, ordered, stamp, api, refresh, say, type Row } from "./state";
import ScenarioBuilder from "./ScenarioBuilder.vue";
import DraftCases from "./DraftCases.vue";
import AbilitySet from "./AbilitySet.vue";
import ModelTrial from "./ModelTrial.vue";

const methods = [
  {
    id: "agent",
    title: "智能体出题",
    description: "描述场景，自动出题、检查并对比模型。",
    icon: Sparkles,
  },
  {
    id: "rules",
    title: "按能力组卷",
    description: "从五项能力中选题，自动生成对照题和标准答案。",
    icon: Layers3,
  },
  {
    id: "sheet",
    title: "粘贴表格",
    description: "从 Excel 复制问题和答案两列，批量预览并保存。",
    icon: Table2,
  },
] as const;
const mode = ref<"list" | "run" | "legacy" | (typeof methods)[number]["id"]>(
  "list",
);
// 扩充入口固定当前来源，返回列表后清除来源，防止下一次新建误追加
const source = ref("");
const preview = ref<Row[]>([]),
  checked = ref<string[]>([]),
  suite = ref(""),
  sort = ref("new");
const groups = computed(() => {
  const result = new Map<string, Row[]>();
  for (const row of ordered(db.cases, "new")) {
    if (!result.has(row.suite)) result.set(row.suite, []);
    result.get(row.suite)!.push(row);
  }
  return result;
});
const cases = computed(() =>
  ordered(groups.value.get(suite.value) ?? [], sort.value),
);
const chosen = computed(() =>
  cases.value.filter((c) => checked.value.includes(c.id)),
);
const mixed = computed(
  () =>
    new Set(
      chosen.value.map(
        (c) => c.probe?.version || (c.scenario ? "scenario" : "free"),
      ),
    ).size > 1,
);
// 刷新时保持当前数据集和有效选择，最后一题删除后才跳转到下一组
watch(
  groups,
  (g) => {
    if (!g.has(suite.value)) suite.value = g.keys().next().value ?? "";
    checked.value = chosen.value.map((c) => c.id);
    if (mode.value === "run" && !checked.value.length) mode.value = "list";
  },
  { immediate: true },
);
// 卡片勾选和下方题目勾选彼此独立，切换组时不跨组删除题目
const selectedGroups = ref<string[]>([]),
  expanded = ref(false),
  deleting = ref(false);
watch(groups, (g) => {
  selectedGroups.value = selectedGroups.value.filter((name) => g.has(name));
});
const cards = computed(() => {
  const list = Array.from(groups.value);
  if (expanded.value) return list;
  const active = list.find(([name]) => name === suite.value);
  const latest = list.slice(0, 4);
  if (active && !latest.includes(active)) latest[3] = active;
  return latest;
});
type Scope = "all" | "groups" | "questions";
async function erase(scope: Scope, names: string[], subset?: Row[]) {
  if (deleting.value || !names.length) return;
  const targets = names.map((name) => ({
    suite: name,
    ids: (subset ?? groups.value.get(name) ?? []).map((c) => c.id as string),
  }));
  const count = targets.reduce((sum, g) => sum + g.ids.length, 0);
  if (!count) return;
  const caption =
    scope === "all"
      ? "全部 " + names.length + " 个数据集"
      : scope === "questions"
        ? "「" + names[0] + "」中选中的题目"
        : names.length === 1
          ? "数据集「" + names[0] + "」"
          : "选中的 " + names.length + " 个数据集";
  const detail =
    names.length > 1
      ? "\n" + names.slice(0, 5).join("、") + (names.length > 5 ? " 等" : "")
      : "";
  const last =
    scope === "questions" && count === cases.value.length
      ? "该组将随最后一道题一起删除。"
      : "";
  if (
    !confirm(
      "永久删除" +
        caption +
        "，共 " +
        count +
        " 道题？" +
        detail +
        "\n" +
        last +
        "操作不可撤销。历史评测快照不受影响。",
    )
  )
    return;
  deleting.value = true;
  let done = 0;
  try {
    if (db.permanentDelete) {
      const response = await api("cases/delete-selection", {
        scope,
        groups: targets,
      });
      done = response.deleted;
    } else {
      // 旧版服务只能逐组或逐题真删。先核实选中记录，失败时明确提示部分完成
      const rows: Row[] = (await api("state")).cases;
      const known = new Map(rows.map((r) => [r.id, r.suite]));
      if (
        (scope === "all" && rows.length !== count) ||
        targets.some(
          (g) =>
            g.ids.some((id) => known.get(id) !== g.suite) ||
            (scope !== "questions" &&
              rows.filter((x) => x.suite === g.suite).length !== g.ids.length),
        )
      )
        throw Error("数据已变化，请重新确认");
      for (const g of targets) {
        if (db.suiteDelete && scope !== "questions") {
          await api("cases/delete-suite", g);
          done += g.ids.length;
        } else
          for (const id of g.ids) {
            await api("delete/cases/" + encodeURIComponent(id), {});
            done++;
          }
      }
    }
    say("已永久删除 " + done + " 道题");
  } catch (e) {
    say("已确认删除 " + done + " / " + count + " 题。" + String(e));
  } finally {
    try {
      await refresh();
    } catch {
      say("同步失败，请刷新页面核对数据集");
    }
    deleting.value = false;
  }
}
function saved(name: string, ids: string[]) {
  suite.value = name;
  checked.value = ids;
  sort.value = "new";
  back();
}
function back() {
  mode.value = "list";
  source.value = "";
  preview.value = [];
  window.scrollTo(0, 0);
}
</script>
<template>
  <AbilitySet
    v-if="mode === 'rules'"
    building
    v-model="preview"
    @saved="saved"
    @close="back"
  />
  <!-- 场景构建保留确认式草稿和原来的自由出题入口 -->
  <ScenarioBuilder
    :source="source"
    v-else-if="mode === 'agent'"
    @saved="saved"
    @close="back"
    @legacy="mode = 'legacy'"
  />
  <DraftCases
    v-else-if="mode === 'legacy' || mode === 'sheet'"
    :paste="mode === 'sheet'"
    @saved="saved"
    @close="back"
  />
  <ModelTrial v-else-if="mode === 'run'" :questions="chosen" @back="back" />
  <template v-else>
    <div class="methods">
      <button
        v-for="m in methods"
        :key="m.id"
        :aria-label="m.title"
        @click="mode = m.id"
      >
        <span class="icon"><component :is="m.icon" /></span>
        <span
          ><b>{{ m.title }}</b
          ><small>{{ m.description }}</small></span
        ><ChevronRight />
      </button>
    </div>
    <article class="dataset">
      <div class="between">
        <h3>
          已保存的数据集
          <small>{{ groups.size }} 组 · {{ db.cases.length }} 题</small>
        </h3>
        <button
          v-if="cases.length"
          class="primary"
          :disabled="deleting || !chosen.length || chosen.length > 300 || mixed"
          @click="mode = 'run'"
        >
          <Play />用选中题目评测
        </button>
      </div>
      <p v-if="!cases.length">
        还没有数据集。选择上方任一方式开始构建，保存后会在这里显示。
      </p>
      <template v-else>
        <!-- 批量操作明确标注作用对象，避免与下方题目列表混淆 -->
        <div class="row manage">
          <label
            ><input
              type="checkbox"
              aria-label="全选数据集"
              :disabled="deleting"
              :checked="selectedGroups.length === groups.size"
              :indeterminate="
                selectedGroups.length > 0 && selectedGroups.length < groups.size
              "
              @change="
                selectedGroups =
                  selectedGroups.length === groups.size
                    ? []
                    : Array.from(groups.keys())
              "
            />全选数据集</label
          >
          <button
            v-if="groups.size > 4"
            class="link"
            @click="expanded = !expanded"
          >
            {{ expanded ? "收起" : "展开全部 " + groups.size + " 组" }}
          </button>
          <div class="row destructive">
            <button
              :disabled="deleting || !selectedGroups.length"
              @click="erase('groups', selectedGroups)"
            >
              <Trash2 />删除选中数据集（{{ selectedGroups.length }}）
            </button>
            <button
              :disabled="deleting"
              @click="erase('all', Array.from(groups.keys()))"
            >
              删除全部数据集
            </button>
          </div>
        </div>
        <div class="collections">
          <div class="collection" v-for="[name, items] in cards" :key="name">
            <input
              type="checkbox"
              class="group-check"
              :aria-label="'勾选数据集 ' + name"
              :disabled="deleting"
              v-model="selectedGroups"
              :value="name"
            />
            <button
              class="pick"
              :aria-pressed="suite === name"
              @click="
                suite = name;
                checked = [];
              "
            >
              <span
                >{{
                  items[0].scenario
                    ? "场景对比"
                    : items[0].probe
                      ? "能力组卷"
                      : "自定义"
                }}
                · {{ items.length }} 题</span
              >
              <b :title="name">{{ name }}</b><small>{{
                stamp(items[0].created)
              }}</small>
            </button>
            <!-- 独立按钮避免删除操作触发切换或清空选题 -->
            <button
              class="drop"
              :aria-label="'删除数据集 ' + name"
              :title="'删除数据集 ' + name"
              :disabled="deleting"
              @click="erase('groups', [name])"
            >
              <Trash2 />
            </button>
          </div>
        </div>
        <div class="row picker">
          <select
            v-model="suite"
            aria-label="选择数据集"
            @change="checked = []"
          >
            <option v-for="[name, items] in groups" :key="name" :value="name">
              {{ name }} · {{ items.length }} 题
            </option>
          </select>
          <button
            v-if="!cases.some((c) => c.probe)"
            class="expand-data"
            :disabled="deleting"
            @click="
              source = suite;
              mode = 'agent';
            "
          >
            ＋ 智能扩充
          </button>
          <select v-model="sort" aria-label="用例时间排序">
            <option value="new">最新创建优先</option>
            <option value="old">最早创建优先</option>
          </select>
          <button
            :disabled="deleting"
            @click="checked = cases.map((c) => c.id)"
          >
            全选当前 {{ cases.length }} 题
          </button>
          <button v-if="checked.length" class="link" @click="checked = []">
            清空选择
          </button>
          <small>已选 {{ chosen.length }} / {{ cases.length }}</small>
          <div class="row destructive">
            <button
              :disabled="deleting || !chosen.length"
              @click="erase('questions', [suite], chosen)"
            >
              <Trash2 />删除选中题目（{{ chosen.length }}）
            </button>
            <button :disabled="deleting" @click="erase('groups', [suite])">
              删除本组全部题目
            </button>
          </div>
        </div>
        <p v-if="mixed">不同版本或类型的题目请分批评测。</p>
        <p v-if="cases.length > 300">每批最多评测 300 题，请勾选部分题目。</p>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>
                  <input
                    type="checkbox"
                    aria-label="全选题目"
                    :disabled="deleting"
                    :checked="!!cases.length && checked.length === cases.length"
                    @change="
                      checked =
                        checked.length === cases.length
                          ? []
                          : cases.map((c) => c.id)
                    "
                  />
                </th>

                <th>创建时间</th>
                <th>指令</th>
                <th>预期结果</th>
                <th>校验</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in cases" :key="c.id">
                <td>
                  <input
                    type="checkbox"
                    :aria-label="c.prompt"
                    v-model="checked"
                    :value="c.id"
                  />
                </td>
                <td>{{ stamp(c.created) }}</td>
                <td class="casePrompt" :title="c.prompt">
                  <small v-if="c.scenario"
                    >{{ c.scenario.aspect }} · {{ c.scenario.focus }}<br
                  /></small>
                  <small v-if="c.probe"
                    >{{ c.probe.skill }} · {{ c.probe.title }}
                    {{ c.probe.variant }}<br /></small
                  >{{ c.prompt }}
                </td>
                <td :title="c.expected">{{ c.expected }}</td>
                <td>
                  {{ c.mode === "人工" ? "语义核验" : c.mode
                  }}<small v-if="c.scenario"><br />统一提示 · 无工具</small
                  ><small v-else-if="c.criteria"
                    ><br />工具
                    {{
                      c.criteria.policy === "默认"
                        ? c.tool || "不限"
                        : c.criteria.policy
                    }}
                    · 输出 {{ c.criteria.output }}</small
                  >
                </td>
                <td>
                  <button
                    class="plain"
                    title="删除"
                    :disabled="deleting"
                    @click="erase('questions', [suite], [c])"
                  >
                    <Trash2 />
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template></article
  ></template>
</template>
<style scoped>
/* 扩充与删除分处工具栏两端，降低误操作概率 */
.expand-data {
  color: #244cce;
  background: #edf3ff;
  border: 1px solid #bdcefc;
  font-weight: 600;
}
/* 构建方式优先，题目表格单独滚动，窄屏自动变为单列 */
.methods {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr));
  gap: 14px;
}
.methods button {
  text-align: left;
  padding: 20px 16px;
  gap: 12px;
  white-space: normal;
  border-radius: 14px;
  align-items: flex-start;
  justify-content: start;
}
/* 智能构建为主入口，保留表格导入与标准题库入口 */
.methods button:first-child {
  background:
    radial-gradient(circle at 92% 132%, #22617e, transparent 63%), #162f52;
  border: 1px solid #173c67;
  color: #fff;
}
.methods button:first-child small,
.methods button:first-child > svg {
  color: #c8e0f8;
}
.methods button:first-child .icon {
  background: #ffffff18;
  color: #72f1d4;
}
/* 两排删除按钮右对齐，勾选框与卡片切换分离 */
.manage {
  margin-top: 14px;
}
.manage label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}
.destructive {
  margin-left: auto;
}
.destructive button {
  font-size: 13px;
  color: #b13240;
  background: #fffafa;
  border-color: #f3d5da;
}
.destructive button:hover:enabled {
  background: #ffebef;
  border-color: #dd8e9a;
}
.collection .group-check {
  position: absolute;
  left: 13px;
  top: 15px;
  margin: 0;
  cursor: pointer;
}
.collection:has(.group-check:checked) .pick {
  border-color: #3868db;
  box-shadow: 0 0 0 1px #3868db;
}
.collections {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(195px, 100%), 1fr));
  gap: 12px;
  margin-top: 16px;
}
/* 删除入口不遮挡长名称，并保留键盘焦点 */
.collection {
  position: relative;
  min-width: 0;
}
.collection .drop {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 32px;
  height: 32px;
  padding: 0;
  justify-content: center;
  border-radius: 9px;
  background: transparent;
  color: #647899;
  border-color: transparent;
}
.collection .drop:hover,
.collection .drop:focus-visible {
  background: #fff1ef;
  border-color: #ffd2cc;
  color: #bd342e;
}
.collections .pick {
  width: 100%;
  display: grid;
  gap: 7px;
  justify-content: stretch;
  text-align: left;
  min-width: 0;
  padding: 15px 44px 15px 38px;
  border-radius: 12px;
}
.collections b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 15px;
}
.collections span {
  color: #0b766f;
  font-size: 12px;
}
.collections button[aria-pressed="true"] {
  background: linear-gradient(115deg, #eef5ff, #eefafa);
  border-color: #76afce;
}
.methods button:hover {
  box-shadow: 0 5px 16px #245bd110;
}
.icon {
  display: grid;
  place-items: center;
  flex: none;
  width: 38px;
  height: 38px;
  border-radius: 11px;
  background: #eaf1ff;
  color: #315fe2;
}
.methods button:nth-child(2) .icon {
  background: #f1edff;
  color: #7551d5;
}
.methods button:nth-child(3) .icon {
  background: #e4f8f3;
  color: #088375;
}
.icon svg {
  width: 21px;
  height: 21px;
}
.methods button > svg {
  margin-left: auto;
  color: #75859e;
}
.methods b {
  font-size: 15px;
}
.methods small {
  display: block;
  line-height: 1.7;
  margin-top: 7px;
}
h3 small {
  margin-left: 8px;
  font-weight: 400;
}
.picker {
  margin: 16px 0;
}
.picker select:first-child {
  max-width: min(100%, 380px);
}
.dataset {
  margin-top: 16px;
}
.dataset .scroll {
  max-height: 52vh;
}
.dataset th {
  position: sticky;
  top: 0;
  background: #f2f6fb;
  z-index: 1;
}
.casePrompt {
  min-width: 15em;
  white-space: pre-wrap;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
</style>
