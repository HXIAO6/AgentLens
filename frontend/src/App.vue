<script setup lang="ts">
// 导航与页面布局统一管理，业务表单在独立组件中
import { ref, onMounted, onUnmounted, watch } from "vue";
import { defineAsyncComponent } from "vue";
import {
  Settings,
  Plus,
  Upload,
  Menu,
  ChevronRight,
  SlidersHorizontal,
  Workflow,
  List,
  ArrowLeft,
} from "lucide-vue-next";
import Home from "./Home.vue";
import { sections, pages, parent, sectionTitle } from "./navigation";
import {
  db,
  batch,
  toast,
  modal,
  page,
  source,
  runs,
  busy,
  go,
  show,
  refresh,
  say,
} from "./state";
import Observer from "./Observer.vue";
import { useHealth, notice, openHealth } from "./runHealth";
// 页面切换后依然监测所有采集中的会话。
useHealth();
import Dialog from "./Dialog.vue";
import Bench from "./Bench.vue";
import DatasetBuilder from "./DatasetBuilder.vue";
import ModelTrial from "./ModelTrial.vue";
import Results from "./Results.vue";
import Records from "./Records.vue";
import { scan } from "./local";
const Console = defineAsyncComponent(() => import("./Console.vue"));
const Config = defineAsyncComponent(() => import("./Config.vue"));
const sort = ref("new");
const open = ref(false),
  ready = ref(false);
watch(page, () => {
  open.value = false;
  sort.value = "new";
});
let timer: number;
async function load() {
  await refresh();
  ready.value = true;
}
// 支持独立打开实时观察页
const route = ref(location.hash);
function syncRoute() {
  route.value = location.hash;
  // 接受旧的观测与轨迹链接，并保留结果页批次
  const [slug, key] = location.hash.slice(1).split("/");
  const entry = Object.entries(pages).find(([, item]) => item[1] === slug);
  if (!slug) go(0);
  if (entry) {
    go(Number(entry[0]));
    if ([4, 6].includes(page.value) && key && /^[a-z0-9-]+$/i.test(key)) {
      batch.value = key;
      if (key === "sample") source.value = "演示";
    }
  }
  const id = location.hash.match(/^#trace\/([a-z0-9-]+)$/i)?.[1];
  if (id && ready.value) {
    go(4);
    const r = db.runs.find((item) => item.id === id);
    if (r) show("执行轨迹", r);
    else say("当前数据库中找不到这条记录");
  }
  if (slug === "live") go(10);
  // 旧收藏地址仍能回到工作台
  if (!entry && slug && slug !== "live" && slug !== "trace") go(0);
}
// 内部跳转同步可收藏地址，浏览器回退时由 hashchange 恢复页面
watch([page, batch], ([id, group]) => {
  if (
    (id === 10 && location.hash.startsWith("#live")) ||
    (id === 4 &&
      modal.value === "执行轨迹" &&
      location.hash.startsWith("#trace/"))
  )
    return;
  const hash =
    "#" + pages[id][1] + ([4, 6].includes(id) && group ? "/" + group : "");
  if (location.hash !== hash && (id || location.hash))
    history.pushState(null, "", hash);
  document.title = pages[id][0] + " · AgentLens";
});
onUnmounted(() => window.removeEventListener("hashchange", syncRoute));
onMounted(() => {
  syncRoute();
  window.addEventListener("hashchange", syncRoute);
  scan().catch(() => say("未能读取本地模型"));
  load()
    .then(() => {
      if (location.hash.startsWith("#trace/")) syncRoute();
    })
    .catch(() => say("无法连接本地服务，请刷新重试"));
  timer = window.setInterval(() => {
    if (page.value === 10 || page.value === 4 || db.runs.some(busy))
      refresh().catch(() => say("服务连接中断"));
  }, 1200);
});
onUnmounted(() => clearInterval(timer));
</script>
<template>
  <aside :class="{ open }">
    <div class="brand">
      <svg width="36" height="36" viewBox="0 0 40 40" fill="none">
        <path
          d="M4 29 17 6q3-5 6 0l13 23"
          stroke="#728fff"
          stroke-width="6"
          stroke-linecap="round"
        />
        <path d="m10 31 10-17 10 17Z" fill="#39d9c0" />
        <path
          d="M10 31h20"
          stroke="#aec5ff"
          stroke-width="4"
          stroke-linecap="round"
        /></svg
      >AgentLens
    </div>
    <template v-for="group in sections" :key="group.title">
      <small>{{ group.title }}</small>
      <button
        v-for="item in group.entries"
        :key="item.id"
        :class="{ active: (parent[page] ?? page) === item.id }"
        @click="
          go(item.id);
          open = false;
        "
      >
        <component :is="item.icon" />{{ pages[item.id][0] }}
      </button></template
    >
    <footer>
      <div class="row"><i />本地服务{{ ready ? "已连接" : "连接中" }}</div>
      <small>AgentLens　/　V1.0</small>
    </footer>
  </aside>
  <div v-if="open" class="shade" @click="open = false"></div>
  <main>
    <header class="between">
      <div class="row">
        <button class="mobile" aria-label="打开导航" @click="open = true">
          <Menu /></button
        >{{ sectionTitle(page) }} <ChevronRight /> <b>{{ pages[page][0] }}</b>
      </div>
      <div class="row">
        <span class="env"><i />本地部署</span
        ><button class="plain" title="系统设置" @click="go(8)">
          <Settings />
        </button>
      </div>
    </header>
    <div class="content" v-if="ready">
      <div class="between heading" v-if="page !== 0">
        <div>
          <h1>{{ pages[page][0] }}</h1>
          <p>
            {{ pages[page][2]
            }}<span
              v-if="
                [4, 6].includes(page) && runs.some((r) => r.source === '演示')
              "
              class="sample"
              >含演示数据</span
            >
          </p>
        </div>
        <div class="row">
          <button v-if="page === 3 || (page === 6 && !batch)" @click="go(14)">
            {{ pages[14][0] }}
          </button>
          <!-- 观测入口直达同题对比，不再引导用户派发任务。 -->
          <button v-if="page === 11 || page === 12" @click="go(14)">
            <Workflow />{{ pages[14][0] }}
          </button>
          <button v-if="page === 10" @click="go(11)">
            <ArrowLeft />{{ pages[11][0] }}
          </button>
          <button v-if="page === 6 && !batch" @click="go(4)">
            <List />运行明细
          </button>
          <button v-if="page === 6 && !batch" class="primary" @click="go(3)">
            <Plus />新建{{ pages[3][0] }}
          </button>
          <button v-if="page === 4 || (page === 6 && batch)" @click="go(6)">
            <ArrowLeft />全部批次
          </button>
          <select
            aria-label="创建时间排序"
            v-if="[1, 2].includes(page)"
            v-model="sort"
          >
            <option value="new">最新创建优先</option>
            <option value="old">最早创建优先</option>
          </select>
          <button v-if="page === 4" @click="show('导入轨迹')">
            <Upload />导入轨迹
          </button>
          <button v-if="page === 4" class="primary" @click="show('新建任务')">
            <Plus />新建任务
          </button>
          <button
            v-if="page === 1"
            class="primary"
            @click="
              show('创建智能体', {
                steps: 10,
                budget: 10000,
                timeout: 90,
                system: '按任务要求调用工具，仅输出最终结果。',
                id: '',
                name: '',
                provider: '离线',
                model: '本地工具',
                tools: db.tools
                  .filter((t) => t.mode === '内置')
                  .map((t) => t.id),
              })
            "
          >
            <Plus />创建智能体
          </button>
          <button
            class="primary"
            v-if="page === 2"
            @click="show('添加工具', { mode: '替换文本' })"
          >
            <Plus />添加工具
          </button>
          <button v-if="page === 8" @click="show('检测规则', db.rules)">
            <SlidersHorizontal />检测规则
          </button>
        </div>
      </div>
      <Home v-if="page === 0" />
      <Bench v-if="page === 14" />
      <Observer
        v-if="page === 11 || page === 12"
        :key="page"
        :history-only="page === 12"
      />
      <Console v-if="page === 10" :key="route" />
      <!-- 临时去配置智能体时，在当前标签页保留未提交的选题 -->
      <KeepAlive
        ><ModelTrial v-if="page === 3" /><DatasetBuilder
          v-else-if="page === 13"
      /></KeepAlive>
      <!-- 三类批次共用同一个结果路由 -->
      <Records v-if="page === 4" /><Results v-if="page === 6" />
      <Config v-if="[1, 2, 8].includes(page)" :sort="sort" />
    </div>
  </main>
  <Dialog v-if="modal" :key="modal" />
  <!-- 不使用侧栏元素，防止窄屏导航收起时一并隐藏提醒。 -->
  <div class="health-pop" role="alert" v-if="notice">
    <strong>{{ notice.title }}</strong>
    <p>{{ notice.why }}</p>
    <button @click="openHealth(notice.id)">查看运行</button>
    <button @click="notice = undefined">知道了</button>
  </div>
  <div class="toast" v-if="toast">{{ toast }}</div>
</template>

<style scoped>
/* 仅在出现新线索时显示，不遮挡导航。 */
.health-pop {
  position: fixed;
  bottom: 20px;
  right: 18px;
  z-index: 40;
  padding: 16px 20px;
  border: 1px solid #e6d0af;
  border-radius: 15px;
  background: white;
  box-shadow: 0 10px 32px #10274d21;
  color: #794210;
  max-width: min(360px, 90vw);
  font-size: 14px;
}
.health-pop p {
  margin: 9px 0;
  color: #344966;
}
.health-pop button {
  font-size: 13px;
  margin-right: 6px;
}
</style>
