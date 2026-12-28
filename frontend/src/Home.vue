<script setup lang="ts">
// 首页只展示两个核心操作和用户自己的最近批次，不发起采集或模型调用
import {
  Activity,
  ChartNoAxesCombined,
  ArrowRight,
  History,
  Database,
} from "lucide-vue-next";
// 工作台卡片和快捷按钮跟随侧栏的页面名称。
import { pages } from "./navigation";
import { go } from "./state";
// 首页和结果页共用最近批次
import Results from "./Results.vue";
</script>
<template>
  <section class="home">
    <h1>智能体观测与评测</h1>
    <p>追踪智能体的每一步操作，用同一组任务比较不同模型的表现。</p>
    <div class="journeys">
      <article class="observe">
        <svg class="art" viewBox="0 0 200 150" aria-hidden="true">
          <g fill="none" stroke="currentColor">
            <circle
              v-for="r in [24, 45, 67, 88]"
              cx="112"
              cy="76"
              :r="r"
              opacity=".24"
            />
            <path d="M10 76H210M112 -15V168M52 137 174 14" opacity=".22" />
            <path
              d="M112 76L174 14A88 88 0 0 1 200 76Z"
              fill="currentColor"
              opacity=".16"
            />
            <path d="M112 76L174 14" stroke-width="2" />
          </g>
          <g fill="currentColor">
            <circle cx="112" cy="76" r="5" />
            <circle cx="145" cy="43" r="4" />
            <circle cx="57" cy="112" r="3" />
            <circle cx="132" cy="96" r="3" />
          </g>
        </svg>
        <Activity class="symbol" />
        <h2>{{ pages[11][0] }}</h2>
        <p>连接 Codex、DSH 或 WorkBuddy，实时查看工具调用和文件变更。</p>
        <div class="row">
          <button class="start" @click="go(11)">
            进入{{ pages[11][0] }} <ArrowRight />
          </button>
          <button class="link" @click="go(12)">
            <History />{{ pages[12][0] }}
          </button>
        </div>
      </article>
      <article class="test">
        <svg class="art" viewBox="0 0 200 150" aria-hidden="true">
          <path
            v-for="n in 5"
            :d="'M14 ' + n * 25 + 'H190'"
            stroke="currentColor"
            opacity=".14"
          />
          <rect
            v-for="(v, i) in [38, 64, 48, 95, 78, 111]"
            :x="23 + i * 27"
            :y="125 - v"
            :height="v"
            width="16"
            rx="4"
            fill="currentColor"
            :opacity="0.16 + i * 0.095"
          />
          <path
            d="M31 76L58 50 85 67 112 21 139 36 166 6"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          />
        </svg>
        <ChartNoAxesCombined class="symbol" />
        <h2>{{ pages[3][0] }}</h2>
        <p>选择 1 到 3 个模型，用同一组对照题比较推理、工具调用等五项能力。</p>
        <div class="row">
          <button class="start" @click="go(3)">
            新建{{ pages[3][0] }} <ArrowRight />
          </button>
          <button class="link" @click="go(13)">
            <Database />{{ pages[13][0] }}
          </button>
        </div>
      </article>
    </div>
    <div class="tip">
      首次使用？先添加智能体并测试连接。<button class="link" @click="go(1)">
        配置自己的模型 <ArrowRight />
      </button>
    </div>
    <Results compact />
  </section>
</template>
<style scoped>
/* 雷达和柱状图仅作入口图形，实际数据由下方批次列表提供 */
.home {
  max-width: 1320px;
  margin: auto;
}
.home > p {
  margin: 8px 0 24px;
  font-size: 15px;
}
.journeys {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}
.journeys article {
  margin: 0 !important;
  position: relative;
  overflow: hidden;
  padding: clamp(22px, 2.4vw, 36px);
  display: flex;
  flex-direction: column;
  align-items: start;
  border-radius: 20px;
}
.observe {
  background: linear-gradient(120deg, #102544, #164659);
  color: white;
}
.test {
  background: linear-gradient(130deg, #fff 5%, #edf2ff);
  border-color: #d6e0fb;
}
.symbol {
  width: 46px;
  height: 46px;
  background: #dfe8ff;
  color: #365bd4;
  padding: 11px;
  border-radius: 14px;
}
.observe .symbol {
  background: #51dfc324;
  color: #6bf0d4;
}
.art {
  position: absolute;
  right: -14px;
  top: 0;
  width: 36%;
  height: auto;
  color: #5bead2;
  pointer-events: none;
}
.test .art {
  color: #6481ef;
  right: 4px;
  top: 18px;
  width: 32%;
}
.journeys h2 {
  font-size: 23px;
  margin: 22px 0 0;
}
.journeys p {
  font-size: 14px;
  max-width: 76%;
  flex: 1;
  margin: 10px 0 26px;
  color: #506282;
}
.observe p {
  color: #d0e1ee;
}
.start {
  background: #345bed;
  color: white;
  border: none;
  font-weight: 600;
  padding: 12px 17px;
}
.observe .start {
  background: #65e6cf;
  color: #103645;
}
.observe .link {
  color: #e1fffa;
}
.start:hover {
  transform: translateY(-2px);
  box-shadow: 0 6px 12px #112d5522;
}
.journeys .row,
.tip {
  flex-wrap: wrap;
}
.tip {
  display: flex;
  align-items: center;
  margin: 15px 0;
  color: #60708a;
  font-size: 13px;
}
.tip button {
  padding-left: 0;
}
.journeys button svg,
.tip svg {
  width: 16px;
}
.journeys .link:hover {
  background: #8dadff22;
}
@media (max-width: 1050px) {
  .journeys {
    grid-template-columns: 1fr;
  }
  .art,
  .test .art {
    max-width: 170px;
  }
}
@media (max-width: 530px) {
  .journeys p {
    max-width: 100%;
  }
  .journeys .row {
    gap: 8px;
  }
  .start {
    padding: 11px;
  }
  .art,
  .test .art {
    width: 30%;
  }
  .home > p {
    font-size: 14px;
  }
}
</style>
