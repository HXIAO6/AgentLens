<script setup lang="ts">
// 连接测试不保存密钥，切换地址时立即清空刚输入的凭据
import { ref, watch, computed, onMounted } from "vue";
import { api, db, write, type Row } from "./state";
import { localModels, scan } from "./local";
const { f } = defineProps<{ f: Row }>();
const defaults: Record<string, string> = {
  DeepSeek: "https://api.deepseek.com",
  Qwen: "https://dashscope.aliyuncs.com/compatible-mode/v1",
  兼容接口: "",
};
const cloud = computed(() => f.provider in defaults);
const status = ref(""),
  testing = ref(false),
  saved = f.base_url || defaults[f.provider],
  original = f.provider;
if (cloud.value && !f.base_url) f.base_url = defaults[f.provider];
onMounted(() => {
  if (f.provider === "Ollama") scan();
});
watch(
  () => [f.provider, f.base_url],
  () => {
    f.api_key = "";
    status.value = "";
  },
);
watch(
  () => [f.model, f.api_key],
  () => (status.value = ""),
);
async function switchModel() {
  f.base_url = defaults[f.provider] || "";
  f.model = f.provider === "离线" ? "本地工具" : "";
  if (f.provider === "Ollama") {
    await scan();
    f.model = localModels.value[0]?.name || "";
  }
}
// 独立清除已保存的密钥，不必删除智能体和历史配置。
async function clearKey() {
  if (!confirm("清除该智能体在本机保存的密钥？")) return;
  testing.value = true;
  try {
    await write("agents/" + f.id + "/clear", {}, "已清除专用密钥");
    f.api_key = "";
    f.ownKey = false;
    f.configured = db.agents.find((a) => a.id === f.id)?.configured;
  } catch (e) {
    status.value = e instanceof Error ? e.message : "清除失败";
  } finally {
    testing.value = false;
  }
}
async function test() {
  testing.value = true;
  try {
    const r = await api("connection", { ...f, name: f.name || "测试连接" });
    status.value = "对话请求成功 · " + r.ms + " ms";
  } catch (e) {
    status.value = e instanceof Error ? e.message : "连接失败";
  } finally {
    testing.value = false;
  }
}
</script>
<template>
  <label
    >模型服务<select
      v-model="f.provider"
      @change="switchModel"
      :disabled="testing"
    >
      <option value="离线">离线工具（按指令执行）</option>
      <option value="Ollama">Ollama 本地模型</option>
      <option>DeepSeek</option>
      <option>Qwen</option>
      <option value="兼容接口">其他服务 · OpenAI 兼容接口</option>
    </select></label
  >
  <template v-if="cloud">
    <label
      >接口地址<input
        required
        type="url"
        v-model.trim="f.base_url"
        :disabled="testing"
        placeholder="https://服务地址/v1"
    /></label>
    <label
      >模型名称<input
        required
        v-model.trim="f.model"
        :disabled="testing"
        placeholder="服务商提供的模型 ID"
    /></label>
    <label
      >API 密钥<input
        type="password"
        autocomplete="new-password"
        v-model.trim="f.api_key"
        :disabled="testing"
        :placeholder="
          f.configured && original === f.provider && saved === f.base_url
            ? '已配置，留空沿用'
            : '填写 API Key'
        "
    /></label>
    <p>
      使用 Chat Completions
      协议。{{ db.persistentKeys ? "保存后由 Windows 加密保管，重启可用。更换服务或地址需重新填写。" : "密钥仅本次运行有效。" }}测试会向上述地址发送一条简短消息，可能产生费用。
    </p>
  </template>
  <template v-if="f.provider === 'Ollama'"
    ><label
      >本机模型<select required v-model="f.model">
        <option value="">选择已安装模型</option>
        <option v-for="m in localModels" :value="m.name">{{ m.name }}</option>
      </select></label
    ><button type="button" class="link" @click="scan">
      重新检测
    </button></template
  >
  <div v-if="f.provider !== '离线'" class="row">
    <button
      type="button"
      @click="test"
      :disabled="testing || !f.model || (cloud && !f.base_url)"
    >
      {{ testing ? "连接中…" : "测试连接" }}</button
    >
    <button v-if="cloud && f.id && f.ownKey" type="button" class="link" :disabled="testing" @click="clearKey">清除密钥</button>
    <small role="status">{{ status }}</small>
  </div>
</template>
