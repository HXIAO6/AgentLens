import { ref, onMounted, onUnmounted } from "vue";
import { api, type Row } from "./state";

// 全站共用一次本机轮询。只存提醒编号和通知偏好，不存问题、模型回答或原始事件。
export const reports = ref<Row[]>([]);
export const healthError = ref("");
export const notice = ref<Row>();
export const desktop = ref(
  localStorage.getItem("lens-desktop") === "on" &&
    "Notification" in window &&
    Notification.permission === "granted",
);
export const jump = ref("");
export function openHealth(id: string) {
  notice.value = undefined;
  jump.value = id;
  location.hash = "observe";
  window.scrollTo({ top: 0, behavior: "smooth" });
}
export async function toggleDesktop() {
  if (desktop.value) desktop.value = false;
  else if ("Notification" in window)
    desktop.value = (await Notification.requestPermission()) === "granted";
  localStorage.setItem("lens-desktop", desktop.value ? "on" : "off");
}
function deliver(rows: Row[]) {
  const seen: string[] = JSON.parse(
    localStorage.getItem("lens-alerts") || "[]",
  );
  let changed = false;
  for (const r of rows) {
    for (const a of r.alerts) {
      const key = r.id + "-" + a.code + "-" + a.ids.at(-1);
      if (seen.includes(key)) continue;
      seen.push(key);
      changed = true;
      // 不对旧记录回填弹窗。停滞事件的证据本身较早，按首次命中通知。
      if (
        !["idle", "pending"].includes(a.code) &&
        (a.ts < r.since || Date.now() / 1000 - a.ts > 90)
      )
        continue;
      const title = r.provider + " · " + a.title;
      notice.value = { id: r.id, title, why: a.why, key };
      if (
        desktop.value &&
        "Notification" in window &&
        Notification.permission === "granted"
      ) {
        try {
          const n = new Notification(title, {
            body: a.why,
            tag: r.id + a.code,
          });
          n.onclick = () => {
            window.focus();
            openHealth(r.id);
            n.close();
          };
        } catch {
          desktop.value = false;
        }
      }
      // 同一会话瞬间命中多项时只弹一次，其余在诊断卡片查看。
      for (const item of r.alerts)
        seen.push(r.id + "-" + item.code + "-" + item.ids.at(-1));
      break;
    }
  }
  if (changed)
    localStorage.setItem(
      "lens-alerts",
      JSON.stringify([...new Set(seen)].slice(-200)),
    );
}
export function useHealth() {
  let stopped = false,
    timer = 0;
  async function refresh() {
    try {
      const data = await api("observe/audit/health");
      if (stopped) return;
      reports.value = data;
      healthError.value = "";
      if (
        notice.value &&
        !data.some(
          (r: Row) =>
            r.id === notice.value?.id &&
            r.alerts.some(
              (a: Row) =>
                r.id + "-" + a.code + "-" + a.ids.at(-1) === notice.value?.key,
            ),
        )
      )
        notice.value = undefined;
      deliver(data);
    } catch (e) {
      healthError.value =
        (e as Error).message === "Not Found"
          ? "请重启本地服务，启用运行监测"
          : "运行监测暂时断开，正在重连";
      reports.value = [];
      notice.value = undefined;
    } finally {
      if (!stopped)
        timer = window.setTimeout(refresh, healthError.value ? 12000 : 3000);
    }
  }
  onMounted(refresh);
  onUnmounted(() => {
    stopped = true;
    clearTimeout(timer);
  });
}
