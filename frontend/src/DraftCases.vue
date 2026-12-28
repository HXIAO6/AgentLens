<script setup lang="ts">
// 共享紧凑卡片，选择状态由当前页面维护
import ChoiceCard from "./ChoiceCard.vue";
import { writers as candidates, useWriter, readyWriter } from "./writers";
import CriteriaFields from "./CriteriaFields.vue";
// 生成结果必须经过预览，只有用户勾选确认的用例会入库
import { ref, computed } from "vue";
import { api, db, write, say, type Row } from "./state";
const emit = defineEmits<{
  saved: [suite: string, ids: string[]];
  close: [];
}>();
const { id: agent, selected: author } = useWriter();
const goal = ref(""),
  suite = ref(""),
  count = ref(5),
  pending = ref(false),
  draft = ref<Row[]>([]);
// 从表格复制的两列文本只在浏览器解析，先预览再保存，不会提交给出题模型
const { paste } = defineProps<{ paste: boolean }>();
const sheet = ref("");
function previewSheet() {
  const lines = sheet.value
    .trimEnd()
    .split(/\r?\n/)
    .filter((s) => s.trim());
  if (!lines.length || lines.length > 100) return say("请粘贴 1 到 100 行数据");
  const next: Row[] = [];
  const prompts = new Set<string>();
  for (const [i, line] of lines.entries()) {
    const cells = line.split("\t").map((s) => s.trim());
    if (cells.length !== 2 || !cells[0] || !cells[1])
      return say("第 " + (i + 1) + " 行需要两列，分别为问题和答案");
    if (prompts.has(cells[0])) return say("第 " + (i + 1) + " 行问题重复");
    prompts.add(cells[0]);
    next.push({
      prompt: cells[0],
      expected: cells[1],
      mode: "完全匹配",
      keep: true,
    });
  }
  if (!draft.value.length || confirm("用表格内容替换当前草稿？"))
    draft.value = next;
}
const selected = computed(() => draft.value.filter((d) => d.keep));
async function generate() {
  if (draft.value.length && !confirm("重新生成会替换当前草稿，继续吗？"))
    return;
  if (
    candidates.value.find((a) => a.id === agent.value)?.provider !== "Ollama" &&
    !confirm("向该智能体配置的接口发送要求，可能产生费用。继续吗？")
  )
    return;
  pending.value = true;
  try {
    const data = await api("cases/generate", {
      agent: agent.value,
      goal: goal.value,
      suite: suite.value,
      count: count.value,
    });
    draft.value = data.map((d: Row) => ({ ...d, keep: true }));
  } catch (e) {
    say(String(e));
  } finally {
    pending.value = false;
  }
}
async function save() {
  if (
    selected.value.some(
      (d) => !d.prompt.trim() || (d.mode !== "人工" && !d.expected.trim()),
    )
  )
    return say("请补全已选题目和答案，或改为语义核验");
  if (db.cases.some((c) => c.suite === suite.value && c.probe))
    return say("此名称已用于对照题，请换个名称");
  pending.value = true;
  try {
    const ids = await write(
      "cases/bulk",
      selected.value.map((d) => ({ ...d, suite: suite.value })),
      "已保存到数据集",
    );
    emit("saved", suite.value, ids);
  } catch (e) {
    say(String(e));
  } finally {
    pending.value = false;
  }
}
// 切换页面由 KeepAlive 保留草稿，明确退出构建时提醒未保存的内容
function closeDraft() {
  if (
    !(goal.value || sheet.value || draft.value.length) ||
    confirm("放弃未保存的草稿并返回？")
  )
    emit("close");
}
</script>
<template>
  <article class="drafts">
    <div class="between">
      <h3>{{ paste ? "粘贴表格" : "智能体出题" }}</h3>
      <button @click="closeDraft" :disabled="pending">返回</button>
    </div>
    <div class="row pad">
      <label
        >数据集名称<input
          maxlength="50"
          v-model.trim="suite"
          placeholder="例如：订单异常处理"
          :disabled="pending"
      /></label>
      <small v-if="suite && db.cases.some((c) => c.suite === suite)"
        >将追加到同名数据集</small
      >
    </div>
    <template v-if="paste">
      <p>
        从 Excel 复制两列，第一列问题，第二列标准答案。不含表头，每行一道，最多
        100 题。预览时不调用模型。
      </p>
      <textarea
        v-model="sheet"
        aria-label="粘贴题目和答案"
        placeholder="在这里粘贴两列数据"
      ></textarea>
      <button @click="previewSheet" :disabled="!sheet.trim()">预览表格</button>
    </template>
    <template v-else>
      <p v-if="!candidates.length">
        请先在智能体配置创建一个已接入模型的智能体。离线工具无法生成题目。
      </p>
      <b v-if="candidates.length">选择出题模型</b>
      <p v-if="!author">请在智能体配置中填写密钥，或选择其他可用模型。</p>
      <div
        v-if="candidates.length"
        class="choices"
        role="radiogroup"
        aria-label="出题智能体"
      >
        <ChoiceCard
          v-for="a in candidates"
          :key="a.id"
          icon="agent"
          :heading="a.name"
          :detail="a.model + (readyWriter(a) ? '' : ' · 待配置')"
          :selected="agent === a.id"
          ><input
            type="radio"
            v-model="agent"
            name="generator"
            :value="a.id"
            :disabled="pending || !readyWriter(a)"
        /></ChoiceCard>
      </div>
      <div class="row pad">
        <label
          >数量<input type="number" min="1" max="30" v-model.number="count"
        /></label>
      </div>
      <textarea
        v-model.trim="goal"
        placeholder="例如，设计跨年和闰年的日期推算题，每题只返回 YYYY-MM-DD，给出可核验的答案。"
        maxlength="2000"
      />
      <div class="between">
        <small>单次 1–30 条。请检查模型输出和答案，再用于评分。</small>
        <button
          class="primary"
          :disabled="
            pending || !author || !suite || !goal || count < 1 || count > 30
          "
          @click="generate"
        >
          {{ pending ? "处理中…" : "生成草稿" }}
        </button>
      </div>
    </template>
    <template v-if="draft.length">
      <p>
        当前草稿 {{ draft.length }} 条 ·
        勾选需要保存的题目，可修改指令、校验方式和预期答案。
      </p>
      <div class="row pad" v-for="(d, i) in draft">
        <label><input type="checkbox" v-model="d.keep" />{{ i + 1 }}</label
        ><textarea v-model="d.prompt" aria-label="草稿题目" /><select
          v-model="d.mode"
        >
          <option
            v-for="m in ['完全匹配', '数值', '包含', 'JSON', '人工']"
            :value="m"
          >
            {{ m === "人工" ? "语义核验" : m }}
          </option></select
        ><input
          v-if="d.mode !== '人工'"
          placeholder="标准答案"
          v-model="d.expected"
        /><CriteriaFields :f="d" />
      </div>
      <button
        class="primary"
        :disabled="!suite || !selected.length || pending"
        @click="save"
      >
        保存选中的 {{ selected.length }} 道题
      </button></template
    >
  </article>
</template>
<style scoped>
.choices {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(218px, 100%), 1fr));
  gap: 10px;
  margin-top: 14px;
}
/* 长题目可纵向拉伸，窄屏允许自动换行 */
.drafts {
  border: 1px solid #b4c7fd;
}
.drafts textarea {
  min-height: 66px;
  margin: 9px 0;
}
.drafts .row {
  flex-wrap: wrap;
}
.drafts .row textarea {
  flex: 1;
  min-width: min(230px, 100%);
}
.drafts label input[type="number"] {
  width: 76px;
}
</style>
