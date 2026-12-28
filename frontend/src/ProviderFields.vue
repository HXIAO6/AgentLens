<script setup lang="ts">
// 连接测试不保存密钥，切换地址时立即清空刚输入的凭据
import { ref, watch, computed, onMounted } from "vue";
import { api, type Row } from "./state";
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
      协议。密钥仅在服务内存中使用，重启后需重新填写。测试会向上述地址发送一条简短消息，可能产生费用。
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
    ><small role="status">{{ status }}</small>
  </div>
</template>
