<script setup lang="ts">
// 快捷入口与主侧栏使用同一份页面名称。
import { pages } from "./navigation";
import { go, runs, show } from "./state";
import { navigate } from "./local";
import {
  FlaskConical,
  Radio,
  ArrowUpRight,
  Route,
  ShieldAlert,
} from "lucide-vue-next";
</script>
<template>
  <div class="guide">
    <section class="mission">
      <div class="row">
        <FlaskConical />
        <h3>{{ pages[3][0] }}</h3>
      </div>
      <p>选择模型和能力，用同一组题对比表现，查看每一次调用。</p>
      <div class="row">
        <button class="primary" @click="go(3)">{{ pages[3][0] }}</button><button
          @click="go(6)"
        >
          {{ pages[6][0] }}
        </button>
      </div>
    </section>
    <section class="paths">
      <button @click="go(11)">
        <Radio /><span>{{ pages[11][0] }}<small>跟踪桌面会话</small></span
        ><ArrowUpRight />
      </button>
      <button @click="runs.length ? show('执行轨迹', runs[0]) : go(4)">
        <Route /><span>执行轨迹<small>最近一次运行</small></span
        ><ArrowUpRight />
      </button>
      <button @click="navigate(5)">
        <ShieldAlert /><span
          >异常分析<small
            >{{ runs.filter((r) => r.alerts.length).length }} 条告警任务</small
          ></span
        ><ArrowUpRight />
      </button>
    </section>
  </div>
</template>
