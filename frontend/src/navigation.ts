// 集中维护导航层级、标题与旧链接，辅助功能不占用主侧栏
import {
  Columns3,
  Activity,
  History,
  LayoutDashboard,
  FlaskConical,
  Database,
  ChartNoAxesCombined,
  Settings,
} from "lucide-vue-next";
export const sections = [
  { title: "工作空间", entries: [{ id: 0, icon: LayoutDashboard }] },
  {
    title: "智能体观测",
    entries: [
      { id: 11, icon: Activity },
      { id: 12, icon: History },
    ],
  },
  {
    title: "智能体评测",
    entries: [
      { id: 3, icon: FlaskConical },
      { id: 13, icon: Database },
      { id: 14, icon: Columns3 },
      { id: 6, icon: ChartNoAxesCombined },
    ],
  },
  { title: "配置", entries: [{ id: 8, icon: Settings }] },
];
// 页面标题与跨页入口共用名称，修改显示文案时保留原有地址。
const modelAssessment = "模型能力评测";
export const pages: Record<number, [string, string, string]> = {
  0: ["工作台", "home", ""],
  1: [
    "智能体配置",
    "agents",
    "配置模型接口、提示词和工具权限，再进行" + modelAssessment + "。",
  ],
  2: ["工具配置", "tools", "管理智能体可用的工具，验证输入和输出。"],
  // 智能体任务与模型能力分别保留各自的结果视图
  14: [
    "智能体任务评测",
    "bench",
    "让多个智能体处理同一批文件，逐步对比执行轨迹、报告与验收结果。",
  ],
  3: [
    modelAssessment,
    "tests",
    "在相同条件下比较不同 LLM，看看哪些题答得对，换个条件还能不能做对。",
  ],
  4: ["运行明细", "records", "点击任务查看模型回答、工具调用和分项判断依据。"],
  6: ["评测结果", "compare", "对比模型与智能体的表现，查看判分依据、执行轨迹和评测报告。"],
  8: ["系统设置", "settings", "管理评测对象、工具权限和异常检测规则。"],
  10: ["发起执行", "studio", "发起本机任务或接入外部智能体，跟踪执行过程。"],
  11: [
    "实时观测",
    "observe",
    "选择本机智能体会话，实时查看工具调用、文件变更与执行顺序。",
  ],
  12: [
    "历史会话",
    "history",
    "回看已结束的观测，按事件还原工具调用与源码变更。",
  ],
  13: [
    "自定义数据集评测",
    "datasets",
    "描述工作场景，自动出题、审题并对比模型。也可导入表格或复用已保存的数据集。",
  ],
};
export const parent: Record<number, number> = { 1: 8, 2: 8, 4: 6, 10: 11 };

// 面包屑沿用侧栏分组，详情页面跟随父级入口。
export function sectionTitle(id: number) {
  return (
    sections.find((group) =>
      group.entries.some((entry) => entry.id === (parent[id] ?? id)),
    )?.title ?? "工作空间"
  );
}

// 仅转换旧版本在任务工作区自动生成的观测标签，不修改数据库或普通会话名称。
export function observationTitle(item?: {
  directory?: string;
  label?: string;
}) {
  const label = item?.label || "未命名会话";
  return /[\\/]\.cache[\\/]bench[\\/][a-f0-9]{12}[\\/][a-f0-9]{12}$/i.test(
    item?.directory || "",
  )
    ? label.replace(/^综合评测 · /, pages[14][0] + " · ")
    : label;
}
