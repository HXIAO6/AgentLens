<script setup lang="ts">
// 新工具只能选声明式规则或已注册的 MCP 服务
import { ref, watch } from "vue";
import { api, type Row } from "./state";
const { f } = defineProps<{ f: Row }>();
const modes: Record<string, string[]> = {
  替换文本: ["原文字", "替换为", "Hello Agent", "Agent", "世界"],
  "提取 JSON 字段": [
    "字段路径（用点分隔）",
    "",
    '{"user":{"name":"小林"}}',
    "user.name",
    "",
  ],
  词典查询: ["词典 JSON", "", "Agent", '{"Agent":"智能体","Tool":"工具"}', " "],
  添加前后缀: ["前缀", "后缀", "完成", "【", "】"],
  MCP: ["服务", "工具", "{}", "", ""],
};
const servers = ref<string[]>([]),
  catalog = ref<Row[]>([]);
watch(
  () => f.mode,
  async (mode) => {
    const row = modes[mode];
    f.sample = row[2];
    f.first = row[3];
    f.second = row[4];
    if (mode === "MCP") {
      servers.value = (await api("desk")).servers;
      f.first = servers.value[0];
    }
  },
  { immediate: true },
);
watch(
  () => f.first,
  async (name) => {
    if (f.mode !== "MCP" || !name) return;
    catalog.value = [];
    f.second = "";
    const tools = await api("desk/tools/" + encodeURIComponent(name));
    if (f.first === name) {
      catalog.value = tools;
      f.second = tools[0]?.name || "";
    }
  },
);
watch(
  () => f.second,
  (name) => {
    if (f.mode !== "MCP") return;
    const tool = catalog.value.find((t) => t.name === name);
    if (tool) {
      f.hint = tool.description + "。输入 JSON 对象字符串";
      f.sample = JSON.stringify(
        Object.fromEntries(
          Object.keys(tool.schema.properties || {}).map((k) => [k, ""]),
        ),
      );
    }
  },
);
</script>
<template>
  <label
    >工具名称<input
      required
      maxlength="50"
      v-model.trim="f.title"
      placeholder="例如 提取作者"
  /></label>
  <label
    >调用标识<input
      required
      pattern="[a-z][a-z0-9_]{1,47}"
      placeholder="例如 extract_author"
      v-model.trim="f.id"
  /></label>
  <label
    >类型<select v-model="f.mode">
      <option v-for="m in Object.keys(modes)">{{ m }}</option>
    </select></label
  >
  <template v-if="f.mode === 'MCP'">
    <label
      >服务<select required v-model="f.first">
        <option v-for="s in servers">{{ s }}</option>
      </select></label
    >
    <label
      >工具<select required v-model="f.second">
        <option v-for="s in catalog">{{ s.name }}</option>
      </select></label
    >
    <small
      >仅可使用 data/mcp.json
      已授权的服务。试运行及智能体调用会向该服务传递输入。</small
    ></template
  >
  <template v-else
    ><label>{{ modes[f.mode][0] }}<input v-model="f.first" /></label
    ><label v-if="modes[f.mode][1]"
      >{{ modes[f.mode][1] }}<input v-model="f.second" /></label
  ></template>
  <label
    >用途与输入要求<input
      required
      maxlength="260"
      v-model="f.hint"
      placeholder="说明何时调用及输入格式"
  /></label>
  <label>示例输入<textarea required v-model="f.sample" /></label>
  <small>保存后可以试运行。在智能体配置中勾选授权后，模型才可以使用。</small>
</template>
