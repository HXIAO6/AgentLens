// 场景出题与自由出题共用同一份选择。密钥缺失时禁止静默切换到别的服务
import { computed, ref, watch } from "vue";
import { db, type Row } from "./state";
export const readyWriter = (a: Row) =>
  a.provider === "Ollama" || a.configured || a.base_url?.startsWith("http://");
export const writers = computed<Row[]>(() => [
  ...(db.writer ? [db.writer] : []),
  ...db.agents.filter((a) => a.provider !== "离线"),
]);
export const preferred = computed(
  () =>
    writers.value.find((a) => a.id === db.defaultWriter)?.id ??
    db.writer?.id ??
    writers.value.find(readyWriter)?.id ??
    "",
);
export function useWriter() {
  const id = ref(preferred.value);
  watch(preferred, (value) => {
    id.value = value;
  });
  watch(writers, (list) => {
    if (!list.some((a) => a.id === id.value)) id.value = preferred.value;
  });
  const selected = computed(() =>
    writers.value.find((a) => a.id === id.value && readyWriter(a)),
  );
  return { id, selected };
}
