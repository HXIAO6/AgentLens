<script setup lang="ts">
// 共享紧凑卡片，选择状态由当前页面维护
import ChoiceCard from "./ChoiceCard.vue";
// 默认点击会话即可开始。只有想调整范围或无法匹配目录时才展开设置
import { computed, ref } from "vue";
import { RefreshCw, ChevronRight, Folder, Settings2 } from "lucide-vue-next";
import type { Row } from "./state";
const props = defineProps<{
  sessions: Row[];
  providers: Row[];
  current: Row[];
  working: boolean;
  loading: boolean;
}>();
// 由后端注册表提供来源和接入状态，不在页面写死产品列表
const selected = ref("");
const source = computed(
  () =>
    props.providers.find((v) => v.id === selected.value) ??
    props.providers.find((v) => v.available) ??
    props.providers[0],
);
const visible = computed(() =>
  props.sessions.filter((s) => !source.value || s.provider === source.value.id),
);
function switchTo(id: string) {
  selected.value = id;
  custom.value = undefined;
  recent.value = false;
}
// 按项目标识归组，同名项目仍可通过根目录区分。刷新时保留手动折叠状态
const expanded = ref<Record<string, boolean>>({});
const groups = computed(() => {
  const map = new Map<string, Row>();
  for (const s of visible.value) {
    const key = s.projectId || s.directory || "unknown";
    if (!map.has(key))
      map.set(key, {
        key,
        name: s.projectName || "未识别项目",
        root: s.projectRoot || "",
        items: [],
        available: 0,
        active: false,
      });
    const group = map.get(key)!;
    group.items.push(s);
    if (s.available !== false) group.available++;
    if (props.current.some((h) => h.session === s.id)) group.active = true;
  }
  return [...map.values()].sort(
    (a, b) =>
      Number(b.active) - Number(a.active) ||
      Number(!!b.available) - Number(!!a.available),
  );
});
function isOpen(group: Row, index: number) {
  return expanded.value[group.key] ?? (group.active || index === 0);
}
const emit = defineEmits<{ refresh: []; start: [item: Row] }>();
const custom = ref<Row>(),
  recent = ref(false);
function edit(s: Row) {
  custom.value = custom.value?.id === s.id ? undefined : { ...s };
  recent.value = false;
}
const time = (n: number) =>
  new Date(n * 1000).toLocaleString("zh-CN", { hour12: false });
</script>
<template>
  <article class="picker">
    <div class="between">
      <h3>添加观测</h3>
      <button :disabled="loading || working" @click="emit('refresh')">
        <RefreshCw />刷新
      </button>
    </div>
    <div class="providers" aria-label="选择智能体来源">
      <ChoiceCard
        button
        icon="agent"
        v-for="item in providers"
        :key="item.id"
        :heading="item.name"
        :detail="
          item.detected
            ? item.count
              ? item.available + ' / ' + item.count + ' 可观测'
              : '暂无会话'
            : '未发现'
        "
        :selected="item.id === source?.id"
        :disabled="working"
        @click="switchTo(item.id)"
      />
    </div>
    <p v-if="source?.note" role="status">{{ source.note }}</p>
    <p v-else-if="visible.length">
      点击会话名开始观测。仅记录工具摘要和所选目录的源码差异，保存在本机。新操作在智能体写入日志后显示。
    </p>
    <div class="sessions" :key="source?.id">
      <section v-for="(group, i) in groups" :key="group.key" class="project">
        <button
          class="groupHead"
          :aria-expanded="isOpen(group, i)"
          @click="expanded[group.key] = !isOpen(group, i)"
        >
          <ChevronRight class="arrow" /><Folder />
          <span
            ><strong>{{ group.name }}</strong
            ><small v-if="group.root">{{ group.root }}</small></span
          >
          <em v-if="group.active">观测中</em
          ><small
            >{{ group.items.length }} 个会话 ·
            {{ group.available }} 可观测</small
          >
        </button>
        <div v-if="isOpen(group, i)">
          <template v-for="s in group.items" :key="s.id">
            <div class="line">
              <button
                class="pick"
                :class="{ missing: s.available === false }"
                :disabled="
                  s.available === false ||
                  working ||
                  loading ||
                  current.some((h) => h.session === s.id)
                "
                @click="s.directory ? emit('start', s) : edit(s)"
              >
                <span
                  ><strong>{{ s.name }}</strong
                  ><small
                    v-if="
                      s.available !== false &&
                      (!s.directory || s.directory !== group.root)
                    "
                    >观测目录　{{ s.directory || "点击填写目录"
                    }}{{ s.reused ? " · 沿用上次" : "" }}</small
                  ></span
                >
                <span class="time">{{ time(s.mtime) }}</span>
                <b
                  >{{
                    current.some((h) => h.session === s.id)
                      ? "已添加"
                      : s.available === false
                        ? "暂无日志"
                        : s.directory
                          ? "开始观测"
                          : "设置目录"
                  }}<ChevronRight
                /></b>
              </button>
              <button
                v-if="
                  s.available !== false &&
                  !current.some((h) => h.session === s.id)
                "
                class="plain"
                :disabled="working"
                :aria-label="'调整目录 · ' + s.name"
                title="调整目录或观测名称"
                @click="edit(s)"
              >
                <Settings2 />
              </button>
            </div>
            <div
              v-if="
                s.available !== false &&
                custom &&
                custom.id === s.id &&
                !current.some((h) => h.session === s.id)
              "
              class="custom"
            >
              <label
                >观测名称<input v-model.trim="custom.name" maxlength="60"
              /></label>
              <label
                >项目目录<input
                  aria-label="项目目录"
                  v-model.trim="custom.directory"
                  placeholder="填写本机项目文件夹的完整路径"
              /></label>
              <label
                ><input
                  type="checkbox"
                  v-model="recent"
                />回填最近一轮工具事件（最多读取末尾 4 MB）</label
              >
              <button
                class="primary"
                :disabled="working || loading || !custom.directory"
                @click="emit('start', { ...custom, recent })"
              >
                开始观测
              </button>
            </div>
          </template>
        </div>
      </section>
    </div>
    <p v-if="!visible.length && !source?.note">
      {{
        loading
          ? "正在读取会话名称…"
          : "还没有找到会话，请先在对应智能体中开始任务，再刷新。"
      }}
    </p>
  </article>
</template>
<style scoped>
/* 名称优先显示，同名会话通过目录和最近活动时间区分 */
.picker {
  margin: 14px 0;
}
.sessions {
  max-height: 48vh;
  overflow: auto;
}
.line,
.pick,
.pick small,
.pick b,
.custom {
  display: flex;
  align-items: center;
  gap: 10px;
}
.line {
  border-top: 1px solid var(--line);
  padding: 6px 0;
}
.pick {
  flex: 1;
  min-width: 0;
  text-align: left;
  justify-content: space-between;
  border-color: transparent;
  padding: 13px;
}
.pick:hover {
  background: #f1f6ff;
}
.pick span:first-child {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.pick strong {
  font-size: 15px;
}
.pick small {
  margin-top: 7px;
  font-size: 12px;
}
.pick svg {
  width: 15px;
  flex-shrink: 0;
}
.time {
  color: #657590;
  font-size: 12px;
}
.pick b {
  color: #315bd2;
  gap: 3px;
  white-space: nowrap;
}
.pick:disabled b {
  color: #087565;
}
.custom {
  padding: 14px;
  background: #f3f6fb;
  flex-wrap: wrap;
  border-radius: 10px;
}
.custom label {
  flex-wrap: wrap;
}
.custom label:nth-child(2) {
  flex: 1;
  min-width: min(100%, 260px);
}
.custom input:not([type="checkbox"]) {
  flex: 1;
}
@media (max-width: 850px) {
  .pick {
    flex-wrap: wrap;
    padding: 8px;
  }
  .pick span:first-child {
    flex-basis: 100%;
  }
  .line {
    gap: 0;
  }
  .pick small {
    overflow-wrap: anywhere;
  }
}
/* 项目名与目录分行展示，状态用文字表达 */
.project {
  margin: 0 4px 8px 0;
  border: 1px solid #dfe6f0;
  border-radius: 12px;
  overflow: hidden;
}
.groupHead {
  width: 100%;
  border: 0;
  justify-content: flex-start;
  text-align: left;
  background: #f5f8fd;
  padding: 14px;
  gap: 10px;
}
.groupHead span {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.groupHead strong {
  font-size: 15px;
}
.groupHead span small {
  display: block;
  margin-top: 5px;
}
.groupHead svg {
  width: 17px;
  flex-shrink: 0;
  color: #4766bf;
}
.groupHead[aria-expanded="true"] .arrow {
  transform: rotate(90deg);
}
.groupHead em {
  background: #d9f4ee;
  color: #076856;
  padding: 4px 8px;
  border-radius: 8px;
  font-style: normal;
}
.line {
  padding: 2px 10px 2px 30px;
}
.pick.missing:disabled {
  opacity: 1;
  color: #64728b;
}
.pick.missing b {
  color: #758194;
}
@media (max-width: 700px) {
  .groupHead {
    flex-wrap: wrap;
  }
  .groupHead span {
    flex-basis: 68%;
  }
  .line {
    padding-left: 5px;
  }
  .groupHead > small {
    margin-left: auto;
  }
}
/* 来源切换固定在列表上方，手机上也能直接看到接入状态 */
.providers {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 155px), 1fr));
  gap: 10px;
  margin-top: 14px;
}
@media (max-width: 600px) {
  .providers {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 6px;
  }
  .providers :deep(.glyph) {
    display: none;
  }
  .providers :deep(.choice) {
    padding: 8px 6px;
  }
}
</style>
