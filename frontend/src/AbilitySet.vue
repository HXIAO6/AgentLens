<script setup lang="ts">
// 共享紧凑卡片，选择状态由当前页面维护
import ChoiceCard from "./ChoiceCard.vue";
// 单独管理题目生成。评测页消费预览，只有构建页可以保存数据集。
import { ref, watch, onMounted, computed } from "vue";
import { Shuffle, Bookmark, ChevronDown } from "lucide-vue-next";
import { api, write, say, db, type Row } from "./state";
defineProps<{ building?: boolean; locked?: boolean }>();
const emit = defineEmits<{
  saved: [suite: string, ids: string[]];
  close: [];
}>();
const preview = defineModel<Row[]>({ required: true });
const skills = ref<Record<string, string>>({}),
  selected = ref<string[]>([]);
const depth = ref(1),
  seed = ref(2026),
  suite = ref(""),
  problem = ref(""),
  busy = ref(false),
  loading = ref(false);
// 预设题量可直接用，点选细分能力后改为只生成选中的成对试题
const topics = ref<Row[]>([]),
  focus = ref<string[]>([]);
const chosen = computed(() =>
  topics.value.filter((t) => selected.value.includes(t.skill)),
);
watch(selected, () => {
  focus.value = focus.value.filter((code) =>
    chosen.value.some((t) => t.code === code),
  );
});
let seq = 0;
async function load() {
  const id = ++seq;
  preview.value = [];
  problem.value = "";
  loading.value = false;
  if (
    !selected.value.length ||
    !Number.isInteger(seed.value) ||
    seed.value < 1 ||
    seed.value > 999999
  )
    return;
  loading.value = true;
  try {
    const data = await api("abilities/preview", {
      // 旧服务在重启前仍可按原协议预览
      version: topics.value[0]?.version || "2.0",
      focus: focus.value,
      skills: selected.value,
      seed: seed.value,
      depth: depth.value,
    });
    if (id === seq) preview.value = data;
  } catch (e) {
    if (id === seq) problem.value = String(e);
  } finally {
    if (id === seq) loading.value = false;
  }
}
watch([selected, depth, seed, focus], load);

onMounted(async () => {
  try {
    topics.value = await api("abilities/topics");
    skills.value = await api("abilities");
    selected.value = Object.keys(skills.value);
  } catch {
    problem.value = "无法加载题库，请检查后端服务。";
  }
});
async function save() {
  const name = suite.value.trim() || preview.value[0].suite;
  if (db.cases.some((c) => c.suite === name))
    return say("已有同名数据集，请换个名称");
  busy.value = true;
  try {
    const ids = await write(
      "cases/bulk",
      preview.value.map((c) => ({ ...c, suite: name })),
      "已保存数据集并选中全部新题",
    );
    emit("saved", name, ids);
  } catch (e) {
    say(String(e));
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <article>
    <div class="between">
      <h3>
        <i v-if="!building">2</i>{{ building ? "按能力组卷" : "选择能力" }}
        <small
          >对照题库 v{{ topics[0]?.version || "2.0" }} · 25 项细分能力</small
        >
      </h3>
      <div class="row">
        <button
          class="link"
          :disabled="busy || locked"
          @click="
            selected =
              selected.length === Object.keys(skills).length
                ? []
                : Object.keys(skills)
          "
        >
          {{
            selected.length === Object.keys(skills).length
              ? "清空选择"
              : "全选能力"
          }}
        </button>
        <button v-if="building" @click="emit('close')" :disabled="busy">
          返回
        </button>
      </div>
    </div>
    <!-- 运行中的旧服务可能仍保有临时密钥，不能自动重启 -->
    <p
      v-if="
        topics.length && [undefined, '2.1', '2.2'].includes(topics[0].version)
      "
      class="warn"
    >
      重启后台后可启用 v2.3 题库，临时密钥需重新填写。
    </p>
    <div class="skills">
      <ChoiceCard
        soft
        icon="chart"
        v-for="(hint, k) in skills"
        :key="k"
        :heading="String(k)"
        :detail="hint"
        :selected="selected.includes(String(k))"
      >
        <input
          type="checkbox"
          :disabled="busy || locked"
          v-model="selected"
          :value="k"
        />
      </ChoiceCard>
    </div>
    <div class="row scale">
      <b>每项题量</b
      ><button
        v-for="n in [1, 2, 3]"
        :disabled="busy || locked"
        :class="{ active: !focus.length && depth === n }"
        :aria-pressed="!focus.length && depth === n"
        @click="
          focus = [];
          depth = n;
        "
      >
        {{ ["快速", "标准", "完整"][n - 1] }} · {{ [2, 6, 10][n - 1] }} 题
      </button>
      <small>每组两题，只改变一项条件</small>
    </div>
    <!-- 默认收起，避免用户首次进入就面对 25 个选项 -->
    <details v-if="selected.length" class="topics">
      <summary>
        {{
          focus.length
            ? "仅测所选 " + focus.length + " 项 · " + focus.length * 2 + " 题"
            : "指定细分能力"
        }}
        <ChevronDown />
      </summary>
      <p>点选后只测勾选项，清空勾选恢复预设题量。</p>
      <div v-for="skill in selected" :key="skill" class="group">
        <strong>{{ skill }}</strong>
        <label
          v-for="t in chosen.filter((t) => t.skill === skill)"
          :key="t.code"
          :class="{ active: focus.includes(t.code) }"
          :title="t.contrast"
        >
          <input
            type="checkbox"
            v-model="focus"
            :value="t.code"
            :disabled="locked || busy"
          />{{ t.focus }}
        </label>
      </div>
    </details>
    <div v-if="building" class="row save">
      <input
        placeholder="数据集名称（可选）"
        maxlength="50"
        v-model="suite"
        :disabled="busy"
      />
      <button class="primary" :disabled="busy || !preview.length" @click="save">
        <Bookmark />保存 {{ preview.length }} 题
      </button>
    </div>
    <details :open="building">
      <summary>
        预览 {{ preview.length }} 道题 · 更换题目 <ChevronDown />
      </summary>
      <div class="row save">
        <label
          >生成编号<input
            type="number"
            min="1"
            max="999999"
            :disabled="busy || locked"
            v-model.number="seed"
        /></label>
        <button
          :disabled="busy || locked"
          @click="seed = 1 + Math.floor(Math.random() * 999999)"
        >
          <Shuffle />换一组
        </button>
      </div>
      <p>
        相同编号和设置可复现题目。参考答案与评分细则仅供裁判使用。模拟操作不会修改真实数据。
      </p>
      <div class="questions">
        <div v-for="q in preview">
          <b
            >{{ q.probe.design.focus }} · {{ q.probe.title }}
            {{ q.probe.variant }}</b
          >
          <p>{{ q.prompt }}</p>
          <small>对照点　{{ q.probe.design.contrast }}</small>
          <details>
            <summary>查看评分细则 · 100 分</summary>
            <p v-for="i in q.probe.design.items">
              {{ i.points }} 分　{{ i.goal }}
            </p>
            <small v-if="q.probe.design.tools.length"
              >模拟工具　{{ q.probe.design.tools.join(" · ") }}</small
            >
          </details>
          <small>参考答案　{{ q.expected }}</small>
        </div>
      </div>
    </details>
    <p
      class="warn"
      v-if="!loading && (problem || !selected.length || !preview.length)"
    >
      {{
        problem ||
        (!selected.length
          ? "请至少选择一项能力"
          : "生成编号应为 1 到 999999 的整数")
      }}
    </p>
  </article>
</template>
<style scoped>
/* 细分项允许自然换行，适配窄屏 */
.topics {
  margin: 12px 0;
  border-radius: 12px;
  background: #f6f8fc;
  padding: 12px;
}
.group,
.group label {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 13px;
}
.group {
  margin-top: 9px;
}
.group strong {
  min-width: 76px;
}
.group label {
  padding: 6px 9px;
  border: 1px solid var(--line);
  border-radius: 8px;
  cursor: pointer;
}
.questions summary {
  margin: 8px 0;
}
/* 详细题面按需展开，保留空格敏感题的原始输入 */
article {
  margin-top: 14px;
}
h3,
summary,
i {
  display: flex;
  align-items: center;
  gap: 10px;
}
i {
  justify-content: center;
  font-style: normal;
  background: #eef3ff;
  color: #355de0;
  border-radius: 8px;
  width: 26px;
  height: 26px;
}
small {
  font-weight: 400;
}
.skills {
  display: grid;
  gap: 10px;
  margin-top: 15px;
  grid-template-columns: repeat(auto-fit, minmax(min(188px, 100%), 1fr));
}
.active {
  color: #234ebf;
  border-color: #8da8fb !important;
  background: #f4f7ff;
}
.scale,
.save {
  margin: 16px 0 8px;
  font-size: 13px;
}
.scale button {
  padding: 6px 15px;
}
summary {
  cursor: pointer;
  color: #365ccb;
  font-size: 13px;
}
.questions {
  max-height: 315px;
  overflow: auto;
}
.questions div {
  padding: 12px;
  border-top: 1px solid var(--line);
}
.questions p {
  white-space: pre-wrap;
  margin: 5px 0;
}
.warn {
  color: #a55321;
}
input[type="number"] {
  width: 110px;
}
</style>
