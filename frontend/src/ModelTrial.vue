<script setup lang="ts">
// 共享紧凑卡片，选择状态由当前页面维护
import ChoiceCard from "./ChoiceCard.vue";
// 标准题与自建数据集共享批次、运行记录和评测结果，预览不写入题库
import { computed, ref, watch } from "vue";
import { Play } from "lucide-vue-next";
import { write, db, go, batch, say, type Row } from "./state";
import SemanticJudge from "./SemanticJudge.vue";
import { approveJudge } from "./judging";
// 默认按题型计分，用户可显式改用统一权重
const fixed = ref(false);
import Weights from "./Weights.vue";
import AbilitySet from "./AbilitySet.vue";
import Coverage from "./Coverage.vue";
// 自定义构建页传入已选题目，内置评测页始终从独立组卷器取题
const props = defineProps<{ questions?: Row[] }>();
const emit = defineEmits<{ back: [] }>();
const weights = ref({ answer: 50, tool: 30, instruction: 20 });
const rows = computed(() => props.questions ?? preview.value);
// 保存后重测的智能场景题仍使用同一套提示与无工具环境
const scenario = computed(() => !!rows.value[0]?.scenario);
const custom = computed(
  () => !!props.questions && !rows.value[0]?.probe && !scenario.value,
);
const targets = ref<string[]>([]),
  label = ref(""),
  preview = ref<Row[]>([]),
  busy = ref(false);
const selected = computed(() =>
  Array.from(new Set<string>(rows.value.map((c) => c.probe?.skill))),
);
const models = computed(() =>
  db.agents.filter((a) => custom.value || a.provider !== "离线"),
);
const chosen = computed(() =>
  models.value.filter((a) => targets.value.includes(a.id)),
);
const count = computed(() => rows.value.length * chosen.value.length);
const requiresTools = computed(() =>
  rows.value.some((c) => c.probe?.route.length),
);
const unavailable = computed(() =>
  chosen.value.filter(
    (a) =>
      requiresTools.value &&
      ["calculate", "mean", "date_add", "length"].some(
        (k) => !a.tools.includes(k),
      ),
  ),
);
const ready = (a: Row) =>
  a.provider === "离线" ||
  a.provider === "Ollama" ||
  a.configured ||
  a.base_url?.startsWith("http://");
// 配置可能在其他页面被移除，失效选择不会占用三个名额
watch(models, (items) => {
  targets.value = targets.value.filter((id) =>
    items.some((a) => a.id === id && ready(a)),
  );
});
async function start() {
  if (!count.value || busy.value) return;
  if (
    chosen.value.some((a) => !["离线", "Ollama"].includes(a.provider)) &&
    !confirm(
      "将向所选接口发送题目，可能产生费用。确认开始 " +
        count.value +
        " 次任务？",
    )
  )
    return;
  if (!approveJudge(chosen.value.map((a) => a.model))) return;
  busy.value = true;
  try {
    const key = await write(
      "batch",
      {
        agents: chosen.value.map((a) => a.id),
        // 即使自定义组卷选了内置能力题，也归到自定义数据集评测
        custom_dataset: !!props.questions,
        cases: rows.value,
        scoring: fixed.value ? "fixed" : "adaptive",
        judge_id: db.judge.id,
        weights: fixed.value ? weights.value : undefined,
        name:
          label.value.trim() ||
          (props.questions
            ? ""
            : "能力对照 · " +
              (selected.value.length === 1
                ? selected.value[0]
                : selected.value.length + " 项能力") +
              " · " +
              rows.value.length +
              " 题 · " +
              new Date().toLocaleString("zh-CN")),
      },
      "正在运行，完成后自动显示对比",
    );
    if (props.questions) emit("back");
    go(6);
    batch.value = key;
  } catch (e) {
    say(String(e));
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="trial">
    <article v-if="questions">
      <div class="between">
        <h3>{{ questions[0]?.suite }} · {{ questions.length }} 题</h3>
        <button @click="emit('back')" :disabled="busy">返回选题</button>
      </div>
      <Coverage :cases="questions" :checked="[]" />
    </article>
    <article>
      <div class="between">
        <h3>
          <i>1</i>{{ custom ? "选择智能体" : "选择模型" }}
          <small>已选 {{ chosen.length }} / 3</small>
        </h3>
        <button class="link" @click="go(1)">
          {{ custom ? "智能体配置" : "配置模型接口" }} →
        </button>
      </div>
      <!-- 与配置卡片使用同一个名称，模型标识只作为副标题 -->
      <div class="models">
        <ChoiceCard
          v-for="m in models"
          :key="m.id"
          :icon="custom ? 'agent' : 'model'"
          :heading="m.name"
          :selected="targets.includes(m.id)"
          :detail="
            m.provider + ' · ' + m.model + (ready(m) ? '' : ' · 待配密钥')
          "
        >
          <input
            type="checkbox"
            :disabled="
              busy ||
              !ready(m) ||
              (chosen.length >= 3 && !targets.includes(m.id))
            "
            v-model="targets"
            :value="m.id"
          />
        </ChoiceCard>
      </div>
      <p v-if="!models.length">先配置一个模型接口，再回来选择模型。</p>
    </article>
    <AbilitySet v-if="!questions" v-model="preview" :locked="busy" />
    <article class="launch">
      <div class="between">
        <h3>
          <i>{{ questions ? 2 : 3 }}</i>{{ chosen.length }} 个{{
            custom ? "智能体" : "模型"
          }}
          × {{ rows.length }} 题
          <small>共 {{ count }} 次任务</small>
        </h3>
        <div class="row">
          <input
            v-model="label"
            placeholder="批次名称（自动命名）"
            maxlength="80"
          />
          <button
            class="primary"
            :disabled="
              busy ||
              !count ||
              !!unavailable.length ||
              chosen.some((a) => !ready(a)) ||
              (fixed &&
                (Object.values(weights).some(
                  (v) => !Number.isInteger(v) || v < 0,
                ) ||
                  Object.values(weights).reduce((a, b) => a + b, 0) !== 100))
            "
            @click="start"
          >
            <Play />{{ questions ? "开始评测" : "开始对比" }}
          </button>
        </div>
      </div>
      <p class="warn" v-if="unavailable.length">
        {{ unavailable.map((a) => a.name).join("、") }}
        请先授权四则运算、平均值、文本计数和日期推算，或只选择纯文本题。
      </p>
      <div class="between rating">
        <SemanticJudge :entrants="chosen.map((a) => a.model)" />
        <label
          >计分方式<select v-model="fixed">
            <option :value="false">按题型分配权重</option>
            <option :value="true">自定义固定权重</option>
          </select></label
        >
      </div>
      <small
        >AI
        逐题评价答案、执行过程与指令遵循，规则核对事实。分项比较任务质量、效率与风险。</small
      >
      <Weights v-if="fixed" :values="weights" />
      <p v-if="scenario">
        场景对比使用统一提示，关闭真实工具。每题最多 120 秒、12,000 Token。
      </p>
      <p v-else-if="custom">
        自定义题目使用各智能体已配置的系统提示、工具权限和预算。
      </p>
      <p v-else>
        统一系统提示、工具范围和预算。每题最多
        {{ rows[0]?.probe?.design ? 8 : 5 }} 次工具调用、120 秒、12,000
        Token。耗时和用量单独统计。{{
          rows.some((c) => c.probe?.design?.tools.length)
            ? "模拟工具仅在题内运行，模型需支持函数调用。"
            : requiresTools
              ? "工具题需要模型支持函数调用。"
              : ""
        }}
      </p>
    </article>
  </div>
</template>
<style scoped>
/* 选题与运行步骤同屏，详细题面按需展开 */
article {
  margin-top: 14px;
}
h3,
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
.models {
  display: grid;
  gap: 10px;
  margin-top: 15px;
  grid-template-columns: repeat(auto-fill, minmax(min(206px, 100%), 1fr));
}
.rating {
  margin: 14px 0 9px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  font-size: 13px;
}
.launch {
  border-color: #cbdbfa;
}
.launch p {
  margin-bottom: 0;
}
.warn {
  color: #a55321;
}
</style>
