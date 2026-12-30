<script setup lang="ts">
// 按题汇总差异，仅提供自动补评和复评，历史判定保持可追溯
import { computed, onMounted, onUnmounted, ref } from "vue";
import { db, api, show, type Row } from "./state";
import GradeEvidence from "./GradeEvidence.vue";
import SemanticJudge from "./SemanticJudge.vue";
import { approveJudge } from "./judging";
// 复评沿用与新批次一致的固定裁判
import { differences } from "./reporting";
const props = defineProps<{ questions: Row[]; models: Row[]; group: string }>();
const emit = defineEmits<{ reload: []; progress: []; locate: [n: number] }>();
const info = ref<Row>({}),
  filter = ref(0),
  limit = ref(5);
const sets = computed(() => {
  const all = props.questions.map((q) => ({ q, tags: differences(q) }));
  return [
    all.filter((x) => x.tags.length),
    all.filter((x) =>
      x.q.items.some((r: Row) => r.decision || r.evaluation.judge),
    ),
    all,
  ];
});
const rows = computed(() => sets.value[filter.value]);
// 每条进度从服务端读取，完整对比节流刷新，避免 600 条大批次反复重绘
let lastRefresh = 0,
  saved = -1;
async function pause() {
  try {
    await api("results/" + props.group + "/pause", {});
    await poll();
  } catch (e) {
    info.value.error = String(e);
  }
}
let timer = 0,
  closed = false;
// 仅在本批次有后台裁判任务时轮询，完成后取回最新结论
async function poll(start = false, force = true) {
  // 用户主动重判时保留上一次裁判意见，人工判定不参与覆盖
  if (start && !approveJudge(props.models.map((m) => m.model))) return;
  clearTimeout(timer);
  const wasActive = info.value.active;
  try {
    const url = "results/" + props.group + "/review";
    if (start) {
      info.value.active = true;
      await api(
        url +
          "?force=" +
          force +
          "&judge_id=" +
          encodeURIComponent(db.judge.id),
        {},
      );
    }
    const state = await api(url);
    if (closed) return;
    info.value = state;
    if (state.active) {
      if (
        !state.force &&
        state.saved !== saved &&
        Date.now() - lastRefresh > 6500
      ) {
        lastRefresh = Date.now();
        saved = state.saved;
        emit("progress");
      }
      timer = window.setTimeout(() => poll(), 1800);
    } else if (wasActive || start) emit("reload");
  } catch (e) {
    info.value = { error: String(e) };
  }
}
onMounted(() => poll());
onUnmounted(() => {
  closed = true;
  clearTimeout(timer);
});
</script>
<template>
  <section class="diff">
    <div class="between">
      <h3>差异与判分</h3>
      <div v-if="info.active" class="row">
        <b
          >{{ info.model || "裁判" }} · {{ info.force ? "复评暂存" : "已判分" }}
          {{ info.done }} / {{ info.total }}</b
        >
        <progress
          :value="info.done"
          :max="info.total || 1"
          aria-label="判分进度"
        />
        <small v-if="info.concurrency">并发上限 {{ info.concurrency }}</small>
        <button v-if="info.pausable" @click="pause">暂停判分</button>
      </div>
      <div v-else-if="info.repeatable" class="row">
        <SemanticJudge :entrants="models.map((m) => m.model)" />
        <!-- 服务端按同一条件筛选，旧版服务仅补缺失成绩 -->
        <button
          v-if="info.available && !info.staged"
          class="primary"
          @click="poll(true, false)"
        >
          {{ info.saved ? "继续判分" : "开始判分" }} {{ info.available }} 条
        </button>
        <button @click="poll(true)">
          {{
            info.staged
              ? "继续整批复评 · 已保存 " + info.staged + " / " + info.repeatable
              : "整批复评 " + info.repeatable + " 条回答"
          }}
        </button>
      </div>
      <small v-else>当前没有可自动复评的回答</small>
    </div>
    <p v-if="info.blocked?.length">
      第
      {{
        info.blocked.join("、")
      }}
      题有旧版题面或工具问题，受影响的回答已排除。请用新版题库重新作答。
    </p>
    <p v-if="info.scopeReview">
      有 {{ info.scopeReview }} 条旧判分可能误扣补充说明，继续判分可复核。
    </p>
    <small v-if="info.repeatable && !info.active"
      >{{
        info.autoReview
          ? "裁判初评存疑时自动复审一次。补评只处理缺失、存疑或冲突的回答。"
          : "当前服务只补评缺失成绩，重启后支持存疑回答自动复审。"
      }}整批复评按条暂存，全部完成后统一更新。</small
    >
    <p
      v-if="
        !info.active &&
        info.available &&
        questions.some((q) =>
          q.items.some((r: Row) => r.evaluation.label === '等待裁判'),
        )
      "
    >
      仍有回答未完成 AI 评分，请检查裁判后复评。
    </p>
    <small v-if="info.retries">自动重试 {{ info.retries }} 次</small>
    <details v-if="info.issues?.length">
      <summary>判分异常 · {{ info.issues.length }} 条</summary>
      <p v-for="x in info.issues">
        第 {{ x.number }} 题 · {{ x.model }} · {{ x.reason }}
        <button class="link" @click="emit('locate', x.number)">查看原题</button>
      </p>
    </details>
    <p v-if="info.error">
      {{ info.error }} <button @click="poll()">刷新</button>
    </p>
    <div class="row">
      <button
        v-for="(s, i) in ['差异与失分', '判分记录', '全部题目']"
        :aria-pressed="filter === i"
        @click="
          filter = i;
          limit = 5;
        "
      >
        {{ s }}　{{ sets[i].length }}
      </button>
    </div>
    <small v-if="!rows.length">此分类暂无题目</small>
    <details v-for="{ q, tags } in rows.slice(0, limit)" :key="q.number">
      <summary>
        <span>第 {{ q.number }} 题</span
        ><strong>{{
          q.case.probe
            ? q.case.probe.title + " · " + q.case.probe.variant
            : q.case.prompt
        }}</strong
        ><small>{{ tags.slice(0, 2).join(" · ") || "全部达标" }}</small>
      </summary>
      <!-- 异常题两侧题面相同，需明确提示改变的是环境 -->
      <small v-if="q.case.probe?.design"
        >对照点　{{ q.case.probe.design.contrast }}</small
      >
      <p>{{ q.case.prompt }}</p>
      <small
        >{{ q.items[0].evaluation.rubric }} · 本题权重　答案
        {{ q.items[0].evaluation.effective.answer }}%　工具
        {{ q.items[0].evaluation.effective.tool }}%　指令
        {{ q.items[0].evaluation.effective.instruction }}%</small
      >
      <div class="between">
        <b
          >参考答案　{{ q.case.expected || "未提供" }} ·
          {{
            q.case.probe?.design || q.case.scenario
              ? "AI 逐项判分"
              : q.case.mode === "人工"
                ? "语义核验"
                : q.case.mode
          }}</b
        ><button @click="emit('locate', q.number)">完整分项对照 ↓</button>
      </div>
      <div class="answers">
        <div v-for="(r, i) in q.items" :key="r.id">
          <b
            >{{ models[i].model
            }}{{
              models.filter((m: Row) => m.model === models[i].model).length > 1
                ? " · " + models[i].name
                : ""
            }}</b
          >
          <p>
            {{ r.evaluation.label.replace("待复核", "暂不计分") }}　{{
              r.evaluation.score ?? "—"
            }}
            分
          </p>
          <GradeEvidence :ev="r.evaluation" />
          <pre>{{ r.answer || "无回答" }}</pre>
          <small
            >工具　{{
              r.calls
                .map((c: Row) => c.name + (c.status === "ok" ? "" : " ×"))
                .join(" → ") || "未调用"
            }}</small
          >
          <p
            v-if="
              !r.evaluation.judge &&
              !r.decision &&
              r.evaluation.parts.answer.state === '通过'
            "
          >
            规则核验 · {{ r.evaluation.parts.answer.checks[0]?.reason }}
          </p>
          <p v-if="r.decision">
            <b
              v-if="
                r.decision.passed == null &&
                r.evaluation.parts.answer.state !== '待复核'
              "
              >已按数值规则判定 · 原裁判记录<br /></b
            >{{ r.decision.model || r.decision.source }} · {{ r.decision.reason
            }}<br /><small v-if="r.decision.quote"
              >原文「{{ r.decision.quote }}」</small
            >
          </p>
          <!-- 历史意见始终单独展示，便于追查重判的原因 -->
          <details v-if="r.previous?.length">
            <summary>上一次判分依据</summary>
            <p v-for="v in r.previous">
              {{ v.model || v.source }} ·
              {{ v.passed == null ? "未确认" : v.passed ? "正确" : "错误" }}　{{
                v.reason
              }}
            </p>
          </details>
          <template v-for="part in r.evaluation.parts"
            ><template v-for="c in part.checks"
              ><p
                v-if="
                  !r.evaluation.judge &&
                  (c.state === '未通过' || c.state === '待复核') &&
                  c.reason !== r.decision?.reason
                "
                class="why"
              >
                {{ c.name }} · {{ c.reason }}
              </p></template
            ></template
          >
          <button class="link" @click="show('执行轨迹', { id: r.id })">
            查看轨迹 →
          </button>
        </div>
      </div>
    </details>
    <button v-if="limit < rows.length" @click="limit += 10">
      显示更多题目
    </button>
  </section>
</template>
<style scoped>
/* 长题干收起显示，展开后保留回答原有换行 */
.diff {
  /* 与相邻折叠面板共用圆角和边框层级 */
  margin: 16px 0;
  padding: clamp(12px, 2vw, 20px);
  border: 1px solid #d7e3f5;
  border-radius: 16px;
  background: linear-gradient(#f4f8ff, #fff 140px);
  overflow-wrap: anywhere;
}
.diff > .between {
  gap: 10px;
  flex-wrap: wrap;
}
.diff > .row {
  margin: 12px 0;
}
.diff [aria-pressed="true"] {
  color: #244cce;
  background: #edf2ff;
  border-color: #aec6ff;
}
.diff > details {
  border: 1px solid #e0e9f6;
  background: white;
  border-radius: 12px;
  padding: 0 14px;
  margin-top: 8px;
}
.diff > details > summary {
  display: flex;
  align-items: center;
  gap: 14px;
  cursor: pointer;
  padding: 14px 2px;
  color: #305281;
  flex-wrap: wrap;
}
.diff > details > summary:before {
  content: "›";
  font-size: 19px;
}
.diff > details[open] > summary:before {
  transform: rotate(90deg);
}
summary strong {
  flex: 1;
  min-width: 130px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: #243657;
}
.answers {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 270px), 1fr));
  gap: 12px;
  margin: 14px 0;
}
.answers > div {
  min-width: 0;
  background: #f6f9fe;
  border-radius: 12px;
  padding: 14px;
}
.answers pre {
  white-space: pre-wrap;
  max-height: 190px;
  overflow: auto;
  background: white;
  padding: 10px;
  color: #273d60;
}
.answers details {
  margin: 12px 0;
}
.why {
  color: #9a5009;
}
</style>
