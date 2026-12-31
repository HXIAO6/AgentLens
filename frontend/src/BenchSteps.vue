<script setup lang="ts">
// 从服务端对比状态恢复当前步骤，不依赖浏览器临时进度。
import { Check } from "lucide-vue-next";
defineProps<{ step: number }>();
</script>
<template>
  <ol aria-label="任务对比流程">
    <li
      v-for="(name, i) in ['设置任务', '发送与跟踪', '查看结果']"
      :key="name"
      :class="{ done: i + 1 < step }"
      :aria-current="step === i + 1 ? 'step' : undefined"
    >
      <span
        ><Check v-if="i + 1 < step" /><template v-else>{{
          i + 1
        }}</template></span
      >{{ name }}
    </li>
  </ol>
</template>
<style scoped>
/* 连接线只表示阶段顺序，不作为可点击的导航。 */
ol,
li,
span {
  display: flex;
  align-items: center;
}
ol {
  margin: 0;
  padding: 14px 24px;
  border: 1px solid #dde7f5;
  border-radius: 14px;
  background: white;
}
li {
  font-size: 14px;
  gap: 9px;
  font-weight: 600;
  color: #657998;
  white-space: nowrap;
}
li:not(:last-child) {
  flex: 1;
}
li:not(:last-child)::after {
  content: "";
  height: 2px;
  flex: 1;
  margin: 0 16px 0 8px;
  background: #e1eaf6;
}
span {
  width: 27px;
  height: 27px;
  justify-content: center;
  background: #edf2fa;
  border-radius: 50%;
  font-variant-numeric: tabular-nums;
}
[aria-current] {
  color: #2455da;
}
[aria-current] span {
  background: #345fea;
  color: white;
  box-shadow: 0 0 0 4px #edf3ff;
}
.done {
  color: #007964;
}
.done span,
.done:not(:last-child)::after {
  background: #d4f6ee;
}
svg {
  width: 16px;
}
@media (max-width: 620px) {
  ol {
    padding: 12px 8px;
  }
  li {
    gap: 4px;
    font-size: 12px;
  }
  span {
    width: 20px;
    height: 20px;
  }
  li:not(:last-child)::after {
    margin: 0 4px;
  }
}
</style>
