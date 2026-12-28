<script setup lang="ts">
import { approveJudge } from "./judging";
import CriteriaFields from "./CriteriaFields.vue";
// 表单保留草稿，关闭时销毁。轨迹订阅跟随弹窗生命周期
import { onMounted, onUnmounted, ref, computed } from "vue";
// 轨迹窗口与评测报告共用五档评分证据
import GradeEvidence from "./GradeEvidence.vue";
import DimensionEvidence from "./DimensionEvidence.vue";
import TraceCards from "./TraceCards.vue";
import ReportText from "./ReportText.vue";
import ProviderFields from "./ProviderFields.vue";
import ToolBuilder from "./ToolBuilder.vue";
import { X, Download, Copy } from "lucide-vue-next";
import {
  db,
  modal,
  focus,
  api,
  write,
  refresh,
  go,
  show,
  batch,
  say,
  download,
  busy,
  type Row,
} from "./state";
const f = ref<Row>({
  prompt: "",
  tool: "",
  mode: "完全匹配",
  expected: "",
  suite: "自定义",
  tolerance: 0.001,
  ...focus.value,
});
const title = modal.value;
// 重跑默认选回原智能体，用户仍可改选其他版本对应的智能体
const selected = ref(
    db.agents.find((a) => a.id === f.value.original)?.id || db.agents[0]?.id,
  ),
  agent = computed(() => db.agents.find((a) => a.id === selected.value));
const text = ref(f.value.sample || ""),
  result = ref(""),
  history = ref<Row[]>([]),
  saving = ref(false),
  loaded = ref(false);
let stream: EventSource | undefined;
const close = () => (modal.value = "");
async function reload() {
  f.value = await api("run/" + f.value.id);
  loaded.value = true;
}
async function review(data: Row) {
  await write("inspect/" + f.value.id, data, "已更新评估");
  await reload();
}
onMounted(async () => {
  if (title === "版本记录")
    history.value = (await api("history/" + f.value.id)).sort(
      (a: Row, b: Row) => b.version - a.version,
    );
  if (title === "执行轨迹") {
    await reload();
    if (busy(f.value)) {
      stream = new EventSource("/api/live/" + f.value.id);
      stream.onmessage = (e) => {
        f.value = JSON.parse(e.data);
        if (!busy(f.value)) {
          stream?.close();
          refresh();
        }
      };
    }
  }
});
onUnmounted(() => stream?.close());
async function submit() {
  if (saving.value) return;
  saving.value = true;
  try {
    switch (title) {
      case "编辑智能体":
      case "创建智能体":
        await write(
          "agents" + (f.value.id ? "?key=" + f.value.id : ""),
          f.value,
        );
        break;
      case "新建任务":
        if (
          !["离线", "Ollama"].includes(agent.value?.provider) &&
          !confirm("确认向所选模型发送任务及工具结果？可能产生调用费用。")
        )
          return;
        // 单任务也只在确认后发送云端，未配置时可先执行留档
        if (db.judge.configured && !approveJudge([agent.value?.model || ""]))
          return;
        const group = await write(
          "batch",
          {
            judge_id: db.judge.configured ? db.judge.id : "",
            agents: [selected.value],
            cases: [f.value],
            name: f.value.batchName,
          },
          "已提交任务",
        );
        go(4);
        batch.value = group;
        return;
      case "工具测试":
        const r = await api("tools/" + f.value.id, { value: text.value });
        result.value = r.status + " · " + r.value;
        return;
      case "添加工具":
        await write("custom-tools", f.value, "工具已添加，请为智能体授权");
        break;
      case "检测规则":
        await write("rules", f.value);
        break;
      case "导入轨迹":
        let data;
        try {
          data = JSON.parse(text.value);
        } catch {
          data = text.value
            .trim()
            .split(/\r?\n/)
            .map((s) => JSON.parse(s));
        }
        await write(
          "import",
          Array.isArray(data) ? data : [data],
          "已导入轨迹",
        );
        go(4);
        return;
    }
    close();
  } finally {
    saving.value = false;
  }
}
async function read(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0];
  if (file && file.size <= 2900000) text.value = await file.text();
  else say("文件请控制在 2.9 MB 内");
}
// 用固定文件名保存文本，绝不将模型提供的内容插入网页执行
function report() {
  const url = URL.createObjectURL(
    new Blob([f.value.report], { type: "text/markdown;charset=utf-8" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = f.value.id + ".md";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
function copy() {
  navigator.clipboard
    .writeText(JSON.stringify(f.value, null, 2))
    .then(() => say("已复制"));
}
// 浏览器会把从表单拖到外面的点击归给共同父级。只允许从遮罩开始的点击关闭弹窗。
let outside = false;
function begin(e: PointerEvent) {
  outside = e.isPrimary && e.button === 0 && e.target === e.currentTarget;
}
function cancelClick() {
  outside = false;
}
function dismiss(e: MouseEvent) {
  if (outside && e.target === e.currentTarget) close();
  outside = false;
}
</script>
<template>
  <div
    class="shade"
    @pointerdown.capture="begin"
    @pointercancel="cancelClick"
    @click="dismiss"
  >
    <form
      @submit.prevent="submit"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
      @keydown.esc="close"
      :class="{ wide: title === '执行轨迹' }"
    >
      <div class="between">
        <h3>{{ title }}</h3>
        <button type="button" @click="close" class="plain" title="关闭">
          <X />
        </button>
      </div>
      <section v-if="title === '执行轨迹' && loaded">
        <h2>{{ f.prompt }}</h2>
        <p>
          {{ f.date.slice(0, 19).replace("T", " ") }}　{{ f.agent.name }} v{{
            f.agent.version
          }}
          · {{ f.source }} · {{ f.status }} ·
          {{ f.external ? "耗时未采集" : f.ms + " ms" }} ·
          {{ f.tokens ?? "—" }} Token
        </p>
        <p v-if="busy(f)" class="traceinfo" aria-live="polite">
          {{ f.active || f.status }} · 已记录 {{ f.events.length }} 个步骤
        </p>
        <button type="button" class="primary" v-if="f.report" @click="report">
          <Download />下载分析报告
        </button>
        <div class="traceinfo">
          <div class="between">
            <strong>{{ f.agent.model }}</strong><span
              class="badge"
              :class="{ good: f.passed === true, bad: f.passed === false }"
              >{{
                busy(f)
                  ? "处理中"
                  : f.manual != null
                    ? f.manual
                      ? "人工通过"
                      : "人工未通过"
                    : f.evaluation?.label ||
                      (f.passed == null
                        ? "待判定"
                        : f.passed
                          ? "验收通过"
                          : "验收未通过")
              }}</span
            >
          </div>
          <p v-if="f.case.expected">
            预期（{{ f.case.mode }}）　{{ f.case.expected }}
          </p>
          <details v-if="f.answer?.length > 160">
            <summary>查看完整回答 · {{ f.answer.length }} 字</summary>
            <ReportText :value="f.answer" />
          </details>
          <p v-else>
            实际回答　{{ f.answer || (busy(f) ? "等待返回…" : "无回答") }}
          </p>
          <p>
            工具成功
            {{
              f.events.filter((e) => e.type === "工具" && e.status === "ok")
                .length
            }}
            / {{ f.events.filter((e) => e.type === "工具").length }} 次
            <template v-if="f.case.tool"
              >　预期首工具　{{ f.case.tool }}</template
            >
          </p>
          <small v-if="busy(f) && f.source === 'Ollama'"
            >首次加载模型可能需要约半分钟。关闭窗口后任务仍会继续。</small
          >
        </div>
        <p v-for="a in f.alerts" class="warning">
          {{ a.name }} · 观测值 {{ a.value }}，触发阈值 {{ a.limit }}
        </p>
        <template v-if="f.evaluation">
          <h3>
            分项评测 · {{ f.evaluation.label }} ·
            {{ f.evaluation.score ?? "—" }} 分
          </h3>
          <p v-if="f.preview">历史记录预览，保留原验收结论</p>
          <p v-if="f.manual != null">人工裁决单独记录，不改变各项机器判断。</p>
          <GradeEvidence :ev="f.evaluation" /><DimensionEvidence
            :ev="f.evaluation"
        /></template>
        <TraceCards :run="f" />
        <details>
          <summary>配置快照、验收依据和历史复核</summary>
          <pre>{{
            JSON.stringify(
              {
                agent: f.agent,
                case: f.case,
                rules: f.rules,
                reviews: f.reviews,
              },
              null,
              2,
            )
          }}</pre>
        </details>
        <div class="row pad">
          <button
            type="button"
            v-if="busy(f)"
            @click="write('cancel/' + f.id, {}, '已请求取消')"
          >
            {{ f.external ? "结束观察" : "取消任务" }}
          </button>
          <template v-else
            ><button type="button" @click="review({})">按当前规则重算</button
            ><button
              type="button"
              v-if="!f.external && !f.managed && f.source !== '资料任务'"
              @click="show('新建任务', { ...f.case, original: f.agent.id })"
            >
              重新运行
            </button></template
          >
          <button type="button" @click="copy"><Copy />复制</button
          ><button type="button" @click="download('json', [f])">
            <Download />JSON
          </button>
        </div>
      </section>
      <template v-if="['编辑智能体', '创建智能体'].includes(title)">
        <label>名称<input required maxlength="60" v-model="f.name" /></label>
        <ProviderFields :f="f" />
        <!-- 保留原配置，默认只展示常用项。提示词和预算与标准化评测隔离 -->
        <details
          class="advanced"
          :open="
            f.steps !== 10 ||
            f.timeout !== 90 ||
            f.budget !== 10000 ||
            f.system !== '按任务要求调用工具，仅输出最终结果。'
          "
        >
          <summary>高级设置 · 提示词与执行限制</summary>
          <p>
            每题独立计算，包含这一题的多轮请求。内置能力题和智能构建场景题使用统一配置。
          </p>
          <label v-if="f.provider !== '离线'"
            >系统提示词<textarea maxlength="10000" v-model="f.system" />
          </label>
          <small v-if="f.provider !== '离线'"
            >控制回答风格、格式和工具选择。通常保留默认值，具体任务写在题目里。</small
          >
          <div class="grid">
            <label
              >工具调用上限<input
                required
                type="number"
                min="1"
                max="50"
                v-model.number="f.steps" /></label
            ><label
              >超时（秒）<input
                required
                type="number"
                min="1"
                max="600"
                v-model.number="f.timeout" /></label
            ><label
              >Token 预算<input
                max="1000000"
                required
                type="number"
                min="1"
                v-model.number="f.budget"
            /></label>
          </div>
          <small
            >建议从 10 次工具调用、90 秒、10,000 Token
            开始。超时、超出工具次数或累计用量超预算时，本题停止并标记失败。Token
            按接口返回后统计，不能严格限制费用。</small
          >
        </details>
        <details class="advanced">
          <summary>授权工具 · 已选 {{ f.tools.length }} 项</summary>
          <div class="grid">
            <label v-for="t in db.tools"
              ><input type="checkbox" :value="t.id" v-model="f.tools" />{{
                t.title
              }}</label
            >
          </div>
        </details></template
      >
      <template v-if="title === '新建任务'">
        <small>{{
          db.judge.configured
            ? "裁判模型 · DeepSeek Flash"
            : "未配置裁判密钥，本次仅执行。配置后可在评测结果中复评。"
        }}</small>
        <label
          >智能体<select v-model="selected">
            <option v-for="a in db.agents" :value="a.id">
              {{ a.name }} · {{ a.provider }} / {{ a.model }}
            </option>
          </select></label
        >
        <label
          >批次名称<input
            v-model.trim="f.batchName"
            maxlength="80"
            placeholder="留空按智能体和时间命名"
        /></label>
        <p v-if="agent?.provider === '离线'">
          离线指令格式为工具 ID、空格和输入内容。选择工具可填入示例。
        </p>
        <p v-else-if="agent?.provider === 'Ollama'">
          本机推理 · 可直接输入自然语言，例如“请用工具求 4、7、10
          的平均值，只回答数字”。
        </p>
        <label
          >预期首工具<select
            v-model="f.tool"
            @change="
              if (!f.prompt || agent?.provider === '离线')
                f.prompt = f.tool
                  ? f.tool + ' ' + db.tools.find((t) => t.id === f.tool)?.sample
                  : '';
            "
          >
            <option value="">不指定</option>
            <option v-for="t in db.tools" :value="t.id">
              {{ t.title }} · {{ t.id }}
            </option>
          </select></label
        >
        <label
          >任务指令<textarea
            required
            v-model="f.prompt"
            placeholder="calculate 125*36+180"
          />
        </label>
        <label
          >验收方式<select v-model="f.mode">
            <option
              v-for="s in ['完全匹配', '数值', '包含', 'JSON', '序列', '人工']"
              :value="s"
            >
              {{ s === "人工" ? "语义核验" : s }}
            </option>
          </select></label
        >
        <label v-if="f.mode === '数值'"
          >允许误差<input
            type="number"
            min="0"
            step="any"
            v-model.number="f.tolerance"
        /></label>
        <label v-if="f.mode !== '人工'"
          >预期结果<input
            v-model="f.expected"
            :placeholder="
              f.mode === '序列' ? '英文逗号分隔工具 ID' : '可选，留空则待判定'
            " /></label
        ><CriteriaFields :f="f" />
      </template>
      <template v-if="title === '版本记录'"
        ><details v-for="v in history">
          <summary>
            V{{ v.version }} · {{ v.name }} · {{ v.date.slice(0, 10) }}
          </summary>
          <pre>{{ v }}</pre>
        </details></template
      >
      <template v-if="title === '工具测试'"
        ><h2>{{ f.title }}</h2>
        <p>{{ f.hint }}</p>
        <textarea required v-model="text" />
        <pre v-if="result">{{ result }}</pre>
      </template>
      <ToolBuilder v-if="title === '添加工具'" :f="f" />
      <template v-if="title === '检测规则'"
        ><p>
          达到阈值时触发，0 表示关闭告警。耗时按毫秒，用量按
          Token，其余按次数。授权拦截始终生效。
        </p>
        <div class="grid">
          <label v-for="(_, k) in f"
            >{{ k }}<input type="number" min="0" required v-model.number="f[k]"
          /></label></div
      ></template>
      <template v-if="title === '导入轨迹'"
        ><p>
          支持 JSON 对象、数组及 JSONL。仅作为数据导入，示例见 examples 文件夹。
        </p>
        <input type="file" accept=".json,.jsonl" @change="read" /><textarea
          v-model="text"
          required
          placeholder="或粘贴轨迹内容"
        />
      </template>
      <div
        v-if="!['版本记录', '执行轨迹'].includes(title)"
        class="row pager pad"
      >
        <button type="button" @click="close">取消</button
        ><button class="primary" :disabled="saving">
          {{
            title === "工具测试"
              ? "运行工具"
              : title === "新建任务"
                ? "提交任务"
                : "保存"
          }}
        </button>
      </div>
    </form>
  </div>
</template>

<style scoped>
/* 折叠配置区，避免模型连接信息被工具列表挤出视野 */
.advanced {
  padding: 13px 15px;
  background: #f5f8ff;
  border: 1px solid #dfe8f7;
  border-radius: 11px;
  margin: 12px 0;
}
.advanced summary {
  cursor: pointer;
  color: #244780;
  font-size: 14px;
  font-weight: 600;
}
.advanced small,
.advanced p {
  line-height: 1.6;
  font-size: 13px;
}
.advanced .grid {
  grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
  gap: 10px;
  margin-bottom: 4px;
}
</style>
