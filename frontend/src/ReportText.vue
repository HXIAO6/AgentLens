<script setup lang="ts">
// 只解析标题、强调和简单表格，用 Vue 文本插值避免执行模型返回的 HTML
import { computed } from "vue";
const props = defineProps<{ value: string }>();
const parts = computed(() => {
  const out: { text: string; heading: boolean; table: string[][] }[] = [];
  for (const line of props.value.split("\n")) {
    const text = line.trim().replace(/\*\*/g, "");
    if (!text) continue;
    if (text.startsWith("|") && text.endsWith("|")) {
      const cells = text
        .slice(1, -1)
        .split("|")
        .map((c) => c.trim());
      if (cells.every((c) => /^:?-+:?$/.test(c))) continue;
      if (!out[out.length - 1]?.table.length)
        out.push({ text: "", heading: false, table: [cells] });
      else out[out.length - 1]!.table.push(cells);
    } else
      out.push({
        text: text.replace(/^#+\s+/, ""),
        heading: /^#+\s/.test(text),
        table: [],
      });
  }
  return out;
});
</script>
<template>
  <div class="reportText">
    <template v-for="part in parts">
      <div class="sheet" v-if="part.table.length">
        <table>
          <tbody>
            <tr v-for="(row, i) in part.table">
              <component :is="i === 0 ? 'th' : 'td'" v-for="cell in row">{{
                cell
              }}</component>
            </tr>
          </tbody>
        </table>
      </div>
      <h4 v-else-if="part.heading">{{ part.text }}</h4>
      <p v-else>{{ part.text }}</p>
    </template>
  </div>
</template>
<style scoped>
/* 窄屏仅在表格区域横向滚动 */
.sheet {
  overflow: auto;
  margin: 14px 0;
  background: white;
  border-radius: 8px;
}
.sheet table {
  min-width: 0;
  width: 100%;
}
.sheet td,
.sheet th {
  padding: 9px 12px;
  white-space: nowrap;
  text-align: left;
}
.reportText h4 {
  margin: 16px 0 6px;
}
.reportText p {
  line-height: 1.75;
  margin: 6px 0;
}
</style>
