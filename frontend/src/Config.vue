<script setup lang="ts">
// 配置入口与核心流程分离，保留智能体版本、授权和工具试运行
import {
  Bot,
  Cloud,
  Cpu,
  Pencil,
  History,
  Wrench,
  Repeat2,
  Play,
  Trash2,
  SquareTerminal,
  Activity,
  ChartNoAxesCombined,
  Files,
  Blocks,
  Clock3,
} from "lucide-vue-next";
import JudgeCard from "./JudgeCard.vue";
import { db, page, ordered, stamp, show, remove, go } from "./state";
defineProps<{ sort: string }>();
// 根据执行环境区分图标和色彩，排序变化时保持对应关系
function environment(provider: string) {
  return provider === "离线"
    ? "offline"
    : provider === "Ollama"
      ? "local"
      : "cloud";
}
</script>
<template>
  <div v-if="page === 8" class="grid">
    <article>
      <Bot class="tile" />
      <h2>智能体配置</h2>
      <p>管理本地或云端模型、提示词与授权。{{ db.persistentKeys ? "密钥由本机 Windows 账户加密保存。" : "密钥仅本次运行有效。" }}</p>
      <button @click="go(1)">智能体配置</button>
    </article>
    <article>
      <Blocks class="tile c1" />
      <h2>工具配置</h2>
      <p>试运行内置工具、添加自定义工具，再按需授权给智能体。</p>
      <button @click="go(2)">工具配置</button>
    </article>
  </div>
  <button class="link" v-else @click="go(8)">← 系统设置</button>
  <section v-if="page === 1" class="profiles">
    <!-- 两个专用角色置顶，配置与全部参评模型独立 -->
    <div class="roles"><JudgeCard /><JudgeCard writer /></div>
    <div class="grid agents">
      <article
        class="profile"
        :class="environment(a.provider)"
        v-for="a in ordered(db.agents, sort)"
        :key="a.id"
      >
        <div class="identity">
          <div class="avatar">
            <component
              :is="
                a.provider === '离线'
                  ? Bot
                  : a.provider === 'Ollama'
                    ? Cpu
                    : Cloud
              "
            />
          </div>
          <div class="name">
            <h2 :title="a.name">{{ a.name }}</h2>
            <small :title="a.provider + ' · ' + a.model"
              >{{ a.provider }} · {{ a.model }}</small
            >
          </div>
          <span
            class="status"
            :class="{
              pending: environment(a.provider) === 'cloud' && !a.configured,
            }"
            >{{
              environment(a.provider) !== "cloud"
                ? "本机执行"
                : a.configured
                  ? "密钥已配"
                  : "待配密钥"
            }}</span
          >
        </div>
        <div class="spec">
          <span
            ><Wrench />工具 <b>{{ a.tools.length }}</b> 项</span
          >
          <span
            ><Repeat2 />每题工具上限 <b>{{ a.steps }}</b> 次</span
          >
        </div>
        <div class="created">
          <Clock3 />创建于 {{ stamp(a.created)
          }}<strong>V{{ a.version }}</strong>
        </div>
        <div class="actions">
          <button class="primary" @click="show('新建任务', { original: a.id })">
            <Play />运行
          </button>
          <button @click="show('编辑智能体', a)"><Pencil />编辑</button>
          <button @click="show('版本记录', a)"><History />版本</button>
          <button
            class="delete"
            :aria-label="'删除 ' + a.name"
            title="删除"
            @click="remove('agents', a.id)"
          >
            <Trash2 />
          </button>
        </div>
      </article>
    </div>
  </section>
  <div class="grid" v-if="page === 2">
    <article v-for="(t, i) in ordered(db.tools, sort)">
      <component
        :is="
          [
            SquareTerminal,
            Activity,
            ChartNoAxesCombined,
            Files,
            Blocks,
            Clock3,
          ][i % 6]
        "
        class="tile"
        :class="'c' + (i % 3)"
      />
      <h2>{{ t.title }}</h2>
      <small>{{ t.mode }} · {{ stamp(t.created) }} </small><br /><code>{{
        t.id
      }}</code>
      <p>{{ t.hint }}</p>
      <button @click="show('工具测试', t)"><Play />试运行</button>
    </article>
  </div>
</template>

<style scoped>
/* 卡片按内容区实际宽度排布，侧栏收放时按钮保持在同一行 */
.profiles {
  container-type: inline-size;
}
.roles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 460px), 1fr));
  gap: 16px;
}
.agents {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-top: 18px;
}
.profile {
  --ink: #3964db;
  --tint: #e6eeff;
  padding: 19px;
  background: linear-gradient(126deg, #f6f9ff, white 48%);
  box-shadow: 0 3px 10px #1a365208;
  transition:
    border-color 0.18s,
    box-shadow 0.18s;
}
.profile.local {
  --ink: #087e80;
  --tint: #ddf5f2;
  background: linear-gradient(126deg, #f3fbfb, white 48%);
}
.profile.offline {
  --ink: #7052c5;
  --tint: #f0eaff;
}
.profile:hover,
.profile:focus-within {
  border-color: #aebfe6;
  box-shadow: 0 6px 20px #2039610e;
}
.identity,
.created,
.actions,
.spec,
.spec span,
.status {
  display: flex;
  align-items: center;
}
.identity {
  gap: 11px;
}
.avatar {
  width: 44px;
  height: 44px;
  display: grid;
  place-items: center;
  border-radius: 13px;
  background: var(--tint);
  color: var(--ink);
  flex: none;
}
.avatar svg {
  width: 23px;
  height: 23px;
}
.name {
  min-width: 0;
  flex: 1;
}
.name h2,
.name small {
  display: block;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.name h2 {
  font-size: 16px;
  margin: 0 0 4px;
}
.name small,
.created,
.status {
  font-size: 12px;
}
.status {
  background: #e9f8f2;
  color: #11715d;
  padding: 4px 8px;
  border-radius: 20px;
  gap: 5px;
  flex: none;
}
.status:before {
  content: "";
  width: 6px;
  height: 6px;
  background: currentColor;
  border-radius: 50%;
}
.pending {
  color: #99530a;
  background: #fff4de;
}
.spec {
  background: #f4f7fc;
  padding: 11px 0;
  margin: 18px 0 12px;
  border-radius: 9px;
  color: #536580;
  font-size: 13px;
}
.spec span {
  flex: 1;
  justify-content: center;
  gap: 5px;
}
.spec span + span {
  border-left: 1px solid #dae2ef;
}
.spec b {
  font-size: 15px;
  color: #182f50;
}
.spec svg,
.created svg,
.actions svg {
  width: 15px;
  height: 15px;
}
.created {
  gap: 6px;
  color: #647590;
  font-variant-numeric: tabular-nums;
}
.created strong {
  margin-left: auto;
  background: #f1f4fa;
  border-radius: 5px;
  padding: 3px 7px;
}
.actions {
  margin-top: 15px;
  padding-top: 14px;
  border-top: 1px solid #e9eef5;
  gap: 7px;
}
.actions button {
  padding: 8px 5px;
  gap: 6px;
  flex: 1;
}
.actions .delete {
  flex: 0 0 34px;
  color: #70819a;
  border-color: transparent;
}
.actions .delete:hover {
  background: #fff0f0;
  color: #bf3e43;
}
@container (max-width:1000px) {
  .agents {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container (max-width:660px) {
  .agents {
    grid-template-columns: 1fr;
  }
}
@container (max-width:350px) {
  .profile {
    padding: 14px;
  }
  .actions button {
    gap: 3px;
  }
  .avatar {
    width: 34px;
    height: 36px;
  }
  .spec span {
    gap: 3px;
    font-size: 12px;
  }
  .identity {
    gap: 7px;
  }
}
</style>
