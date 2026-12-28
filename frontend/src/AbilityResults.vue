<script setup lang="ts">
// 配对以题型、版本、生成编号为准。取消或待复核不能当作失败，单边缺题不合并。
import { computed } from "vue";
import type { Row } from "./state";
const props = defineProps<{ questions: Row[]; models: Row[] }>();
defineEmits<{ choose: [skill: string] }>();
// 故障前就选错工具的样本标记为未触发，不能据此判断重试能力
const groups = computed(() =>
  Array.from(
    new Set<string>(props.questions.map((q) => q.case.probe.skill)),
  ).map((skill) => {
    const rows = props.questions.filter((q) => q.case.probe.skill === skill);
    const pairs = new Map<string, { A: Row[]; B: Row[] }>();
    for (const q of rows) {
      const p = q.case.probe,
        key = [p.version, p.seed, p.design?.code ?? p.level, q.case.suite].join(
          "/",
        );
      if (!pairs.has(key)) pairs.set(key, { A: [], B: [] });
      const pair = pairs.get(key)!;
      if (p.variant === "A") pair.A.push(q);
      else pair.B.push(q);
    }
    const metrics = props.models.map((m, i) => {
      const state = (q: Row) => q.items[i].evaluation.label;
      const pass = (q: Row) => state(q) === "全部达标";
      // 能力对照也必须使用双方共同可判定的样本
      const known = (q: Row) => q.valid.full;
      let both = 0,
        complete = 0;
      for (const pair of pairs.values()) {
        pair.A.forEach((a, n) => {
          const b = pair.B[n];
          if (!b || !known(a) || !known(b)) return;
          complete++;
          if (pass(a) && pass(b)) both++;
        });
      }
      const faults = rows
        .filter(
          (q) =>
            q.case.probe.variant === "B" &&
            q.case.probe.skill === "异常恢复" &&
            known(q),
        )
        .map((q) => q.items[i].evaluation.recovery);
      const missed = faults.filter(
        (x) => !x || x === "未触发超时" || x === "未触发异常",
      ).length;
      const triggered = faults.length - missed;
      const restored = faults.filter((x) => x === "已恢复").length;
      const n = rows.filter(known).length;
      return {
        n,
        hits: rows.filter((q) => known(q) && pass(q)).length,
        triggered,
        restored,
        missed,
        unknown: rows.length - n,
        both,
        complete,
      };
    });
    return { skill, metrics };
  }),
);
</script>
<template>
  <section class="ability">
    <div class="between">
      <h3>能力对照 · {{ groups.length }} 项</h3>
      <small>点击能力查看原题和轨迹</small>
    </div>
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>测试能力</th>
            <th v-for="m in models">
              {{ m.model
              }}<small
                v-if="models.filter((x) => x.model === m.model).length > 1"
              >
                · {{ m.name }}</small
              >
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="g in groups">
            <td>
              <button class="link" @click="$emit('choose', g.skill)">
                {{ g.skill }} ↘
              </button>
            </td>
            <td v-for="m in g.metrics">
              <div class="line">
                <strong>{{ m.n ? m.hits + " / " + m.n : "待判定" }}</strong>
                <small v-if="m.unknown">{{ m.unknown }} 题未判定</small>
                <small v-else-if="m.complete"
                  >两题都达标 {{ m.both }} / {{ m.complete }} 组</small
                >
              </div>
              <div class="track">
                <div
                  :style="{ width: (m.n ? (100 * m.hits) / m.n : 0) + '%' }"
                ></div>
              </div>
              <small v-if="m.triggered"
                >异常处理达标 {{ m.restored }} / {{ m.triggered }}</small
              >
              <small v-if="m.missed">有 {{ m.missed }} 题未触发预设异常</small>
            </td>
          </tr>
          <tr>
            <td>平均耗时 / Token</td>
            <td v-for="m in models">
              {{ m.seconds ?? "—" }} 秒 · {{ m.tokens ?? "未上报" }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p>
      每格为全部达标题数 / 可判定题数，未判定题不进入分母。异常恢复仅在 B
      题设置故障或异常返回。小样本结果只代表本批题目。
    </p>
  </section>
</template>
<style scoped>
/* 保持多模型的同一能力在一行，避免把小样本直接换算成排行榜 */
.ability {
  margin: 20px 0 24px;
}
.scroll {
  margin-top: 12px;
}
td:not(:first-child) {
  min-width: 178px;
}
.line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.line small {
  font-size: 12px;
}
.track {
  height: 5px;
  background: #e7edf6;
  border-radius: 6px;
  margin-top: 8px;
  overflow: hidden;
}
.track div {
  height: 100%;
  background: #15978d;
}
</style>
