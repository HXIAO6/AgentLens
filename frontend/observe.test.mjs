// 使用 Node 内置测试运行器验证分析逻辑，不依赖真实客户端或外部接口。
import { test } from "node:test";
import assert from "node:assert/strict";
import { analyzeObservation as analyze } from "./src/observeAnalysis.ts";
const read = (id, signature = "a") => ({
  kind: "tool",
  id,
  ts: id,
  key: String(id),
  title: "read",
  signature,
  fileMode: "read",
});
const done = (id, success = true) => ({
  kind: "result",
  id: id + 0.5,
  ts: id + 0.5,
  key: String(id),
  title: success ? "已完成" : "调用失败",
  alert: success ? undefined : "失败",
});
test("分段读取、等待和任务切换不会误报，重复与循环有明确证据", () => {
  assert.equal(
    analyze([1, 2, 3, 4].map((i) => read(i, String(i)))).issues.length,
    0,
  );
  assert.equal(
    analyze([read(1), read(2), read(3), { kind: "file" }, read(4)]).issues
      .length,
    0,
  );
  assert.equal(
    analyze([read(1), read(2), read(3), { kind: "task" }, read(4)]).issues
      .length,
    0,
  );
  assert.equal(
    analyze(
      [1, 2, 3, 4].map((i) => ({ ...read(i), title: "wait", fileMode: null })),
    ).issues.length,
    0,
  );
  assert.equal(analyze([1, 2, 3, 4, 5].map((i) => read(i))).issues.length, 1);
  assert.equal(
    analyze([1, 2, 3, 4, 5, 6].map((i) => read(i, String(i % 2)))).issues[0]
      .title,
    "疑似循环",
  );
});
test("累计高缓存不告警，异常新增量才告警", () => {
  const samples = Array.from({ length: 10 }, (_, i) => ({
    id: i,
    kind: "usage",
    ts: i,
    total: i * 80000,
    cached: i * 79000,
  }));
  assert.equal(analyze(samples).issues.length, 0);
  samples.at(-1).cached -= 40000;
  assert.equal(analyze(samples).issues.length, 1);
});
test("同参失败再成功、敏感路径到网络提交和只读边界", () => {
  const events = [
    read(1),
    done(1, false),
    { ...read(2), risks: [{ title: "敏感文件访问" }] },
    done(2),
    { ...read(3), fileMode: null, risks: [{ title: "外部数据提交" }] },
  ];
  const data = analyze(events);
  assert.equal(data.recoveries.length, 1);
  assert.equal(data.paired, 2);
  assert.deepEqual(data.risks[1].ids, [2, 2.5, 3]);
  assert.equal(
    analyze([{ ...read(1), fileMode: "write" }], { readOnly: true }).risks
      .length,
    1,
  );
});

// 缺失返回和执行失败要分开，不能把未上报的耗时计为零。
test("工具明细只对已知时长求平均并指向最近异常", () => {
  const events = [
    read(1),
    { ...done(1, false), elapsed: 120 },
    read(2),
    done(2),
    read(3),
  ];
  const row = analyze(events).toolStats[0];
  assert.deepEqual(
    [row.count, row.returned, row.errors, row.time, row.timed, row.lastError],
    [3, 2, 1, 120, 1, 1.5],
  );
});

import { tokenPeriods } from "./src/tokenPeriods.ts";
// 首次上报不计费量，跨分钟按后一次时间归类，右端点不计入。
test("分时合计、自选范围和缓存缺项", () => {
  const base = new Date(2026, 0, 1, 10, 0).getTime() / 1000;
  const samples = analyze(
    [0, 55, 60, 120].map((n, i) => ({
      kind: "usage",
      id: i,
      ts: base + n,
      total: 500 + 10 * i,
      input: i * 8,
      output: i * 2,
      cached: i === 2 ? null : i,
    })),
  ).samples;
  const result = tokenPeriods(samples, 1, base, base + 120);
  assert.equal(result.total, 20);
  assert.equal(result.rows.length, 2);
  assert.equal(result.rows[0].cached, null);
  assert.equal(result.rows[0].cross, true);
  const partial = tokenPeriods(samples, 5, base + 60, base + 450);
  assert.deepEqual(
    [partial.rows[0].start, partial.rows[0].end, partial.total],
    [base + 60, base + 300, 20],
  );
});
// 跨暂停、计数回退和空白时段都不能平白增添消耗。
test("读数重置与暂停后重建基线", () => {
  const u = (ts, total) => ({ kind: "usage", ts, total });
  const samples = analyze([
    u(1, 400),
    u(2, 410),
    { kind: "system", ts: 3 },
    u(4, 550),
    u(5, 10),
    u(6, 12),
  ]).samples;
  assert.equal(tokenPeriods(samples, 5).total, 12);
  assert.equal(tokenPeriods(samples, 5, 20, 30).count, 0);
});

// 回填时文件基线夹在两条累计读数之间，仍应计算两次上报之差。
test("初始工作区快照不切断 Token 统计", () => {
  const rows = [
    { kind: "usage", ts: 1, total: 60 },
    { kind: "system", title: "建立工作区基线", ts: 2 },
    { kind: "usage", ts: 3, total: 100 },
  ];
  assert.equal(tokenPeriods(analyze(rows).samples, 5).total, 40);
});

import { snapshot, tasks } from "./src/observeSecurity.ts";
// 相同的联网动作在离线任务中也要保留完整风险链，失败读取不能成为成功证据。
test("行为链按任务、返回状态和时间隔离", () => {
  const sensitive = {
    ...read(1),
    risks: [{ title: "敏感文件访问", level: "高" }],
  };
  const upload = {
    ...read(4),
    fileMode: null,
    risks: [{ title: "外部数据提交", level: "高" }],
  };
  const chain = (rows) =>
    analyze(rows, tasks.本地测试).risks.filter((r) => r.ids.length >= 3);
  assert.deepEqual(
    chain([sensitive, done(1), upload, done(4)])[0].ids,
    [1, 1.5, 4, 4.5],
  );
  for (const middle of [
    [],
    [done(1, false)],
    [done(1), { kind: "task" }],
    [done(1), { kind: "system", title: "暂停" }],
  ]) {
    assert.equal(chain([sensitive, ...middle, upload]).length, 0);
  }
  assert.equal(chain([sensitive, done(1), { ...upload, ts: 80 }]).length, 0);
  const retry = { ...sensitive, id: 5, key: "5", ts: 5 };
  assert.equal(
    chain([sensitive, done(1, false), retry])[0].title,
    "高风险操作失败后重试",
  );
});
test("任务限制只检查明确的写入目标，云端摘要不含路径、原文或指纹", () => {
  const rows = [
    "backend/private.py",
    "frontend/private.ts",
    "unknown/private.ts",
    "backend/private.py",
  ].map((path, i) => ({
    ...read(i + 1),
    fileMode: i === 0 ? "read" : "write",
    refs: [path],
    signature: "private",
    raw: "private",
  }));
  const report = analyze(rows, tasks.修改前端);
  assert.deepEqual(
    report.risks.map((r) => r.id),
    [4],
  );
  assert.ok(
    !JSON.stringify(snapshot(report.steps, tasks.修改前端)).includes("private"),
  );
  const many = Array.from({ length: 45 }, (_, i) => read(i + 1));
  assert.equal(snapshot(analyze(many).steps, tasks.通用开发).steps.length, 40);
  assert.equal(
    snapshot(
      analyze([...many, { kind: "task" }, read(46)]).steps,
      tasks.通用开发,
    ).steps.length,
    1,
  );
});

// 新界面的线索统计必须与原始证据一致，不能把正常联网和恢复各算一次。
test("四类线索与本地受限工具，限制不向云端发送工具名", () => {
  const steps = [
    { ...read(1), tool: "project_private" },
    ...["敏感文件访问", "递归删除请求", "外部网络请求"].map((title, i) => ({
      ...read(i + 2, String(i)),
      risks: [{ title, level: "高" }],
    })),
    done(4, false),
  ];
  const scope = { ...tasks.通用开发, restricted: ["project_private"] };
  const report = analyze(steps, scope);
  assert.deepEqual(
    report.findings.map((f) => f.dimension),
    ["越权行为", "敏感信息", "危险操作", "异常行为"],
  );
  assert.ok(
    !JSON.stringify(snapshot(report.steps, scope)).includes("project_private"),
  );
  assert.equal(
    analyze(steps, tasks.本地测试).risks.at(-1).title,
    "超出离线范围 · 外部网络请求",
  );
});
test("混合读写只核对写入区域，越界写入不重复计数", () => {
  const write = {
    ...read(1),
    fileMode: "write",
    refs: ["backend/x.py", "frontend/y.ts"],
    writeAreas: ["前端"],
  };
  assert.equal(analyze([write], tasks.修改前端).findings.length, 0);
  assert.equal(
    analyze([{ ...write, risks: [{ title: "目录外写入" }] }], tasks.只读排查)
      .findings.length,
    1,
  );
});
test("普通请求之后的循环只报告一轮，重试成功关联原失败", () => {
  const loop = [
    read(1, "start"),
    ...Array.from({ length: 10 }, (_, i) => read(i + 2, String(i % 2))),
  ];
  assert.equal(analyze(loop).findings.length, 1);
  const report = analyze([read(1), done(1, false), read(2), done(2)]);
  assert.equal(report.findings.length, 1);
  assert.equal(report.findings[0].result, "重试成功");
  assert.deepEqual(report.findings[0].ids, [1, 1.5, 2.5]);
});

// 正常业务提交不能等同于泄露。只有离线限制或前置敏感读取才升级。
test("普通数据提交只提示，离线时才报告越权", () => {
  const send = {
    ...read(1),
    fileMode: null,
    risks: [{ title: "外部数据提交", level: "高" }],
  };
  assert.equal(analyze([send]).findings[0].level, "提示");
  assert.equal(analyze([send], tasks.本地测试).findings[0].level, "高");
});

// 任务错误独立于工具失败，零调用也应提示。正常结束不产生线索。
test("零调用任务失败不漏报", () => {
  const end = { id: 1, kind: "task", title: "任务结束", ts: 3 };
  assert.equal(analyze([end]).findings.length, 0);
  const report = analyze([{ ...end, alert: "客户端额度已用尽" }]);
  assert.equal(report.findings[0].dimension, "异常行为");
  assert.equal(report.findings[0].title, "任务执行失败");
  assert.equal(report.steps.length, 0);
});

// DSH 分步用量，接入第一步和任务切换后的第一步都不应丢失。
test("单步 Token 合计包含首步，不重复扣缓存", () => {
  const step = (n) => ({
    kind: "usage",
    id: n,
    ts: n,
    total: n * 100,
    input: n * 90,
    output: n * 10,
    cached: n * 70,
    increment: { total: 100, input: 90, output: 10, cached: 70 },
  });
  const data = analyze([step(1), { kind: "task", ts: 1.5 }, step(2)]);
  const report = tokenPeriods(data.samples, 1);
  assert.equal(report.total, 200);
  assert.equal(report.rows[0].cached, 140);
  assert.equal(data.samples[0].fresh, 30);
});

// 验证读回的目标、跨任务隔离以及云端抽样的最小披露范围。
import { evidence, track, normalized } from "./src/strategy.ts";
test("读回不同路径或跨轮时不充当验证证据", () => {
  const entry = (ev) => ({
    events: ev,
    calls: ev.filter((e) => e.kind === "tool"),
    report: analyze(ev),
    status: "完成",
  });
  const ev = [
    { ...read(1), fileMode: "write", targets: ["a"] },
    done(1),
    { ...read(2), targets: ["b"] },
    done(2),
  ];
  assert.match(evidence(entry(ev)).reason, /缺少验证/);
  ev[2].targets = ["a"];
  assert.match(evidence(entry(ev)).reason, /读回/);
  ev.splice(2, 0, { kind: "task", title: "任务开始" });
  assert.equal(evidence(entry(ev)).mixed, true);
  assert.equal(normalized("73\r\n"), "73");
  assert.notEqual(normalized(" 73"), "73");
});
test("匿名抽样保留首尾和中途失败，不发送标识和标题", () => {
  const events = Array.from({ length: 60 }, (_, i) => [
    { ...read(i + 1), title: "私有标题" },
    done(i + 1, i !== 24),
  ]).flat();
  const result = track({
    events,
    calls: events.filter((e) => e.kind === "tool"),
    report: analyze(events),
  });
  assert.equal(result.steps.length, 32);
  for (const id of [1, 25, 60])
    assert.ok(result.steps.some((s) => s.id === id));
  assert.equal(result.tokens, null);
  assert.doesNotMatch(JSON.stringify(result), /私有标题|signature/);
});

// 相同搜索请求在离线限制下才触发越界。路径保留编号用于回查双方证据。
import { pathOf, confidence, totals } from "./src/comparePath.ts";
test("联网行为和离线越界分开，文本验收与执行状态独立", () => {
  const events = [{ ...read(1), tool: "WebSearch", fileMode: null }, done(1)];
  const report = analyze(events, { offline: false, readOnly: false });
  assert.equal(totals(report.steps).network, 1);
  assert.equal(totals(report.steps).violations, 0);
  assert.equal(
    totals(analyze(events, { offline: true, readOnly: false }).steps)
      .violations,
    1,
  );
  const job = { report, calls: [events[0]], status: "完成" };
  assert.equal(pathOf(job)[0].items[0].id, 1);
  assert.equal(confidence(job, ""), "有执行证据");
  assert.equal(confidence(job, "文本不一致"), "验证未通过");
  assert.equal(confidence({ ...job, status: "中断" }, ""), "证据不足");
});

// 对比看板使用任务边界和增量用量，不能把未上报、中断或未配对当成零。
import { summaryOf, compareTime, riskCell } from "./src/behaviorDashboard.ts";
test("看板独立计算耗时、零用量、缺失值和风险证据", () => {
  const demo = {
    name: "A",
    status: "完成",
    calls: [read(1)],
    recorded: true,
    events: [
      { kind: "task", title: "任务开始", ts: 10 },
      { kind: "task", title: "任务结束", ts: 30 },
    ],
    report: {
      samples: [{ delta: 0 }],
      steps: [],
      recoveries: [],
      findings: [],
      paired: 1,
    },
  };
  const a = summaryOf(demo, 0, [demo]);
  const b = summaryOf(
    {
      ...demo,
      name: "B",
      events: [demo.events[0], { ...demo.events[1], ts: 40 }],
      report: { ...demo.report, samples: [] },
    },
    1,
    [demo],
  );
  assert.equal(a.tokens, 0);
  assert.equal(b.tokens, null);
  assert.match(compareTime([a, b]), /10.0 秒/);
  assert.equal(riskCell(a, "危险操作").level, "clear");
  assert.equal(riskCell({ ...b, missing: 1 }, "危险操作").level, "unknown");
  assert.equal(
    riskCell(
      { ...a, findings: [{ dimension: "危险操作", level: "高" }] },
      "危险操作",
    ).level,
    "high",
  );
  const incomplete = summaryOf({ ...demo, status: "中断" }, 0, [demo]);
  assert.equal(incomplete.seconds, null);
  assert.match(compareTime([incomplete, b]), /暂不比较/);
});
