<script setup lang="ts">
// 候选信息只在当前监听内有效。仅在用户打开选择器后才请求未匹配会话。
import { computed, ref, onUnmounted } from "vue";
import {
  Search,
  ChevronRight,
  RefreshCw,
  Check,
  ArrowLeft,
} from "lucide-vue-next";
import { api, type Row } from "./state";
const props = defineProps<{ batch: string; job: Row; busy: boolean }>();
const emit = defineEmits<{ associate: [choice: Row] }>();
const opened = ref(false),
  all = ref<Row[]>([]),
  query = ref(""),
  hint = ref(""),
  loading = ref(false),
  chosen = ref("");
const auto = computed<Row[]>(() => props.job.candidates || []);
const options = computed(() =>
  opened.value ? all.value : auto.value.slice(0, 3),
);
const selected = computed(() =>
  options.value.find((c) => c.id === chosen.value),
);
const visible = computed(() =>
  options.value.filter((c) =>
    [c.title, c.project]
      .join(" ")
      .toLowerCase()
      .includes(query.value.trim().toLowerCase()),
  ),
);
let timer: number | undefined,
  serial = 0;
function close() {
  serial++;
  clearTimeout(timer);
  opened.value = false;
  all.value = [];
  query.value = "";
  chosen.value = "";
  hint.value = "";
  loading.value = false;
}
onUnmounted(close);
async function refresh() {
  clearTimeout(timer);
  opened.value = true;
  loading.value = true;
  const mark = ++serial;
  try {
    const data = await api(
      "bench/" + props.batch + "/candidates/" + props.job.id,
    );
    if (mark !== serial) return;
    all.value = data;
    hint.value = "";
    if (chosen.value && !selected.value) {
      chosen.value = "";
      hint.value = "会话已变化，请重新选择。";
    }
  } catch (e) {
    if (mark === serial) {
      hint.value = String(e);
      all.value = [];
      chosen.value = "";
    }
  } finally {
    if (mark === serial) {
      loading.value = false;
      timer = window.setTimeout(refresh, 4000);
    }
  }
}
function stamp(ts: number) {
  return ts
    ? new Date(ts * 1000).toLocaleString("zh-CN", { hour12: false })
    : "时间未知";
}
</script>
<template>
  <div class="picker">
    <div class="tools" v-if="opened">
      <button @click="close"><ArrowLeft />返回推荐</button
      ><button @click="refresh" :disabled="loading"><RefreshCw />刷新</button>
    </div>
    <template v-if="selected">
      <div class="confirm">
        <b>确认关联这条请求？</b><strong>{{ selected.title }}</strong>
        <small
          >{{ selected.project }} · {{ stamp(selected.when) }} · 新增请求
          {{ selected.turn }}</small
        >
        <p>
          {{ selected.reason }}。仅采集这条请求的执行记录。{{
            !["完整匹配", "缺少编号"].includes(selected.reason)
              ? "请先确认任务内容和限制一致。"
              : ""
          }}
        </p>
        <div class="tools">
          <button @click="chosen = ''">取消</button
          ><button
            class="primary"
            :disabled="busy"
            @click="emit('associate', selected)"
          >
            确认关联
          </button>
        </div>
      </div>
    </template>
    <template v-else>
      <input
        v-if="opened"
        v-model="query"
        aria-label="搜索候选会话"
        placeholder="搜索会话名或项目"
      />
      <p v-if="hint">{{ hint }}</p>
      <p v-else-if="opened && !visible.length">
        {{
          loading
            ? "正在查找…"
            : query
              ? "没有符合搜索条件的会话"
              : "还没有读到新请求。请检查客户端是否已发送，列表会自动刷新。"
        }}
      </p>
      <p v-else-if="!opened && auto.length">
        {{
          auto.length > 1
            ? "找到多个候选，请选择对应会话。"
            : "发现相似请求，请确认后关联。"
        }}
      </p>
      <p v-else-if="!opened">
        请在 {{ job.name }} 发送完整任务，发送后会自动关联。
      </p>
      <div class="choices" v-if="visible.length">
        <button
          class="choice"
          v-for="c in visible"
          :key="c.id"
          @click="chosen = c.id"
        >
          <span
            ><b>{{ c.title }}</b
            ><small
              >{{ c.project || job.name }} · {{ stamp(c.when) }} · 新增请求
              {{ c.turn }}</small
            ><em
              ><Check v-if="c.reason === '完整匹配'" />{{ c.reason }}</em
            ></span
          ><ChevronRight />
        </button>
      </div>
      <button class="manual" v-if="!opened" @click="refresh">
        <Search />手动选择会话
      </button>
      <small v-else>仅显示开启监听后，在 {{ job.name }} 新增的用户请求。</small>
    </template>
  </div>
</template>
<style scoped>
/* 选择和确认在原卡片中完成，避免刷新时弹窗丢失。 */
.picker,
.confirm,
.choices,
.choice span {
  display: grid;
  gap: 9px;
  min-width: 0;
}
.choices {
  max-height: 260px;
  overflow: auto;
}
button,
.tools,
em {
  display: flex;
  align-items: center;
  gap: 6px;
}
.tools,
.choice {
  justify-content: space-between;
}
svg {
  height: 15px;
  width: 15px;
  flex: none;
}
.choice,
.confirm {
  height: auto;
  white-space: normal;
  text-align: left;
  overflow-wrap: anywhere;
  background: #f4f8ff;
  border: 1px solid #dce8fc;
  border-radius: 12px;
  padding: 12px;
  min-width: 0;
}
.choice:hover {
  border-color: #5381ee;
}
.manual {
  justify-self: start;
  color: #225aca;
  border-color: #d8e4f7;
}
input {
  width: 100%;
  min-width: 0;
}
p,
small {
  margin: 0;
  line-height: 1.6;
  color: #536b8a;
  font-size: 13px;
}
em {
  font-size: 12px;
  font-style: normal;
  color: #186a78;
}
</style>
