<script setup lang="ts">
// 逐题对比与轨迹详情复用相同的判定依据
import type { Row } from "./state";
defineProps<{ ev: Row }>();
</script>
<template>
  <div class="evidence">
    <details
      v-for="(title, key) in {
        answer: '答案正确性',
        tool: '工具调用',
        instruction: '指令遵循',
      }"
      :open="ev.parts[key].state !== '通过' && ev.parts[key].checks.length > 0"
    >
      <summary>
        <!-- 规则暂时无法判断时，AI 已评过的题不再提示必须人工确认 -->
        {{ title
        }}<b :data-state="ev.parts[key].state">{{
          ev.parts[key].state.replace("待复核", "暂不计分")
        }}</b>
      </summary>
      <div v-for="c in ev.parts[key].checks">
        <b :data-state="c.state">{{
          c.state.replace("待复核", ev.judge ? "仅供裁判参考" : "暂不计分")
        }}</b>
        ·
        {{
          c.name
            .replace("需人工判分", "暂不计分")
            .replace("人工判定", "语义核验")
        }}<br />{{ c.reason.replace("需人工核对答案", "规则无法独立判定") }}
      </div>
      <div v-if="!ev.parts[key].checks.length">本题未设此项要求</div>
    </details>
    <details>
      <summary>
        效率与风险
        <b>{{
          ev.safety.incomplete ? "证据有限" : ev.safety.flags.length + " 项提醒"
        }}</b>
      </summary>
      <div>
        {{ ev.efficiency.ms ?? "—" }} ms ·
        {{ ev.efficiency.tokens ?? "—" }} Token · 失败调用
        {{ ev.safety.failed }} 次
      </div>
      <div v-for="l in ev.efficiency.limits">
        {{ l.name }} · {{ l.state }} · {{ l.reason }}
      </div>
      <div v-for="flag in ev.safety.flags">{{ flag }}</div>
    </details>
  </div>
</template>
<style scoped>
/* 文字保留完整状态，颜色只辅助区分 */
.evidence {
  margin: 12px 0;
  font-size: 13px;
}
.evidence details {
  border-top: 1px solid #e7edf5;
  padding: 10px 0;
  margin: 0;
}
.evidence summary {
  color: #41516b;
  cursor: pointer;
}
.evidence summary b {
  float: right;
}
.evidence details div {
  padding: 7px 9px;
  margin-top: 6px;
  background: #f5f7fb;
  line-height: 1.65;
  overflow-wrap: anywhere;
}
.evidence b {
  color: #71819a;
}
b[data-state="通过"] {
  color: #067b66;
}
b[data-state="未通过"] {
  color: #bf462a;
}
b[data-state="待复核"] {
  color: #a86615;
}
</style>
