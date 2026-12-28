<script setup lang="ts">
// 仅展示服务端固定裁判，不再从普通模型列表选择
import { db, go } from "./state";
import { sameJudgeModel } from "./judging";
defineProps<{ entrants: string[] }>();
</script>
<template>
  <div class="row judge">
    <strong>裁判模型</strong> DeepSeek Flash
    <small v-if="sameJudgeModel(entrants)">与裁判同款，评分可能有偏差</small>
    <button type="button" class="link" @click="go(1)">
      {{ db.judge.configured ? "密钥已配置" : "去配置密钥 →" }}
    </button>
  </div>
</template>
<style scoped>
.judge {
  font-size: 13px;
  gap: 8px;
}
.judge small {
  color: #ae451c;
}
</style>
