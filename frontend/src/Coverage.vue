<script setup lang="ts">
import { computed } from "vue";
import { CircleCheck, Wrench, ListChecks } from "lucide-vue-next";
import type { Row } from "./state";

const props = defineProps<{ cases: Row[]; checked: string[] }>();
// 只依据题目配置统计，与批量提交时的验收条件一致，不从自然语言猜测能力。
const coverage = computed(() => {
  const selected = new Set(props.checked);
  const rows = selected.size
    ? props.cases.filter((c) => selected.has(c.id))
    : props.cases;
  let answer = 0,
    tool = 0,
    instruction = 0,
    manual = 0;
  for (const c of rows) {
    const r = c.criteria || {};
    if (c.mode === "人工") manual++;
    else if (c.mode !== "序列" && c.expected?.trim()) answer++;
    const policy = r.policy || "默认";
    if (
      c.mode === "序列" ||
      (policy === "默认" ? c.tool : policy !== "不限") ||
      r.limit ||
      r.use_result
    )
      tool++;
    if (
      ["数字", "JSON"].includes(r.output) ||
      r.fields ||
      r.minimum ||
      r.maximum ||
      r.lines ||
      r.prefix ||
      r.suffix ||
      [r.required, r.forbidden].some((v) => v?.replace(/[,，\s]/g, ""))
    )
      instruction++;
  }
  return {
    total: rows.length,
    manual,
    items: [
      {
        name: "答案正确性",
        icon: CircleCheck,
        count: answer + manual,
        hint: "计算、提取或问答结果是否符合标准答案",
      },
      {
        name: "工具调用",
        icon: Wrench,
        count: tool,
        hint: "是否按要求选用工具、调用成功或遵守禁用规则",
      },
      {
        name: "指令遵循",
        icon: ListChecks,
        count: instruction,
        hint: "输出格式、字段、字数和关键词是否合规",
      },
    ],
  };
});
</script>
<template>
  <section class="coverage" aria-label="能力覆盖">
    <div class="between">
      <b
        >{{ checked.length ? "已选题目" : "当前数据集" }}覆盖的能力 ·
        {{ coverage.total }} 题</b
      >
      <small>一道题可测多项能力，未覆盖的项目不计分</small>
    </div>
    <div class="dimensions" aria-live="polite">
      <div
        v-for="item in coverage.items"
        :key="item.name"
        :class="{ empty: !item.count }"
      >
        <div class="row">
          <component :is="item.icon" /><b>{{ item.name }}</b
          ><strong>{{ item.count ? item.count + " 题" : "未覆盖" }}</strong>
        </div>
        <small>{{ item.hint }}</small>
      </div>
    </div>
    <small v-if="coverage.manual"
      >其中 {{ coverage.manual }} 题采用语义核验，建议配置裁判模型。</small
    >
  </section>
</template>
<style scoped>
/* 与下方成绩权重区分，题数只表示检测范围 */
.coverage {
  margin: 14px 0 18px;
  font-size: 13px;
}
.dimensions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(230px, 100%), 1fr));
  gap: 10px;
  margin-top: 10px;
}
.dimensions > div {
  background: #f3f7ff;
  border: 1px solid #e1e9fc;
  border-radius: 10px;
  padding: 12px 14px;
}
.dimensions .empty {
  background: #f7f9fc;
  border-color: #e7ebf2;
}
strong {
  margin-left: auto;
}
strong,
svg {
  color: #365dd5;
}
.empty strong,
.empty svg {
  color: #687890;
}
.dimensions small,
.coverage > small {
  display: block;
  line-height: 1.55;
  margin-top: 6px;
}
</style>
