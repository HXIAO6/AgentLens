<script setup lang="ts">
// 判词与证据分开，标明实际计分档位，存疑时不显示为最终成绩
import type { Row } from "./state";
defineProps<{ ev: Row }>();
const bands = ["未完成", "少量完成", "部分完成", "基本完成", "完全满足"];
</script>
<template>
  <div class="grade" v-if="ev.judge">
    <small
      >{{ ev.judge.model }} · {{ ev.judge.rechecked ? "已自动复审 · " : ""
      }}{{ ev.conflicts?.length ? "暂不计分" : "裁判点评" }}</small
    >
    <!-- 原始档位不受用户调整维度权重影响 -->
    <details v-if="ev.items && ev.judge?.marks">
      <summary>逐项判分 · {{ ev.items.length }} 项</summary>
      <p v-for="(i, n) in ev.items" :key="n">
        <b>{{ ev.judge.marks[n] }} / 4</b>　{{ i.goal }}（原始分值
        {{ i.points }}）
      </p>
    </details>
    <div class="levels">
      <template
        v-for="(name, k) in {
          answer: '答案',
          tool: '执行过程',
          instruction: '指令',
        }"
        ><span
          v-if="ev.parts[k].level != null"
          :class="{ low: ev.parts[k].level < 4 }"
          >{{ name }} {{ Number(ev.parts[k].level.toFixed(2)) }}/4 ·
          {{ bands[ev.parts[k].level] ?? "加权档位" }}</span
        ></template
      >
    </div>
    <p v-for="issue in ev.conflicts" class="low">{{ issue }}</p>
    <!-- 把格式核验和内容质量分开说明，避免代码围栏被误解为答案错误 -->
    <p
      v-if="
        ev.criteria.output === 'JSON' &&
        ev.parts.instruction.checks.some(
          (c: Row) => c.name === '标准 JSON' && c.state === '未通过',
        ) &&
        ev.parts.answer.level === 4
      "
    >
      答案内容正确，但输出不能直接作为 JSON 解析。
    </p>
    <p v-else>{{ ev.judge.why }}</p>
    <p v-if="ev.parts.tool.level != null || ev.efficiency.calls">
      过程 · {{ ev.judge.process }}
    </p>
  </div>
</template>
<style scoped>
.grade {
  margin: 12px 0;
  line-height: 1.65;
  font-size: 13px;
}
.grade p {
  margin: 6px 0;
}
.levels {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 7px;
}
.levels span {
  padding: 3px 7px;
  color: #096960;
  background: #def6ef;
  border-radius: 6px;
  font-size: 12px;
}
.grade .low {
  color: #994506;
  background: #fff1da;
  border-radius: 6px;
  padding: 3px 7px;
}
</style>
