<script setup lang="ts">
// 配置只存在于专用卡片，不把密钥写入智能体表单或浏览器存储
import { ref, computed } from "vue";
import { Scale, KeyRound, PenTool } from "lucide-vue-next";
import { api, db, refresh } from "./state";
import { writers, preferred, readyWriter } from "./writers";
// 每张角色卡独立维护密钥输入、测试结果和保存状态
const props = defineProps<{ writer?: boolean }>();
const title = props.writer ? "出题模型" : "裁判模型";
const connection = computed(() => (props.writer ? db.writer : db.judge));
const alternate = computed(
  () => props.writer && db.writer && preferred.value !== db.writer.id,
);
async function choose(event: Event) {
  const field = event.target as HTMLSelectElement;
  busy.value = true;
  note.value = "";
  failed.value = false;
  try {
    await api("writer/default?agent=" + encodeURIComponent(field.value), {});
    key.value = "";
    await refresh();
    note.value = "已更新默认出题模型";
  } catch (e) {
    failed.value = true;
    note.value = String(e);
    field.value = preferred.value;
  } finally {
    busy.value = false;
  }
}
const key = ref(""),
  busy = ref(false),
  note = ref(""),
  failed = ref(false);
async function act(action: "test" | "save" | "clear") {
  if (busy.value) return;
  if (
    action === "clear" &&
    !confirm("清除" + title + "密钥？正在进行的相关请求可能中断。")
  )
    return;
  busy.value = true;
  note.value = "";
  failed.value = false;
  try {
    const res = await api(
      (props.writer ? "writer/" : "judge/") + action,
      action === "clear" ? {} : { api_key: key.value.trim() },
    );
    if (action === "test") {
      note.value =
        "连接成功 · " +
        res.ms +
        " ms" +
        (key.value.trim() ? "，请保存密钥" : "");
      return;
    }
    key.value = "";
    await refresh();
    note.value =
      action === "clear"
        ? "密钥已清除"
        : props.writer
          ? "已保存出题密钥"
          : "已保存，评测时将使用此裁判";
  } catch (e) {
    failed.value = true;
    note.value = String(e).replace(/^Error: /, "");
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <article class="judge-card" :class="{ author: writer }">
    <!-- 专用密钥与切换到已配置的普通模型分开，避免跨服务误用密钥 -->
    <div class="judge-info">
      <div class="balance"><PenTool v-if="writer" /><Scale v-else /></div>
      <div>
        <div class="row">
          <h2>{{ title }}</h2>
          <span :class="{ ready: alternate || connection?.configured }">{{
            alternate
              ? "使用已有配置"
              : connection?.configured
                ? "密钥已配置"
                : "待配密钥"
          }}</span>
        </div>
        <select
          v-if="writer && db.writer"
          aria-label="默认出题模型"
          :value="preferred"
          :disabled="busy"
          @change="choose"
        >
          <option v-for="a in writers" :value="a.id">
            {{
              a.id === db.writer.id
                ? "DeepSeek Flash · 专用"
                : a.name + " · " + a.model + (readyWriter(a) ? "" : " · 待配置")
            }}
          </option>
        </select>
        <strong v-else>DeepSeek Flash</strong>
        <p>
          {{
            writer
              ? "用于自定义数据集出题与审题，出题时可以临时切换。"
              : "负责模型能力和自定义数据集评测的判分，不参与答题。"
          }}
        </p>
      </div>
    </div>
    <p v-if="!connection">重启后台后可配置专用出题模型。</p>
    <p v-else-if="alternate" role="status">
      {{ note || "使用所选模型自己的连接与密钥。可在下方对应卡片中编辑。" }}
    </p>
    <form v-else @submit.prevent="act('save')">
      <div class="controls">
        <label
          ><KeyRound :size="16" /><input
            type="password"
            autocomplete="off"
            :aria-label="title + ' API 密钥'"
            :placeholder="
              connection.configured
                ? '输入新密钥可替换'
                : '填写 DeepSeek API 密钥'
            "
            v-model="key"
            :disabled="busy"
            @input="note = ''"
        /></label>
        <div class="row">
          <button
            class="primary"
            :aria-label="writer ? '保存出题密钥' : '保存密钥'"
            :disabled="busy || !key.trim()"
          >
            保存密钥
          </button>
          <button
            type="button"
            @click="act('test')"
            :aria-label="writer ? '测试出题连接' : '测试连接'"
            :disabled="busy || (!key.trim() && !connection.configured)"
          >
            测试连接
          </button>
          <button
            type="button"
            class="link"
            v-if="connection.configured"
            :disabled="busy"
            @click="act('clear')"
          >
            清除
          </button>
        </div>
      </div>
      <small role="status" :class="{ failed }">{{
        busy
          ? "处理中…"
          : note || (db.persistentKeys ? "保存后重启可用。测试连接不会保存密钥。" : "密钥仅本次运行有效。测试会向官方接口发送一条短消息。")
      }}</small>
    </form>
  </article>
</template>
<style scoped>
/* 使用工作台的深蓝底色，把裁判与下方可运行的模型明确分开 */
.judge-card {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 15px;
  align-content: space-between;
  margin: 0;
  align-items: center;
  padding: 24px 26px;
  color: white;
  border: none;
  background:
    radial-gradient(ellipse at 35% 150%, #205f80, transparent 60%),
    linear-gradient(110deg, #102442, #1c4172);
  box-shadow: 0 6px 16px #1a365213;
}
.author {
  background:
    radial-gradient(ellipse at 70% 120%, #126b73, transparent 68%),
    linear-gradient(115deg, #102e49, #164e61);
}
.author select {
  max-width: 100%;
  width: 100%;
  color: #9ff6eb;
  background: #112f49;
  border-color: #ffffff42;
  margin: 5px 0;
  font-size: 13px;
  padding: 5px 8px;
}
.judge-info > div:last-child {
  min-width: 0;
}
.judge-card:before {
  content: "";
  position: absolute;
  inset: 0;
  z-index: -1;
  background: repeating-radial-gradient(
    ellipse 220px 180px at 20% 150%,
    transparent 0 13px,
    #8bdbff1a 14px,
    transparent 15px
  );
  mask-image: linear-gradient(
    100deg,
    transparent 15%,
    black 40%,
    transparent 72%
  );
}
.judge-info,
.controls {
  display: flex;
  align-items: center;
  gap: 16px;
}
.balance {
  display: grid;
  place-items: center;
  width: 56px;
  height: 56px;
  flex: none;
  background: #57e3d420;
  border: 1px solid #75ded743;
  border-radius: 16px;
  color: #72f3db;
}
.balance svg {
  height: 30px;
  width: 30px;
}
h2 {
  font-size: 19px;
  color: white;
  margin: 0;
}
span {
  font-size: 12px;
  color: #ffe1a2;
  background: #ffcb641c;
  padding: 3px 9px;
  border-radius: 20px;
}
span.ready {
  color: #77efd5;
  background: #39c9ac28;
}
strong {
  display: block;
  font-size: 14px;
  color: #91e5e2;
  margin: 6px 0;
}
p,
form small {
  font-size: 12px;
  color: #cbdcf2;
  line-height: 1.6;
  margin: 0;
}
.judge-card form {
  width: 100%;
  max-height: none;
  overflow: visible;
  padding: 0;
  background: none;
  border: 0;
  box-shadow: none;
}
.controls {
  gap: 9px;
  flex-wrap: wrap;
}
.judge-card label {
  flex: 1 1 186px;
  min-width: 0;
  flex-wrap: nowrap;
  gap: 0;
  color: #c9d9ed;
  background: #0a203d80;
  border: 1px solid #ffffff45;
  border-radius: 9px;
  margin: 0;
  padding-left: 12px;
}
.judge-card input {
  flex: 1;
  border: 0;
  background: transparent;
  padding: 10px;
  color: white;
}
input::placeholder {
  color: #c3d4ec;
}
.controls .row {
  gap: 8px;
}
.controls button {
  border-color: #ffffff42;
  color: white;
  background: #ffffff12;
  padding: 10px 14px;
}
.controls button.primary {
  color: #112b48;
  background: #8aefdf;
  border-color: transparent;
}
.controls button:disabled {
  opacity: 0.62;
}
.controls button:hover:not(:disabled) {
  border-color: white;
  filter: brightness(1.09);
}
form small {
  display: block;
  margin-top: 9px;
}
.failed {
  color: #ffceb4;
}
@container (max-width:950px) {
  .judge-card {
    grid-template-columns: 1fr;
    gap: 16px;
    padding: 20px;
  }
}
@container (max-width:530px) {
  .balance {
    width: 40px;
    height: 40px;
  }
  .balance svg {
    width: 23px;
    height: 23px;
  }
  .judge-info {
    align-items: flex-start;
    gap: 10px;
  }
  .controls label {
    flex-basis: 100%;
  }
  .controls button {
    padding: 9px 11px;
  }
}
</style>
