<script setup lang="ts">
// 只保存明确配置的约束，数字 0 表示不限
import { computed } from "vue";
import { db, type Row } from "./state";
const props = defineProps<{ f: Row }>();
const c = computed(
  () => (props.f.criteria ??= { policy: "默认", output: "不限" }),
);
const limits = {
  limit: "最多调用次数",
  minimum: "最少字符",
  maximum: "最多字符",
  lines: "指定行数",
  time_ms: "耗时上限 ms",
  tokens: "Token 上限",
};
</script>
<template>
  <details class="rules">
    <summary>
      分项评测 · 工具 {{ f.mode === "序列" ? "顺序" : c.policy }} · 输出
      {{ c.output }}
    </summary>
    <p>
      请将这些要求也写入题目。默认检查预期首工具，序列模式按预期结果严格匹配。多项用逗号分隔，数值限制为
      0 时不限。
    </p>
    <div class="fields">
      <label v-if="f.mode !== '序列'"
        >工具策略<select v-model="c.policy">
          <option
            v-for="v in [
              '默认',
              '不限',
              '首个',
              '必须',
              '顺序',
              '禁用全部',
              '禁止指定',
            ]"
          >
            {{ v }}
          </option>
        </select></label
      >
      <label
        v-if="
          f.mode !== '序列' &&
          ['首个', '必须', '顺序', '禁止指定'].includes(c.policy)
        "
        >工具标识<input
          v-model="c.names"
          placeholder="mean,calculate"
          list="toolIds"
      /></label>
      <datalist id="toolIds">
        <option v-for="t in db.tools" :value="t.id">{{ t.name }}</option>
      </datalist>
      <label
        >输出格式<select v-model="c.output" @change="c.fields = ''">
          <option>不限</option>
          <option>数字</option>
          <option>JSON</option>
        </select></label
      >
      <label v-if="c.output === 'JSON'"
        >必要字段<input v-model="c.fields"
      /></label>
      <label v-if="f.mode === '完全匹配'"
        >备选答案<input v-model="c.alternatives"
      /></label>
      <label
        v-for="(name, key) in {
          required: '必须包含',
          forbidden: '不得包含',
          prefix: '指定开头',
          suffix: '指定结尾',
        }"
        >{{ name }}<input v-model="c[key]"
      /></label>
      <label v-for="(name, key) in limits"
        >{{ name
        }}<input
          type="number"
          min="0"
          placeholder="不限"
          :value="c[key] || ''"
          @input="c[key] = Number(($event.target as HTMLInputElement).value)"
      /></label>
    </div>
    <label
      ><input
        type="checkbox"
        v-model="c.use_result"
      />回答需与末次成功调用的输出一致</label
    >
    <p>耗时和用量只作提醒，不影响能力得分。</p>
  </details>
</template>
<style scoped>
/* 批量草稿也使用相同的两栏约束表单 */
.rules {
  width: 100%;
  padding: 12px;
  background: #f4f7fc;
  border-radius: 10px;
  margin: 10px 0;
}
.fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.fields label {
  display: grid;
  gap: 4px;
  margin: 0;
}
.fields input,
.fields select {
  width: 100%;
}
</style>
