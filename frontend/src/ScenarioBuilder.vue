<script setup lang="ts">
// 从一个场景直接进入对比，也允许只构建数据集。未确认前不发起模型请求。
import { ref, computed, watch } from "vue";
import { Sparkles, ChevronRight, Play, CheckCircle2 } from "lucide-vue-next";
import { api, db, batch, refresh, go, say, type Row } from "./state";
import { examples, slices, allocation } from "./scenarioPlan";
import { sameJudgeModel } from "./judging";
import ChoiceCard from "./ChoiceCard.vue";
import { writers, useWriter, readyWriter as ready } from "./writers";
const emit = defineEmits<{
  close: [];
  saved: [name: string, ids: string[]];
  legacy: [];
}>();
// 相同协议的场景题直接追加，表格题生成独立扩展集，避免混用原有工具权限
const props = defineProps<{ source?: string }>();
const sourceRows = db.cases.filter((c) => c.suite === props.source);
const append =
  !!props.source &&
  sourceRows.length > 0 &&
  sourceRows.every((c) => c.scenario);
const profile = ref("均衡"),
  plan = ref<Row>({}),
  stop = ref(false),
  next = ref(0);
const rules = ref("");
const goal = ref(""),
  suite = ref(""),
  count = ref(10),
  aspects = ref(slices.slice(0, 3).map((x) => x[0]));
// 统一规则仅在整组一致时沿用，不让旧题的局部例外扩散到新题
if (props.source) {
  suite.value = append ? props.source : props.source.slice(0, 43) + " · 扩展";
  goal.value =
    "围绕「" +
    props.source +
    "」延续原题业务目标与交付方式，优先覆盖已有题目较少涉及的判断路径，避免改写旧题。";
  aspects.value = slices.map((x) => x[0]);
  const shared = new Set(
    sourceRows.map((x) =>
      x.prompt.startsWith("适用规则：")
        ? x.prompt.split("\n任务：")[0].slice(5)
        : "",
    ),
  );
  if (shared.size === 1) rules.value = String(Array.from(shared)[0] || "");
}
const available = computed(() =>
  db.agents.filter((a) => a.provider !== "离线"),
);
const { id: generator, selected: writer } = useWriter();
const targets = ref<string[]>([]);
const selected = computed(() =>
  available.value.filter((a) => targets.value.includes(a.id) && ready(a)),
);
const draft = ref<Row[]>([]),
  phase = ref(""),
  notice = ref(""),
  error = ref("");
const kept = computed(() => draft.value.filter((x) => x.keep));
// 只续审缺少审核结果的题目，保留其它题目的编辑和勾选
const unaudited = computed(() => draft.value.filter((x) => x.pendingAudit));
async function resumeAudit() {
  const rows = unaudited.value;
  if (busy.value || !writer.value || !rows.length || savedIds.value.length)
    return;
  if (
    !confirm(
      "仅将 " +
        rows.length +
        " 道未审题目、答案和核验点提交给 " +
        writer.value.model +
        "。不会重新出题，含重试最多 " +
        (Math.ceil(rows.length / 3) + Math.min(2, Math.ceil(rows.length / 3))) +
        " 次请求，可能产生费用。继续吗？",
    )
  )
    return;
  phase.value = "正在继续审题，请保持页面打开…";
  error.value = "";
  try {
    const result = await api("cases/review-drafts", {
      agent: generator.value,
      cases: rows.map(({ prompt, expected, mode, scenario }) => ({
        prompt,
        expected,
        mode,
        scenario,
      })),
    });
    if (result.cases.length !== rows.length)
      throw Error("审核返回数量异常，草稿未改变");
    rows.forEach((row, i) => {
      const reviewed = result.cases[i];
      row.pendingAudit = !!reviewed.pendingAudit;
      row.issue = reviewed.issue;
      row.keep = !reviewed.issue;
    });
    notice.value = result.warning || "续审完成，已勾选本次通过的题目。";
  } catch (e) {
    error.value = String(e);
  } finally {
    phase.value = "";
  }
}
const busy = computed(() => !!phase.value);
const invalid = computed(
  () =>
    !writer.value ||
    goal.value.trim().length < 5 ||
    !Number.isInteger(count.value) ||
    count.value < aspects.value.length ||
    count.value > 200 ||
    !aspects.value.length,
);
const missing = computed(() => !selected.value.length || !db.judge.configured);
const savedIds = ref<string[]>([]);
const name = computed(
  () =>
    suite.value.trim() ||
    goal.value.trim().slice(0, 18).replace(/\s+/g, " ") + " · 场景集",
);
// 计划预览请求只发给本机，不触发模型。忽略滞后的返回。
let generation = 0;
watch(
  [profile, count, aspects],
  async () => {
    const turn = ++generation;
    plan.value = {};
    if (
      !Number.isInteger(count.value) ||
      count.value < aspects.value.length ||
      count.value > 200 ||
      !aspects.value.length
    )
      return;
    try {
      const data = await api("cases/plan", {
        agent: "preview",
        suite: "计划",
        goal: "本地预览组卷情况",
        profile: profile.value,
        source: props.source || "",
        aspects: aspects.value,
        count: count.value,
      });
      if (turn === generation) plan.value = data;
    } catch {
      if (turn === generation) plan.value = {};
    }
  },
  { immediate: true },
);
const overlap = computed(() =>
  selected.value.some((a) => a.model === writer.value?.model),
);
watch(available, () => {
  targets.value = selected.value.map((a) => a.id);
});
function example(x: (typeof examples)[number]) {
  if (
    goal.value &&
    !examples.some((e) => e.goal === goal.value) &&
    !confirm("用示例替换当前要求？")
  )
    return;
  goal.value = x.goal;
  if (!append)
    suite.value =
      x.title +
      " · " +
      new Date().toLocaleTimeString("zh-CN", { hour12: false });
}
function revise() {
  if (confirm("清空草稿并修改要求？")) {
    draft.value = [];
    next.value = 0;
    notice.value = "";
  }
}
function leave(legacy = false) {
  if (
    !savedIds.value.length &&
    (goal.value || rules.value || draft.value.length) &&
    !confirm("放弃未保存的构建内容？")
  )
    return;
  if (legacy) emit("legacy");
  else emit("close");
}
// 一次确认列出出题、答题与裁判各自接收的内容，避免自动流程暗中扩大调用范围
function consent(run: boolean, generate: boolean) {
  const n = generate ? count.value - next.value : kept.value.length;
  const notes: string[] = [];
  if (generate)
    notes.push(
      "将场景要求发给 " +
        writer.value?.name +
        "（" +
        writer.value?.model +
        "），最多 " +
        10 * Math.ceil(n / 10) +
        " 次出题和审题请求（含重试）。业务规则会附到每道题。会发送已生成题目的短摘要。" +
        (props.source
          ? "扩充会发送最多 3 道原题的前 220 字及最多 10 道原题的前 65 字，不含答案。"
          : ""),
    );
  if (run) {
    notes.push(
      "保存数据集并将题面发给 " +
        selected.value.map((a) => a.name + "（" + a.model + "）").join("、") +
        "，共 " +
        n * selected.value.length +
        " 次任务。题目、参考答案及回答将发给 DeepSeek Flash 判分，存疑时可能追加一次复审。",
    );
    if (generate) notes.push("自动流程跳过人工审题，生成的参考答案可能有误。");
    if (overlap.value || sameJudgeModel(selected.value.map((a) => a.model)))
      notes.push("存在同款模型出题或判分，可能有偏差。");
  }
  return (
    !notes.length ||
    confirm(notes.join("\n") + "\n接口可能产生费用。确认继续？")
  );
}
async function execute(run: boolean, generate: boolean) {
  if (busy.value || (generate && invalid.value) || (run && missing.value))
    return;
  error.value = "";
  if (
    !append &&
    !savedIds.value.length &&
    db.cases.some((x) => x.suite === name.value)
  ) {
    error.value = "已有同名数据集，请修改名称再继续。";
    return;
  }
  if (!consent(run, generate)) return;
  const ids = selected.value.map((a) => a.id);
  const snapshot = JSON.stringify(
    selected.value.map((a) => [a.id, a.version, a.model]),
  );
  try {
    if (generate) {
      // 每个分段完成即显示草稿，中途暂停或请求失败不丢弃已经审核的分段
      stop.value = false;
      const warnings: string[] = [];
      let rejected = 0;
      while (next.value < count.value) {
        const start = next.value;
        const end = Math.min(start + 10, count.value);
        phase.value =
          "正在分批出题与审题 · " +
          (start + 1) +
          "–" +
          end +
          " / " +
          count.value;
        const result = await api("cases/scenarios", {
          agent: generator.value,
          goal: goal.value,
          rules: rules.value,
          suite: name.value,
          count: count.value,
          aspects: aspects.value,
          profile: profile.value,
          source: props.source || "",
          chunk: true,
          offset: start,
          previous: draft.value.map(
            (x) => x.prompt.split("\n任务：").pop() ?? x.prompt,
          ),
        });
        draft.value.push(
          ...result.cases.map((x: Row) => ({ ...x, keep: !x.issue })),
        );
        next.value = end;
        suite.value = name.value;
        rejected += result.duplicates || 0;
        if (result.warning)
          warnings.push(
            "第 " + (start + 1) + "–" + end + " 题：" + result.warning,
          );
        notice.value =
          warnings.join("；") ||
          "已审题，累计排除 " +
            rejected +
            " 道相似题。请核对业务规则和参考答案。";
        if (stop.value || result.cases.some((x: Row) => x.pendingAudit)) {
          notice.value += " 已暂停，当前草稿已保留在页面。";
          return;
        }
      }
      if (
        !run ||
        warnings.length ||
        draft.value.length !== count.value ||
        kept.value.length !== count.value
      )
        return;
    }
    if (!kept.value.length) return;
    if (!savedIds.value.length) {
      phase.value = "正在保存数据集…";
      const items: Row[] = kept.value.map((x) => ({
        ...x,
        suite: name.value,
        criteria: { output: x.mode === "JSON" ? "JSON" : "不限" },
      }));
      if (
        new Set(
          items.map((x) => x.prompt.trim().toLowerCase().replace(/\s+/g, "")),
        ).size !== items.length
      )
        throw Error("存在重复题目，请修改后保存");
      savedIds.value = await api("cases/bulk", items);
    }
    await refresh();
    if (!run) {
      emit("saved", name.value, savedIds.value);
      return;
    }
    if (
      snapshot !==
        JSON.stringify(selected.value.map((a) => [a.id, a.version, a.model])) ||
      !db.judge.configured
    )
      throw Error("模型配置已改变，请重新选择并确认");
    phase.value = "正在提交对比评测…";
    const cases = savedIds.value.map((id) => db.cases.find((c) => c.id === id));
    if (cases.some((x) => !x)) throw Error("数据集已改变，请返回重新选题");
    const group = await api("batch", {
      agents: ids,
      cases,
      custom_dataset: true,
      scoring: "adaptive",
      judge_id: db.judge.id,
      name: name.value + " · 场景对比",
    });
    // 提交后同步新建的运行记录再跳转，否则结果页会把新批次当作不存在
    await refresh();
    emit("saved", name.value, savedIds.value);
    go(6);
    batch.value = group;
    say("已启动对比，完成后自动判分");
  } catch (e) {
    error.value =
      (savedIds.value.length ? "题目已保存，无需重复生成。" : "") +
      String(e).replace(/^Error: /, "");
  } finally {
    phase.value = "";
  }
}
</script>
<template>
  <section class="builder">
    <div class="between">
      <h2>{{ source ? "智能扩充" : "智能体出题" }}</h2>
      <div class="row">
        <button class="link" :disabled="busy" @click="leave(true)">
          自由出题</button
        ><button :disabled="busy" @click="leave()">返回</button>
      </div>
    </div>
    <article>
      <div class="source-note" v-if="source">
        <b>{{ source }} · 已有 {{ sourceRows.length }} 题</b
        ><span
          >{{
            append
              ? "保存时追加到原组，保留旧题和历史成绩。"
              : "参考表格样本另建场景集，保留原表格。"
          }}
          本次对比仅使用新题。</span
        >
      </div>
      <h3><i>1</i>你想比较什么？</h3>
      <fieldset :disabled="busy || !!draft.length">
        <div class="row examples">
          <small>试用示例</small
          ><button v-for="x in examples" @click="example(x)">
            {{ x.title }}
          </button>
        </div>
        <textarea
          aria-label="场景要求"
          v-model.trim="goal"
          maxlength="2000"
          placeholder="描述业务场景、判断规则、容易出错的地方，以及希望的输出格式。请使用脱敏材料。"
        ></textarea>
        <label class="rules"
          >统一业务规则（可选，原文附到每道题）<textarea
            maxlength="800"
            v-model.trim="rules"
            placeholder="例如，签收第 1–7 天可退，第 8 天起不可退。缺少日期须追问。"
          />
        </label>
        <div class="fields">
          <label
            >数据集名称<input
              :disabled="append"
              v-model.trim="suite"
              maxlength="50"
              placeholder="留空根据场景命名"
          /></label>
          <label
            >出题模型<select v-model="generator" aria-label="出题模型">
              <option value="" disabled>请选择可用模型</option>
              <option v-for="a in writers" :value="a.id" :disabled="!ready(a)">
                {{ a.name }} · {{ a.model }}{{ ready(a) ? "" : " · 待配置" }}
              </option>
            </select></label
          >
          <label
            >{{ source ? "新增题量" : "总题量"
            }}<input type="number" min="1" max="200" v-model.number="count"
          /></label>
        </div>
        <p v-if="!writer">
          请在智能体配置中设置出题密钥，或在上方选择其他可用模型。<button
            type="button"
            class="link"
            @click="go(1)"
          >
            去配置 →
          </button>
        </p>
        <!-- 档位和切片均在发起模型请求之前确定 -->
        <div class="planner">
          <div class="row">
            <b>难度组合</b>
            <button
              v-for="(p, i) in ['入门', '均衡', '高难']"
              :key="p"
              type="button"
              :aria-pressed="profile === p"
              @click="profile = p"
            >
              {{ ["基础为主", "均衡覆盖", "挑战为主"][i] }}
            </button>
          </div>
          <div class="row" v-if="plan.levels">
            <small v-for="level in ['基础', '进阶', '挑战']" :key="level"
              >{{ level }} {{ plan.levels[level] || 0 }} 题</small
            >
          </div>
        </div>
        <h4>
          选择测试重点
          <small
            >{{
              source ? "优先补齐原组薄弱场景" : "均分场景，自动分配解题角度"
            }}
            · 每批最多 10 题，自动审题</small
          >
        </h4>
        <div class="tiles">
          <ChoiceCard
            v-for="[a, desc] in slices"
            soft
            icon="chart"
            :heading="a"
            :detail="
              desc +
              (aspects.includes(a) && count > 0
                ? ' · ' +
                  (plan.aspects?.[a] ??
                    allocation(aspects, count, aspects.indexOf(a))) +
                  ' 题'
                : '')
            "
            :selected="aspects.includes(a)"
            ><input type="checkbox" v-model="aspects" :value="a"
          /></ChoiceCard>
        </div>
      </fieldset>
      <small v-if="invalid"
        >请输入至少 5 个字的要求，选择出题模型和测试重点，题量为
        {{ Math.max(aspects.length, 1) }}–200 题。</small
      >
    </article>
    <article>
      <div class="between">
        <h3>
          <i>2</i>选择参评模型 <small>已选 {{ selected.length }} / 3</small>
        </h3>
        <button class="link" :disabled="busy" @click="go(1)">
          智能体配置 →
        </button>
      </div>
      <div class="tiles">
        <ChoiceCard
          v-for="a in available"
          icon="model"
          :heading="a.name"
          :detail="a.model + (ready(a) ? '' : ' · 待配密钥')"
          :selected="targets.includes(a.id)"
          ><input
            type="checkbox"
            v-model="targets"
            :value="a.id"
            :disabled="
              busy ||
              !ready(a) ||
              (selected.length >= 3 && !targets.includes(a.id))
            "
        /></ChoiceCard>
      </div>
      <p>
        统一提示词和预算，依据题面作答，关闭真实工具。裁判模型 · DeepSeek Flash
        {{ db.judge.configured ? "" : "（待配密钥）" }}
      </p>
      <small v-if="overlap"
        >出题模型也参与答题，建议另选模型出题，降低偏差。</small
      >
    </article>
    <article v-if="draft.length">
      <div class="between">
        <h3>
          <i>3</i>核对题目 · 已生成 {{ draft.length }} / {{ count }} 题 · 已选
          {{ kept.length }} 题
        </h3>
        <button v-if="!savedIds.length" :disabled="busy" @click="revise()">
          修改要求
        </button>
      </div>
      <p>{{ notice }}</p>
      <div class="row" v-if="unaudited.length && !savedIds.length">
        <button
          class="primary"
          :disabled="busy || !writer"
          @click="resumeAudit"
        >
          继续审题（{{ unaudited.length }}）
        </button>
        <small>仅审已有草稿，不重新出题。未审题目不会自动加入评测。</small>
      </div>
      <fieldset :disabled="busy || !!savedIds.length">
        <label
          >数据集名称<input
            aria-label="修改草稿名称"
            :disabled="append"
            v-model.trim="suite"
            maxlength="50"
        /></label>
        <div class="question" v-for="(d, i) in draft" :key="i">
          <input
            type="checkbox"
            v-model="d.keep"
            :aria-label="'保留第' + (i + 1) + '题'"
          />
          <details>
            <summary>
              <b v-if="d.issue" class="danger">{{
                d.pendingAudit ? "未审题" : "需核对"
              }}</b>
              {{ i + 1 }} · {{ d.scenario.aspect }} ·
              {{ d.scenario.difficulty }} · {{ d.scenario.focus }}　{{
                d.prompt.slice(0, 55)
              }}
              <ChevronRight />
            </summary>
            <p v-if="d.issue" class="danger">
              {{ d.issue }}。{{
                d.pendingAudit
                  ? "点击上方“继续审题”即可，不用先修改内容。"
                  : "修正后请手动勾选。"
              }}
            </p>
            <label>题面<textarea v-model="d.prompt" maxlength="2010" /></label>
            <label
              >参考答案<textarea v-model="d.expected" maxlength="1000" />
            </label>
            <label
              >核验方式<select v-model="d.mode">
                <option value="人工">语义核验</option>
                <option>JSON</option>
                <option>数值</option>
                <option>完全匹配</option>
              </select></label
            >
            <label
              >必答要点（须有题面依据）<input
                v-model="d.scenario.keypoint"
                maxlength="200"
            /></label>
            <label
              >交付要求<input v-model="d.scenario.requirement" maxlength="200"
            /></label>
            <!-- 补充信息不作为新的扣分项 -->
            <label
              >可选补充（未提及不扣分）<input
                v-model="d.scenario.optional"
                maxlength="160"
                placeholder="例如其他情形的收费标准"
            /></label>
          </details>
        </div>
      </fieldset>
    </article>
    <div class="foot">
      <div>
        <b>{{
          phase ||
          ((draft.length ? kept.length : count) || 0) +
            " 题 × " +
            selected.length +
            " 个模型"
        }}</b><small>{{
          error ||
          (!db.scenarioBuilder
            ? "请重启服务启用智能构建"
            : missing
              ? "可先生成草稿。自动对比需要参评模型和裁判密钥。"
              : "自动去重、补齐缺项，完成后进入分项对比。")
        }}</small>
      </div>
      <div class="row">
        <button
          v-if="busy && phase.startsWith('正在分批')"
          :disabled="stop"
          @click="stop = true"
        >
          {{ stop ? "本批完成后暂停" : "暂停出题" }}
        </button>
        <button
          v-if="draft.length && next < count && !busy && !savedIds.length"
          @click="execute(false, true)"
        >
          继续出题
        </button>
        <button
          v-if="!draft.length"
          @click="execute(false, true)"
          :disabled="busy || invalid || !db.scenarioBuilder"
        >
          <Sparkles />生成草稿
        </button>
        <button
          v-else
          @click="execute(false, false)"
          :disabled="busy || !kept.length"
        >
          <CheckCircle2 />{{
            savedIds.length ? "查看已保存题目" : "仅保存数据集"
          }}
        </button>
        <button
          class="primary"
          :disabled="
            busy ||
            missing ||
            !db.scenarioBuilder ||
            (!draft.length ? invalid : !kept.length)
          "
          @click="execute(true, !draft.length)"
        >
          <Play />{{ draft.length ? "开始对比" : "生成并自动对比" }}
        </button>
      </div>
    </div>
  </section>
</template>
<style scoped>
/* 让来源和题量计划紧邻编辑区，按钮选态在窄屏仍可辨认 */
.planner,
.source-note {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-radius: 14px;
  background: linear-gradient(110deg, #edf3ff, #eefaf8);
  margin: 14px 0;
}
.planner button {
  background: transparent;
  border-color: transparent;
  color: #345176;
}
.planner button[aria-pressed="true"] {
  background: #183658;
  color: white;
  box-shadow: 0 3px 7px #253d6d26;
}
.source-note {
  color: white;
  background: linear-gradient(110deg, #192c50, #165969);
}
.source-note span {
  font-size: 13px;
}
/* 按任务拆分视觉层级，窄屏保留完整字段和确认区域 */
.builder {
  display: grid;
  gap: 14px;
}
.builder article {
  margin: 0;
}
h3,
.foot,
.question,
summary {
  display: flex;
  align-items: center;
  gap: 10px;
}
.danger {
  color: #a44819;
}
.rules textarea {
  height: 58px;
}
.foot button:not(.primary) {
  color: #244780;
}
.builder h3 i {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  font: 600 13px Arial;
  background: #eaf1ff;
  color: #355ace;
  padding: 6px 9px;
  border-radius: 8px;
}
fieldset {
  min-width: 0;
  border: none;
  margin: 0;
  padding: 0;
}
.fields {
  display: grid;
  grid-template-columns: 1fr 1fr 112px;
  gap: 12px;
}
label {
  display: grid;
  gap: 6px;
  font-size: 13px;
  min-width: 0;
}
.tiles {
  display: grid;
  gap: 10px;
  grid-template-columns: repeat(auto-fit, minmax(min(190px, 100%), 1fr));
  margin: 14px 0;
}
.examples {
  margin: 15px 0 10px;
}
.examples button {
  padding: 6px 12px;
  border-radius: 20px;
  background: #f5f8ff;
  color: #3458a2;
}
textarea {
  height: 90px;
  margin-bottom: 12px;
  resize: vertical;
  width: 100%;
  line-height: 1.7;
}
.foot {
  padding: 16px 19px;
  background: #162f52;
  color: white;
  justify-content: space-between;
  flex-wrap: wrap;
  border-radius: 14px;
}
.foot small {
  display: block;
  margin-top: 5px;
  color: #c5dfef;
}
p {
  font-size: 13px;
  margin: 6px 0;
}
.question {
  align-items: flex-start;
  border-top: 1px solid #e5ebf5;
  padding: 14px 0;
}
.question details {
  flex: 1;
  min-width: 0;
}
.question label {
  margin-top: 12px;
}
summary {
  cursor: pointer;
  font-size: 14px;
  color: #24548f;
  overflow-wrap: anywhere;
}
summary svg {
  margin-left: auto;
}
@media (max-width: 800px) {
  .fields {
    grid-template-columns: 1fr;
  }
  .tiles {
    grid-template-columns: 1fr 1fr;
  }
}
@media (max-width: 490px) {
  .tiles {
    grid-template-columns: 1fr;
  }
}
</style>
