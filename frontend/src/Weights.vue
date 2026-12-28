<script setup lang="ts">
// 批量运行和历史回放共享同一套权重配置
import { computed } from "vue";
import type { Row } from "./state";
const props = defineProps<{ values: Row }>();
const sum = computed(() =>
  Object.values(props.values).reduce((n, v) => n + Number(v), 0),
);
function preset(answer: number, tool: number, instruction: number) {
  Object.assign(props.values, { answer, tool, instruction });
}
</script>
<template>
  <details class="weights">
    <summary>
      评分权重　答案 {{ values.answer }}% · 工具 {{ values.tool }}% · 指令
      {{ values.instruction }}%
    </summary>
    <p>
      无要求的维度不计分，其余权重按比例分配。全部达标要求每项通过，权重为零也保留约束。
    </p>
    <div class="row">
      <button type="button" @click="preset(50, 30, 20)">默认</button
      ><button type="button" @click="preset(70, 15, 15)">侧重答案</button
      ><button type="button" @click="preset(30, 50, 20)">侧重工具</button>
      <label
        v-for="(name, k) in {
          answer: '答案',
          tool: '工具',
          instruction: '指令',
        }"
        >{{ name
        }}<input
          type="number"
          min="0"
          max="100"
          v-model.number="values[k]" /></label
      ><strong v-if="sum !== 100">合计 {{ sum }}%，需为 100%</strong> <slot />
    </div>
  </details>
</template>
<style scoped>
/* 小屏自动换行，数字字段保持紧凑 */
.weights {
  margin: 15px 0;
  color: #435879;
}
.row {
  flex-wrap: wrap;
}
input {
  width: 78px;
}
strong {
  color: #b85518;
}
</style>
