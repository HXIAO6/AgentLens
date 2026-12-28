// 仅在启动或主动刷新时发现本地模型，避免轮询运行进度时重复读取元数据
import { ref } from "vue";
import { api, go, source } from "./state";
export const localModels = ref<{ name: string; size: number }[]>([]);
export const scanning = ref(false),
  connected = ref(false),
  picked = ref("");
export async function scan() {
  if (scanning.value) return;
  scanning.value = true;
  try {
    const data = await api("ollama");
    localModels.value = data.models;
    connected.value = data.connected;
    if (!data.models.some((m) => m.name === picked.value))
      picked.value = data.models[0]?.name || "";
  } finally {
    scanning.value = false;
  }
}
export function navigate(i: number) {
  // 保留首页用户选择的数据来源
  const filter = source.value;
  go(i);
  source.value = filter;
}
