<script setup lang="ts">
// 分类用按钮，单选和多选保留原生输入框，保证键盘与整卡点击行为一致
import {
  Radar,
  ChartNoAxesCombined,
  Database,
  Workflow,
  Cpu,
  Bot,
  ScanLine,
  Check,
} from "lucide-vue-next";
const icons = {
  radar: Radar,
  chart: ChartNoAxesCombined,
  data: Database,
  flow: Workflow,
  model: Cpu,
  agent: Bot,
  judge: ScanLine,
};
defineProps<{
  icon: keyof typeof icons;
  heading: string;
  detail: string;
  selected: boolean;
  button?: boolean;
  soft?: boolean;
}>();
</script>
<template>
  <component
    :is="button ? 'button' : 'label'"
    :type="button ? 'button' : undefined"
    class="choice"
    :class="[icon, { selected, soft }]"
    :aria-pressed="button ? selected : undefined"
  >
    <!-- 把工作台的观测雷达、趋势线和节点图缩小为右侧装饰 -->
    <svg
      class="art"
      viewBox="0 0 120 84"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
    >
      <g v-if="icon === 'chart'">
        <path
          d="M2 65L32 44 51 53 81 22 115 11M2 79L32 58 51 67 81 36 115 25"
          stroke-width="1.6"
        />
        <path
          v-for="i in 5"
          :d="'M' + i * 20 + ' 85v-' + i * 11"
          stroke-width="10"
          opacity=".4"
        />
      </g>
      <g v-else-if="icon === 'data'">
        <path
          v-for="i in 4"
          :transform="'translate(0 ' + (i * 13 - 17) + ')'"
          d="M14 25 68 3 122 25 68 47Z"
          fill="currentColor"
          fill-opacity=".13"
        />
      </g>
      <g v-else-if="icon === 'flow' || icon === 'agent'">
        <path
          d="M8 62 36 26 70 56 105 13 M36 26 105 13 116 72 70 56 8 62 M70 56 63 89"
        />
        <circle
          v-for="p in [
            [8, 62],
            [36, 26],
            [70, 56],
            [105, 13],
            [116, 72],
          ]"
          :cx="p[0]"
          :cy="p[1]"
          r="4"
          fill="currentColor"
        />
      </g>
      <g v-else>
        <circle v-for="r in [14, 27, 40, 53]" cx="72" cy="46" :r="r" />
        <path d="M9 46H122M72 -10V102M23 95 118 0" />
        <path
          d="M72 46 110 8A53 53 0 0 1 125 46Z"
          fill="currentColor"
          fill-opacity=".24"
        />
        <circle cx="72" cy="46" r="3" fill="currentColor" />
      </g>
    </svg>
    <span v-if="!soft" class="glyph"
      ><component :is="icons[icon]" aria-hidden="true"
    /></span>
    <span class="copy"
      ><strong>{{ heading }}</strong
      ><small>{{ detail }}</small></span
    >
    <slot />
    <span v-if="!button" class="mark" aria-hidden="true"
      ><Check v-if="selected"
    /></span>
  </component>
</template>
<style scoped>
/* 未选项采用低饱和背景，选中时切换为与工作台一致的深色 */
.choice {
  --tone: #126f79;
  --wash: #eefaf9;
  position: relative;
  isolation: isolate;
  overflow: hidden;
  display: flex;
  justify-content: flex-start;
  align-items: center;
  text-align: left;
  white-space: normal;
  gap: 11px;
  min-width: 0;
  min-height: 72px;
  border: 1px solid #dae4f0;
  border-radius: 13px;
  padding: 12px 14px;
  background: linear-gradient(110deg, #fff 34%, var(--wash));
  color: #162e50;
  cursor: pointer;
  transition:
    box-shadow 0.18s,
    border-color 0.18s,
    background-color 0.18s;
}
.chart,
.model {
  --tone: #365ed5;
  --wash: #eff4ff;
}
.data,
.judge {
  --tone: #7951bc;
  --wash: #f7f3ff;
}
.flow,
.agent {
  --tone: #087b83;
  --wash: #eefafa;
}
.choice:hover {
  border-color: var(--tone);
  box-shadow: 0 4px 13px #1532570e;
}
.choice:focus-visible,
.choice:has(:focus-visible) {
  outline: 3px solid #6c98fa;
  outline-offset: 2px;
}
.glyph {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  flex: none;
  border-radius: 10px;
  background: var(--wash);
  color: var(--tone);
}
.glyph svg {
  width: 19px;
  height: 19px;
}
.copy {
  display: grid;
  gap: 4px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.copy strong {
  font-size: 14px;
  line-height: 1.38;
  font-weight: 650;
}
.copy small {
  font-size: 12px;
  color: #526987;
  line-height: 1.4;
  font-weight: 400;
}
.art {
  position: absolute;
  z-index: -1;
  right: -16px;
  top: 50%;
  transform: translateY(-50%);
  height: 92px;
  width: 130px;
  color: var(--tone);
  opacity: 0.14;
  pointer-events: none;
}
.choice.selected {
  color: white;
  background: linear-gradient(116deg, #102544, #164659);
  border-color: transparent;
  box-shadow: 0 4px 10px #12315119;
}
.selected small {
  color: #c3e3ef;
}
.selected .glyph {
  background: #79f4e11f;
  color: #66eed8;
}
.selected .art {
  color: #75ecd9;
  opacity: 0.28;
}
label.choice .art {
  right: -33px;
  opacity: 0.09;
}
label.choice.selected .art {
  opacity: 0.16;
}
.choice:has(:disabled),
.choice:disabled {
  cursor: not-allowed;
  box-shadow: none;
  border-color: #e2e7ef;
}
.choice:not(.selected):has(:disabled) {
  background: #f6f8fb;
  color: #69778d;
}
.choice:has(:disabled) .glyph {
  color: #8190a8;
  background: #eaf0f6;
}
.choice:has(:disabled) .art {
  display: none;
}
.choice :slotted(input) {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  cursor: inherit;
}
.mark {
  display: grid;
  place-items: center;
  margin-left: auto;
  border-radius: 5px;
  border: 1px solid #adbed7;
  background: white;
  width: 17px;
  height: 17px;
  flex: none;
  pointer-events: none;
}
.choice:has([type="radio"]) .mark {
  border-radius: 50%;
}
.selected .mark {
  background: #69edd4;
  color: #103547;
  border-color: transparent;
}
.mark svg {
  width: 13px;
  height: 13px;
  stroke-width: 3;
}
@media (max-width: 650px) {
  .choice {
    gap: 8px;
    padding: 10px;
    min-height: 64px;
  }
  .glyph {
    width: 28px;
    height: 28px;
  }
  .copy strong {
    font-size: 13px;
  }
  .art {
    right: -47px;
  }
}

/* 能力和任务通常会同时勾选多项，使用浅色背景降低整排的视觉重量 */
.choice.soft {
  align-items: flex-start;
  gap: 7px;
  padding: 13px;
}
.soft .art {
  opacity: 0.045;
}
.choice.soft.selected {
  color: #154c78;
  background: linear-gradient(115deg, #ebf4ff, #f0fbfa);
  border-color: #87b8cf;
  box-shadow: none;
}
.soft.selected .art {
  color: #2a8790;
  opacity: 0.07;
}
.soft.selected small {
  color: #405f79;
}
.soft.selected .mark {
  background: #117b80;
  color: white;
}
.soft .mark {
  margin-top: 1px;
}
label.choice.model {
  /* 五列展示时给模型来源和配置状态多留一点宽度 */
  padding-inline: 10px;
  gap: 6px;
}
label.choice.model .glyph {
  width: 30px;
  height: 30px;
}
</style>
